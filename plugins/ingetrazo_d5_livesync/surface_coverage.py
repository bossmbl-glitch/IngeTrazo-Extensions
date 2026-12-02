# SPDX-License-Identifier: GPL-3.0-or-later
"""Prove material coverage using coplanar triangle intersections."""
import numpy as np

POSITION_TOLERANCE = 0.0002  # metres, also limits matching between parallel layers
UV_TOLERANCE = 0.0001
CANDIDATE_PAIR_BATCH = 65_536
MAX_BROAD_PAIRS = 524_288


class _DenseBatch(Exception):
    pass


def cross2(a, b):
    return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]


def area(polygon):
    if len(polygon) < 3:
        return 0.0
    before_x, before_y = polygon[-1]
    cross_sum = 0.0
    for x, y in polygon:
        cross_sum += before_x * y - before_y * x
        before_x, before_y = x, y
    return abs(cross_sum) / 2


def clip_triangle(polygon, triangle, *, keep_outside=True):
    """Intersect the polygon and optionally retain disjoint outside pieces."""
    a, b, c = triangle
    sign = (b[0]-a[0]) * (c[1]-a[1]) - (b[1]-a[1]) * (c[0]-a[0])
    if sign < 0:
        triangle = (c, b, a)
    outside = []
    for index in range(3):
        sx, sy = triangle[index]
        tx, ty = triangle[(index+1) % 3]
        ex, ey = tx-sx, ty-sy
        inside, piece = [], []
        bx, by = polygon[-1]
        previous = ex * (by-sy) - ey * (bx-sx)
        for point in polygon:
            x, y = point
            distance = ex * (y-sy) - ey * (x-sx)
            if (distance < 0) != (previous < 0):
                t = previous / (previous-distance)
                edge_point = (bx+(x-bx)*t, by+(y-by)*t)
                inside.append(edge_point)
                if keep_outside:
                    piece.append(edge_point)
            if distance >= 0:
                inside.append(point)
            elif keep_outside:
                piece.append(point)
            bx, by, previous = x, y, distance
        if len(piece) >= 3:
            outside.append(piece)
        if len(inside) < 3:
            return [], outside
        polygon = inside
    return polygon, outside


class SurfaceIndex:
    """A bounding-volume tree for triangles in the original coordinate frame."""

    def __init__(self, points, slots, uv=None):
        self.points, self.slots, self.uv = points, slots, uv
        self.low = points.min(axis=1)
        self.high = points.max(axis=1)
        centers = (self.low + self.high) / 2
        indices = np.arange(len(points), dtype='i4')

        def build(indices):
            low, high = self.low[indices].min(axis=0), self.high[indices].max(axis=0)
            if len(indices) <= 24:
                return low, high, indices, None
            values = centers[indices]
            axis = np.ptp(values, axis=0).argmax()
            middle = len(indices) // 2
            ordered = indices[np.argpartition(values[:, axis], middle)]
            return low, high, build(ordered[:middle]), build(ordered[middle:])

        self.tree = build(indices) if len(indices) else None

    def prepare_queries(self, triangles):
        local = triangles - triangles[:, :1]
        normals = np.cross(local[:, 1], local[:, 2])
        normals /= np.maximum(np.linalg.norm(normals, axis=1), 1e-30)[:, None]
        return local, normals, self.edge_axes(normals, local)

    def candidate_batches(self, triangles, *, geometry=None, untextured=None, executor=None):
        """Batch the bounding-box lookups across the model's triangles."""
        low = triangles.min(axis=1) - POSITION_TOLERANCE
        high = triangles.max(axis=1) + POSITION_TOLERANCE
        source_rows, target_rows = [], []
        pair_count = 0

        def visit(node, rows):
            nonlocal pair_count
            node_low, node_high, left, right = node
            rows = rows[np.all((high[rows] >= node_low) & (low[rows] <= node_high), axis=1)]
            if not len(rows):
                return
            if right is not None:
                visit(left, rows)
                visit(right, rows)
            else:
                mask = np.all((high[rows, None, :] >= self.low[left]) &
                              (low[rows, None, :] <= self.high[left]), axis=2)
                query, candidates = np.nonzero(mask)
                if len(query):
                    pair_count += len(query)
                    if pair_count > MAX_BROAD_PAIRS and len(triangles) > 1:
                        raise _DenseBatch
                    target_rows.append(rows[query])
                    source_rows.append(left[candidates])

        if self.tree is not None:
            try:
                visit(self.tree, np.arange(len(triangles), dtype='i4'))
            except _DenseBatch:
                from itertools import chain
                middle = len(triangles) // 2
                source_rows.clear()
                target_rows.clear()
                return chain.from_iterable(
                    self.candidate_batches(triangles[part], geometry=None if geometry is None else
                                           tuple(x[part] for x in geometry),
                                           untextured=untextured, executor=executor)
                    for part in (slice(0, middle), slice(middle, None)))
        if not target_rows:
            return (((), (), ()) for _ in triangles)
        targets = np.concatenate(target_rows)
        sources = np.concatenate(source_rows)
        # The same query triangle is paired with many source faces. Prepare
        # its plane and separating axes once per batch instead of per pair.
        local, normals, query_axes = geometry if geometry is not None else self.prepare_queries(triangles)
        filtered = []
        if untextured:
            # A whole exact match in the only possible untextured slot is
            # conclusive even before testing the other broad-phase neighbours.
            slots = self.slots[sources]
            lowest = np.full(len(triangles), np.iinfo(np.int32).max, 'i4')
            highest = np.full(len(triangles), -1, 'i4')
            np.minimum.at(lowest, targets, slots)
            np.maximum.at(highest, targets, slots)
            simple = (lowest == highest) & np.isin(lowest, untextured)
            possible = np.flatnonzero(simple[targets])
            if len(possible):
                a, b = sources[possible], targets[possible]
                near = ((abs(self.low[a] - (low[b] + POSITION_TOLERANCE)) <= 1.000001e-6).all(axis=1)
                        & (abs(self.high[a] - (high[b] - POSITION_TOLERANCE)) <= 1.000001e-6).all(axis=1))
                a, b = a[near], b[near]
                conclusive = np.zeros(len(triangles), dtype=bool)
                for first in range(0, len(a), CANDIDATE_PAIR_BATCH):
                    part = slice(first, first+CANDIDATE_PAIR_BATCH)
                    exact_proofs = self.filter_pairs(triangles, a[part], b[part], local, normals, query_axes)
                    verified = exact_proofs[3]
                    if verified.any():
                        filtered.append(tuple(values[verified] for values in exact_proofs))
                        conclusive[exact_proofs[1][verified]] = True
                if conclusive.any():
                    remaining = ~conclusive[targets]
                    sources, targets = sources[remaining], targets[remaining]

        step = (max(1,CANDIDATE_PAIR_BATCH // 2) if executor and len(targets) > CANDIDATE_PAIR_BATCH
                else CANDIDATE_PAIR_BATCH)

        def filter_part(first):
            last = first + step
            return self.filter_pairs(triangles, sources[first:last], targets[first:last],
                                     local, normals, query_axes)

        starts = range(0, len(targets), step)
        if executor and len(starts) > 1:
            filtered.extend(executor.map(filter_part, starts))
        else:
            filtered.extend(map(filter_part, starts))
        if not filtered:
            return (((), (), ()) for _ in triangles)
        if len(filtered) == 1:
            sources, targets, nearest, exact = filtered[0]
        else:
            sources, targets, nearest, exact = (np.concatenate(columns) for columns in zip(*filtered))
        order = targets.argsort(kind='stable')
        cuts = np.searchsorted(targets[order], np.arange(1, len(triangles)))
        candidates = np.split(sources[order], cuts)
        permutations = np.split(nearest[order], cuts)
        exact_rows = np.split(exact[order], cuts)
        return zip(candidates, permutations, exact_rows)

    @staticmethod
    def edge_axes(normal, points):
        axes = np.cross(normal[:, None], np.roll(points, 1, axis=1) - points)
        return axes / np.maximum(np.linalg.norm(axes, axis=2), 1e-30)[:, :, None]

    def filter_pairs(self, triangles, sources, targets, local, normals, query_axes):
        # Remove non-coplanar candidates and shared edges before entering
        # per-face polygon clipping. Use the separating axes of both triangles.
        normal = normals[targets]
        reference = self.points[sources] - triangles[targets, :1]
        coplanar = np.max(abs(np.einsum('nij,nj->ni', reference, normal)), axis=1) <= POSITION_TOLERANCE
        sources, targets, reference, normal = (
            array[coplanar] for array in (sources, targets, reference, normal))
        query = local[targets]
        # Reject on query axes first. Their projections are identical for all
        # candidates of a query, so only project that query once per batch.
        query_projected = np.einsum('nvi,nai->nva', local, query_axes)
        reference_projected = np.einsum('nvi,nai->nva', reference, query_axes[targets])
        overlap = (np.minimum(query_projected.max(axis=1)[targets], reference_projected.max(axis=1)) -
                   np.maximum(query_projected.min(axis=1)[targets], reference_projected.min(axis=1)))
        possible = (overlap > 1e-8).all(axis=1)
        sources, targets, query, reference, normal = (
            array[possible] for array in (sources, targets, query, reference, normal))
        reference_axes = self.edge_axes(normal, reference)
        projected_query = np.einsum('nvi,nai->nva', query, reference_axes)
        projected_reference = np.einsum('nvi,nai->nva', reference, reference_axes)
        overlap = (np.minimum(projected_query.max(axis=1), projected_reference.max(axis=1)) -
                   np.maximum(projected_query.min(axis=1), projected_reference.min(axis=1)))
        interior = (overlap > 1e-8).all(axis=1)
        sources, targets, query, reference = (
            array[interior] for array in (sources, targets, query, reference))
        distances = np.max(abs(query[:, :, None, :] - reference[:, None, :, :]), axis=3)
        nearest = distances.argmin(axis=2)
        errors = np.take_along_axis(distances, nearest[:, :, None], axis=2).max(axis=(1, 2))
        exact = (errors <= 1e-6) & (np.diff(np.sort(nearest, axis=1), axis=1) > 0).all(axis=1)
        return sources, targets, nearest, exact

    def same_uv(self, slot, first, second):
        delta = np.asarray(second) - first
        if np.max(abs(delta)) <= UV_TOLERANCE:
            return True
        periods = getattr(self, 'uv_periods', {}).get(slot)
        if periods is None:
            return False
        # A translation by an entire texture tile is invisible, but
        # individual corners are not allowed to use different translations.
        shift = np.rint(delta[..., :1, :] / periods) * periods
        return bool(np.max(abs(delta - shift)) <= UV_TOLERANCE)

    def resolve(self, triangle, candidates, *, preferred=(), textured=(), geometry=None):
        ids, permutations, exact = candidates
        if len(ids) == 1 and exact[0]:
            slot = int(self.slots[ids[0]])
            if slot in textured:
                uv = self.uv[ids[0], permutations[0]]
                return (slot, uv, None) if np.isfinite(uv).all() else (slot, None, 'uv_missing')
            return slot, None, None
        if len(ids) > 1 and exact.any():
            slots = self.slots[ids]
            slot = int(slots[0])
            if (slots == slot).all():
                # One exact triangle proves complete coverage. Neighbours in
                # the same slot cannot change an untextured assignment.
                if slot not in textured:
                    return slot, None, None
                if exact.all():
                    uv = self.uv[ids[:, None], permutations]
                    if not np.isfinite(uv).all():
                        return slot, None, 'uv_missing'
                    if not self.same_uv(slot, uv[0], uv):
                        return slot, None, 'uv_conflict'
                    return slot, uv[0], None
        return self.covering(triangle, ids, preferred=preferred, textured=textured, geometry=geometry)

    def covering(self, triangle, candidate_ids, *, preferred=(), textured=(), coverage_only=False, geometry=None):
        """Confirm full area and a single material, and recover UVs if requested."""
        if not len(candidate_ids):
            return None, None, 'missing'
        if geometry is None:
            local = triangle - triangle[0]
            normal = np.cross(local[1], local[2])
            length = np.linalg.norm(normal)
            if not length:
                return None, None, 'degenerate'
            normal /= length
        else:
            local, normal = geometry
        source = self.points[candidate_ids] - triangle[0]
        in_plane = np.max(abs(source @ normal), axis=1) <= POSITION_TOLERANCE
        candidate_ids, source = candidate_ids[in_plane], source[in_plane]
        axes = np.arange(3) != np.argmax(abs(normal))
        query = local[:, axes]
        source = source[:, :, axes]
        query_area = area(query)
        # Co-located triangles from both sides are accepted only when their
        # material/UV agrees. Never let a name select a D5 material.
        source_area = np.abs(sum(cross2(source[:, i], source[:, (i+1) % 3])
                                 for i in (2, 0, 1))) / 2
        distances = np.max(abs(query[None, :, None, :] - source[:, None, :, :]), axis=3)
        nearest = distances.argmin(axis=2)
        errors = np.take_along_axis(distances, nearest[:, :, None], axis=2).max(axis=(1, 2))
        permutation = np.sort(nearest, axis=1)
        exact = (permutation == (0, 1, 2)).all(axis=1) & (errors <= 1e-6)
        query_polygon = [tuple(v) for v in query.tolist()]
        patches = []
        for i in np.flatnonzero(source_area > 1e-14):
            candidate, points = candidate_ids[i], source[i]
            if exact[i]:
                patches.append((candidate, points, query_area, nearest[i]))
                continue
            covered, _ = clip_triangle(query_polygon, points.tolist(), keep_outside=False)
            size = area(covered)
            if size > max(query_area * 0.0005, 1e-13):
                patches.append((candidate, points, size, None))
        if not patches:
            return None, None, 'missing'

        if coverage_only:
            slot = None
        else:
            slots = {self.slots[candidate] for candidate, *_ in patches}
            preferred_slots = slots.intersection(preferred)
            if len(slots) > 1:
                if len(preferred_slots) != 1:
                    return None, None, 'ambiguous'
                slot, = preferred_slots
                patches = [patch for patch in patches if self.slots[patch[0]] == slot]
            else:
                slot, = slots

        if not any(nearest is not None for _, _, _, nearest in patches):
            remaining = [query_polygon]
            for _, points, _, _ in sorted(patches, key=lambda patch: -patch[2]):
                clip = points.tolist()
                remaining = [fragment for piece in remaining for fragment in clip_triangle(piece, clip)[1]
                             if area(fragment) > 1e-14]
                if len(remaining) > 256:
                    return None, None, 'ambiguous'
                if not remaining:
                    break
            if sum(map(area, remaining)) > max(query_area * 0.002, 1e-13):
                return None, None, 'partial'

        result = None
        if slot in textured:
            # The IGZ triangle can represent a single affine UV map. Verify
            # it against each overlapping patch rather than assume a seam
            # can be interpolated across a different triangulation.
            for candidate, points, _, nearest in patches:
                values = self.uv[candidate]
                if not np.isfinite(values).all():
                    return slot, None, 'uv_missing'
                if nearest is not None:
                    corner_uv = values[nearest]
                else:
                    matrix = points[1:] - points[0]
                    weights = np.linalg.solve(matrix.T, (query - points[0]).T).T
                    corner_uv = values[0] + weights @ (values[1:] - values[0])
                if result is not None and not self.same_uv(slot, result, corner_uv):
                    return slot, None, 'uv_conflict'
                result = corner_uv
        return slot, result, None
