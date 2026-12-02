# SPDX-License-Identifier: GPL-3.0-or-later
"""Transfer D5 appearances to verified positions on existing Blender polygons."""
from collections import Counter, OrderedDict, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from hashlib import sha256
from itertools import islice
import json
from time import monotonic
from zipfile import ZipFile

import numpy as np

try:
    from .recovery_matching import DEFAULT, mesh_batches, nondegenerate
    from .skp_surfaces import read_surface_file
    from .skp_material_names import name_candidates
    from .surface_coverage import SurfaceIndex, UV_TOLERANCE
except ImportError:
    from recovery_matching import DEFAULT, mesh_batches, nondegenerate
    from skp_surfaces import read_surface_file
    from skp_material_names import name_candidates
    from surface_coverage import SurfaceIndex, UV_TOLERANCE

MARKER = 'bridge_recovery_surface'
BASE = 'bridge_recovery_base_mesh'
MATERIAL = 'bridge_recovery_slot'
REPORT = 'bridge_recovery_face_report'
SCENE_KEY = 'bridge_recovery_surface_version'
SOURCE_SLOT = 'bridge_recovery_source_slot'
SOURCE_UV = 'bridge_recovery_source_uv'
OPENING_FALLBACK = '維修孔所在的整片來源面無法確認同一款 D5 外觀，整面使用 IGZ 材質'

REASONS = {
    'missing': '找不到同位置的面',
    'partial': '同位置的面只覆蓋一部分',
    'ambiguous': '同位置覆蓋到不同材質，無法唯一判定',
    'uv_missing': '已找到 D5 材質，匯出網格缺少貼圖座標',
    'uv_conflict': '已找到 D5 材質，貼圖座標跨面角不一致',
}


@dataclass
class MeshPlan:
    obj: object
    matches: dict = field(default_factory=dict)
    failed: dict = field(default_factory=dict)
    finished: dict | None = None
    local_cache: object = None

    def finish(self):
        if self.finished is not None:
            return self.finished
        final = {}
        for index, options in self.matches.items():
            if index in self.failed:
                continue
            source, _, target, _ = options[0]
            if any(item[2] != target for item in options):
                self.failed[index] = (source, '單一 IGZ 面跨到不同 D5 材質')
                continue
            merged = {}
            for _, _, _, corners in options:
                for loop, uv in corners:
                    if loop in merged and np.max(abs(merged[loop] - uv)) > UV_TOLERANCE:
                        self.failed[index] = (source, REASONS['uv_conflict'])
                    merged[loop] = uv
            if index not in self.failed:
                skp_names = ' / '.join(sorted({item[1] for item in options}))
                final[index] = source, skp_names, target, merged
        return final


class LocalGeometry:
    """Bounded read-only buffers for component instances sharing one mesh."""
    limit = 96 * 1024 * 1024

    def __init__(self):
        self.entries = OrderedDict()
        self.size = 0

    def get(self, mesh):
        key = mesh.as_pointer()
        if key in self.entries:
            self.entries.move_to_end(key)
            return self.entries[key][0]
        geometry = mesh_arrays(mesh)
        size = sum(values.nbytes for values in geometry)
        if mesh.users > 1 and size <= self.limit:
            while self.size + size > self.limit:
                _, (_, removed) = self.entries.popitem(last=False)
                self.size -= removed
            self.entries[key] = geometry, size
            self.size += size
        return geometry


def mesh_arrays(mesh):
    triangles = mesh.loop_triangles
    vertices = np.empty((len(mesh.vertices), 3), 'f4')
    mesh.vertices.foreach_get('co', vertices.ravel())
    indices = np.empty((len(triangles), 3), 'i4')
    loops = np.empty_like(indices)
    polys = np.empty(len(triangles), 'i4')
    slots = np.empty(len(triangles), 'i4')
    for key, out in (('vertices', indices), ('loops', loops), ('polygon_index', polys),
                     ('material_index', slots)):
        triangles.foreach_get(key, out.ravel())
    return vertices, indices, loops, polys, slots


def world_triangles(plan):
    mesh = plan.obj.data
    vertices, indices, loops, polys, slots = (plan.local_cache.get(mesh) if plan.local_cache
                                             else mesh_arrays(mesh))
    matrix = np.asarray(plan.obj.matrix_world, dtype='f8')
    vertices = vertices @ matrix[:3, :3].T + matrix[:3, 3]
    names = [material.get('bridge_named_target') or material.name if material else DEFAULT
             for material in mesh.materials]
    names = [DEFAULT if name in ('IngeTrazo default', 'IngeTrazo por defecto') else name for name in names]
    for start in range(0, len(indices), 8192):
        points = vertices[indices[start:start + 8192]]
        for local in np.flatnonzero(nondegenerate(points)):
            row = start + local
            slot = slots[row]
            yield plan, int(polys[row]), names[slot] if slot < len(names) else DEFAULT, points[local], loops[row]


def load_d5_surfaces(archive, source_name, catalog, uv_names=None):
    names = {}
    point_batches, slot_batches, uv_batches = [], [], []
    for name, points, uv in mesh_batches(archive, source_name, uv_names=uv_names):
        valid = nondegenerate(points)
        if not valid.any():
            continue
        slot = names.setdefault(name, len(names))
        point_batches.append(points[valid])
        slot_batches.append(np.full(valid.sum(), slot, 'i4'))
        uv_batches.append(uv[valid] if uv is not None else np.full((valid.sum(), 3, 2), np.nan))
    if not point_batches:
        raise ValueError('D5A 沒有任何可核對的模型面')
    points, slots, uv = map(np.concatenate, (point_batches, slot_batches, uv_batches))
    point_batches.clear()
    slot_batches.clear()
    uv_batches.clear()
    return (list(names), SurfaceIndex(points, slots, uv), sorted(set(catalog) - names.keys()))


def resolve_anchored_overlap(index, triangle, candidate, expected, textured, initial_error):
    """Recover the SKP-identified surface side without selecting a competing full face."""
    ids, permutations, exact = candidate
    points = index.points[ids]
    normal = np.cross(triangle[1] - triangle[0], triangle[2] - triangle[0])
    same_side = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0]) @ normal > 0
    expected_side = same_side & (index.slots[ids] == expected)
    def selected(mask):
        return ids[mask], permutations[mask], exact[mask]

    if (initial_error == 'uv_conflict' and expected in getattr(index, 'uv_periods', {})
            and not same_side.any() and (index.slots[ids] == expected).all()):
        # Some D5A thin cloth exports reverse every candidate relative to
        # IGZ. The caller has independently verified the source SKP slot.
        # The unique exact triangle already covers all corners. Interpolated
        # overlapping slivers cannot supersede that complete match.
        anchor = exact
        if not exact.any():
            # The IGZ and SDK buffers can round corresponding positions to
            # opposite sides of the strict one-micron exact threshold.
            rows = np.arange(len(ids))[:, None]
            ordered = points[rows, permutations]
            unique_corners = (np.diff(np.sort(permutations, axis=1), axis=1) > 0).all(axis=1)
            near = np.max(abs(ordered - triangle), axis=(1, 2)) <= 2e-6
            anchor = unique_corners & near
        if anchor.sum() == 1:
            # For a rounded anchor resolve still checks covered area and
            # computes UV at the original corners from that one triangle.
            slot, uv, error = index.resolve(triangle, selected(anchor), textured=textured)
            if slot == expected and error is None:
                return slot, uv, None
    if not expected_side.any():
        return None, None, initial_error

    if initial_error == 'uv_conflict':
        # Keep an exact, same-side UV anchor and verify all candidates on that side.
        if not (expected_side & exact).any():
            return None, None, initial_error
        slot, uv, error = index.resolve(triangle, selected(same_side), textured=textured)
        return (slot, uv, None) if slot == expected and not error else (None, None, initial_error)

    slot, uv, error = index.resolve(triangle, selected(expected_side), textured=textured)
    if error:
        return None, None, initial_error
    competitors = ids[same_side & ~expected_side]
    if len(competitors):
        _, _, gap = index.covering(triangle, competitors, coverage_only=True)
        if gap not in ('missing', 'partial'):
            return None, None, initial_error
    return slot, uv, None


def opening_groups(mesh):
    from ingetrazo_io.build import FACE_ATTR, OPENING_FACES_PROP

    openings = mesh.get(OPENING_FACES_PROP)
    if not openings:
        return ()
    source = mesh.attributes.get(FACE_ATTR)
    if source is None:
        return ()
    originals = np.empty(len(mesh.polygons), 'i4')
    source.data.foreach_get('value', originals)
    grouped = defaultdict(list)
    for index in np.flatnonzero(np.isin(originals, openings)):
        grouped[int(originals[index])].append(int(index))
    return tuple(group for group in grouped.values() if len(group) > 1)


def opening_overlap_is_covered(records, expected_source, expected_d5, skp, skp_names,
                               preferred, d5):
    """Verify coverage across the original face before extending a verified assignment."""
    points = np.asarray([row[3] for row in records])
    for row, from_skp, from_d5 in zip(records, skp.candidate_batches(points), d5.candidate_batches(points)):
        _, _, name, triangle, _ = row
        original, _, error = skp.resolve(triangle, from_skp, preferred=preferred.get(name, ()))
        if error or skp_names[original] != expected_source:
            return False
        ids, order, exact = from_d5
        target = d5.slots[ids] == expected_d5
        _, _, error = d5.resolve(triangle, (ids[target], order[target], exact[target]))
        if error:
            return False
    return True


def recheck_openings(plan, groups, skp, skp_names, preferred, d5, d5_ids, textured):
    verified = plan.finish()
    retry = []
    for group in groups:
        known = {verified[i][:3] for i in group if i in verified}
        missing = [i for i in group if i not in verified]
        if len(known) == 1 and not missing:
            continue
        if len(known) == 1 and all(
                plan.failed.get(i, (None, ''))[1] == '同位置 D5A：' + REASONS['ambiguous']
                for i in missing):
            name, original, old = next(iter(known))
            # Textured ambiguous overlaps can carry distinct UV seams.
            # Only extend an appearance that needs no D5 mesh UV.
            if d5_ids[old] not in textured:
                retry.append((group, name, original, old))
                continue
        for i in group:
            name = verified[i][0] if i in verified else plan.failed.get(i, (DEFAULT, ''))[0]
            plan.failed[i] = (name, OPENING_FALLBACK)

    if not retry:
        return
    records = {i: [] for group, *_ in retry for i in group}
    for row in world_triangles(plan):
        if row[1] in records:
            records[row[1]].append(row)
    for group, name, original, old in retry:
        # At least one unambiguous triangle establishes this target from
        # positions, so no competing target can cover the entire source face.
        if all(records[i] for i in group):
            rows = [row for i in group for row in records[i]]
            if opening_overlap_is_covered(rows, original, d5_ids[old], skp, skp_names, preferred, d5):
                for i in group:
                    plan.matches[i] = [(name, original, old, [])]
                    plan.failed.pop(i, None)
                continue
        for i in group:
            plan.failed[i] = (name, OPENING_FALLBACK)


def match_batch(batch, skp, skp_names, preferred, d5, d5_names, textured, untextured,
                skp_slots, anchored, materials, catalog, pool):
    # A polygon already rejected in an earlier batch cannot regain an
    # assignment. Skip spatial queries for its remaining triangles.
    batch = [row for row in batch if row[1] not in row[0].failed]
    if not batch:
        return
    triangles = np.asarray([row[3] for row in batch])
    geometry = d5.prepare_queries(triangles)
    candidates = []
    d5_queries = d5.candidate_batches(triangles, geometry=geometry,
                                      untextured=untextured, executor=pool)
    for i, (row, from_d5) in enumerate(zip(batch, d5_queries)):
        plan, index, name, triangle, _ = row
        if index in plan.failed:
            continue
        chosen, uv, error = d5.resolve(triangle, from_d5, textured=textured,
                                       geometry=(geometry[0][i], geometry[1][i]))
        if error:
            if name in anchored and error in ('ambiguous', 'uv_conflict'):
                candidates.append((i, None, None, from_d5, error))
            else:
                plan.failed[index] = (name, '同位置 D5A：' + REASONS[error])
            continue
        old = d5_names[chosen]
        if old not in materials and not (old == name == DEFAULT and old not in catalog):
            plan.failed[index] = (name, f'位置已核對，D5 材質「{old}」缺少可用的還原設定')
            continue
        candidates.append((i, old, uv, None, None))
    if not candidates:
        return
    selected = [entry[0] for entry in candidates]
    skp_queries = skp.candidate_batches(triangles[selected],
                                       geometry=tuple(values[selected] for values in geometry),
                                       untextured=skp_slots, executor=pool)
    for (i, old, uv, overlap, initial_error), from_skp in zip(candidates, skp_queries):
        plan, index, name, triangle, loops = batch[i]
        if index in plan.failed:
            continue
        original, _, error = skp.resolve(triangle, from_skp, preferred=preferred.get(name, ()),
                                         geometry=(geometry[0][i], geometry[1][i]))
        if error:
            plan.failed[index] = (name, 'IGZ → 原 SKP：' + REASONS[error])
            continue
        if overlap is not None:
            chosen, uv, error = (None, None, initial_error)
            if skp_names[original].strip() == name:
                chosen, uv, error = resolve_anchored_overlap(d5, triangle, overlap, anchored[name],
                                                              textured, initial_error)
            if error:
                plan.failed[index] = (name, '同位置 D5A：' + REASONS[error])
                continue
            old = d5_names[chosen]
        plan.matches.setdefault(index, []).append((name, skp_names[original], old,
                                                 list(zip(loops, uv)) if uv is not None else []))


def prepare_faces(objects, archive_path, source_name, skp_file, stamp, materials, catalog, *, progress=None,
                  projection_independent=(), uv_periods=None, resume=None, timing=None):
    started = monotonic()
    metadata, points, slots = read_surface_file(skp_file, stamp)
    valid = nondegenerate(points)
    skp = SurfaceIndex(points[valid], slots[valid])
    del points, slots, valid
    skp_names = metadata['surface_names']
    preferred = defaultdict(list)
    for index, name in enumerate(skp_names):
        preferred[name.strip()].append(index)
    skp_ready = monotonic()
    uv_names = {name for name, (_, textures) in materials.items()
                if textures and name not in projection_independent}
    with ZipFile(archive_path) as archive:
        d5_names, d5, unused = load_d5_surfaces(archive, source_name, catalog, uv_names)
    d5_ready = monotonic()
    # All effective maps on these materials use D5's world projection.
    # Their material coverage is verified, and IGZ UVs stay available.
    textured = {index for index, name in enumerate(d5_names) if name in uv_names}
    d5_ids = {name: index for index, name in enumerate(d5_names)}
    d5.uv_periods = {d5_ids[name]: periods for name, periods in (uv_periods or {}).items()
                     if name in d5_ids}
    named, _ = name_candidates(preferred, metadata.get('names', ()), set(catalog).intersection(d5_ids))
    anchored = {name: d5_ids[target] for name, target in named.items() if target in materials}
    local_cache = LocalGeometry()
    plans = [MeshPlan(obj, local_cache=local_cache) for obj in objects]
    for plan in plans:
        plan.obj.data.calc_loop_triangles()
    total = sum(len(plan.obj.data.loop_triangles) for plan in plans)
    completed = []
    checked = 0

    def records():
        nonlocal checked
        for plan in plans:
            mesh = plan.obj.data
            key = resume.key(plan.obj) if resume else None
            saved = resume.load(key, len(mesh.polygons), len(mesh.loops)) if key else None
            if saved is not None:
                plan.finished, plan.failed = saved
                checked += len(mesh.loop_triangles)
                continue
            yield from world_triangles(plan)
            completed.append((plan, key))

    def finalize_completed():
        for plan, key in completed:
            groups = opening_groups(plan.obj.data)
            if groups:
                recheck_openings(plan, groups, skp, skp_names, preferred, d5, d5_ids, textured)
            plan.finished = plan.finish()
            # Keep one finalized mapping per polygon, including UVs.
            plan.matches.clear()
            if key is not None:
                resume.store(key, plan.finished, plan.failed)
        completed.clear()

    untextured = tuple(sorted(set(d5_ids.values()) - textured))
    skp_slots = tuple(range(len(skp_names)))
    rows = records()
    last_progress = monotonic()
    # Only NumPy's numeric candidate filtering runs on separate threads.
    # Blender reads and decisions on material overlap stay on the main thread.
    with ThreadPoolExecutor(max_workers=2) as pool:
        while batch := list(islice(rows, 4096)):
            if progress and monotonic() - last_progress >= 3:
                progress(checked, total)
                last_progress = monotonic()
            checked += len(batch)
            match_batch(batch, skp, skp_names, preferred, d5, d5_names, textured, untextured,
                        skp_slots, anchored, materials, catalog, pool)
            finalize_completed()
    finalize_completed()
    if timing is not None:
        timing.update(skp_index_load_seconds=skp_ready-started,
                      d5_mesh_index_seconds=d5_ready-skp_ready,
                      matching_seconds=monotonic()-d5_ready)
    if progress:
        progress(total, total)
    return plans, unused


def recovery_target(material):
    try:
        _, target = json.loads(material.get(MATERIAL, 'null'))
    except (TypeError, ValueError):
        return None
    return target if isinstance(target, str) else None


def surface_material(bpy, document, key, target):
    signature = json.dumps([key, target], ensure_ascii=False)
    digest = sha256(signature.encode()).hexdigest()[:24]
    name = 'D5_' + digest
    material = bpy.data.materials.get(name)
    if material is not None:
        if material.get(MATERIAL) == signature and material.get('ingetrazo_doc') == str(document):
            return material
        for candidate in bpy.data.materials:
            if candidate.get(MATERIAL) == signature and candidate.get('ingetrazo_doc') == str(document):
                return candidate
    # Updating the D5A must keep the existing Blender datablock and D5 ID.
    previous = [candidate for candidate in bpy.data.materials
                if candidate.get("ingetrazo_doc") == str(document)
                and recovery_target(candidate) == target]
    if len(previous) == 1:
        material = previous[0]
    else:
        material = bpy.data.materials.new(name)
    material[MATERIAL] = signature
    material['ingetrazo_doc'] = str(document)
    return material


def carry_confirmed_slots(obj, source, key):
    """Carry slots/UV for unchanged local faces of a rebuilt object."""
    saved = obj.data
    original_slots = saved.attributes.get(SOURCE_SLOT)
    if original_slots is None:
        return source

    from mathutils import Matrix
    from ingetrazo_io.build import ORIGIN_PROP

    def original_space(mesh):
        flat = mesh.get(ORIGIN_PROP)
        return Matrix([flat[i:i+4] for i in range(0, 16, 4)]) if flat else None

    def face_key(mesh, poly, material, original_uv, origin, generated_layer=False):
        # A canonical cycle preserves winding and rotation of the same face.
        loop_ids = tuple(poly.loop_indices)
        layer = mesh.uv_layers.active
        corners = []
        for i in loop_ids:
            vertex = mesh.vertices[mesh.loops[i].vertex_index]
            uv = ((0, 0) if generated_layer else original_uv.data[i].vector if original_uv is not None
                  else layer.data[i].uv if layer is not None else (0, 0))
            co = origin @ vertex.co if origin is not None else vertex.co
            corners.append((tuple(round(value, 6) for value in co),
                            tuple(round(value, 7) for value in uv)))
        offset = min(range(len(corners)), key=corners.__getitem__)
        return (material, tuple(corners[offset:] + corners[:offset])), loop_ids[offset:] + loop_ids[:offset]

    source_uv = saved.attributes.get(SOURCE_UV)
    old_uv = saved.uv_layers.active
    if source_uv is not None and old_uv is None:
        return source
    if not len(source.materials) or not len(saved.materials):
        return source
    saved_origin, source_origin = original_space(saved), original_space(source)
    slots = {}
    uniform = {}
    for poly in saved.polygons:
        slot = original_slots.data[poly.index].value
        original = saved.materials[slot]
        if not original:
            continue
        material = saved.materials[poly.material_index]
        if not material or not material.get(MATERIAL):
            uniform[original.name] = None
            continue
        signature, loops = face_key(saved, poly, original.name, source_uv, saved_origin,
                                    old_uv is not None and old_uv.name == 'D5 recovery')
        transfer_uv = tuple(tuple(old_uv.data[i].uv) for i in loops) if source_uv is not None else ()
        outcome = (material, transfer_uv)
        # A source slot can also follow changed geometry if all its previous
        # faces shared this target and the D5 mapping retained source UVs.
        sample_uv = tuple(uv for _, uv in signature[1])
        if transfer_uv and any(
                max(abs(a - b) for a, b in zip(old, new)) > 1e-6
                for old, new in zip(sample_uv, transfer_uv)):
            uniform[original.name] = None
        elif uniform.setdefault(original.name, material) != material:
            uniform[original.name] = None
        if signature in slots and slots[signature] != outcome:
            slots[signature] = None
        else:
            slots[signature] = outcome
    if not slots:
        return source

    used, assignments = {}, {}
    for poly in source.polygons:
        original = source.materials[poly.material_index]
        if not original:
            continue
        signature, loops = face_key(source, poly, original.name, None, source_origin)
        outcome = slots.get(signature)
        if outcome is None and signature not in slots:
            material = uniform.get(original.name)
            outcome = (material, ()) if material else None
        if not outcome:
            continue
        material, uv = outcome
        target = recovery_target(material)
        if target is None:
            continue
        used[target] = material
        assignments[poly.index] = (original.name, original.name, target, dict(zip(loops, uv)))
    for group in opening_groups(source):
        choices = {assignments[i][2] if i in assignments else None for i in group}
        if len(choices) > 1:
            for i in group:
                assignments.pop(i, None)
    if not assignments:
        return source
    # Install a per-object variant. The importer cache retains the source mesh.
    copied = source.copy()
    from types import SimpleNamespace
    proxy = SimpleNamespace(data=copied)
    reports = Counter((source, skp, target) for source, skp, target, _ in assignments.values())
    install_faces(MeshPlan(proxy), assignments, used, key,
                  {'matches': [[*row, count] for row, count in reports.items()], 'issues': []})
    proxy.data['bridge_recovery_daily_carry'] = True
    return proxy.data


def install_faces(plan, faces, slot_materials, key, summary):
    obj = plan.obj
    mesh = obj.data
    base_key = mesh.get('bridge_mesh_key')
    # Separate component instances can carry different overrides. Keep the
    # object, vertices, face ordering and transform; isolate only its data.
    if mesh.users > 1:
        mesh = mesh.copy()
        obj.data = mesh
    # Variants never qualify as original geometry in the importer cache.
    if 'bridge_mesh_key' in mesh:
        del mesh['bridge_mesh_key']
    mesh[BASE] = base_key or ''
    slots = {material.as_pointer(): index for index, material in enumerate(mesh.materials) if material}
    uv = {}
    if any(target in slot_materials for _, _, target, _ in faces.values()):
        original_slots = np.empty(len(mesh.polygons), 'i4')
        mesh.polygons.foreach_get('material_index', original_slots)
        source_slots = mesh.attributes.new(SOURCE_SLOT, 'INT', 'FACE')
        source_slots.data.foreach_set('value', original_slots)
    for index, (_, _, target, corners) in faces.items():
        material = slot_materials.get(target)
        if material is not None:
            pointer = material.as_pointer()
            if pointer not in slots:
                slots[pointer] = len(mesh.materials)
                mesh.materials.append(material)
            mesh.polygons[index].material_index = slots[pointer]
        uv.update(corners)
    if uv:
        layer = mesh.uv_layers.active or mesh.uv_layers.new(name='D5 recovery', do_init=False)
        values = np.empty((len(mesh.loops), 2), 'f4')
        layer.data.foreach_get('uv', values.ravel())
        source_uv = mesh.attributes.new(SOURCE_UV, 'FLOAT2', 'CORNER')
        source_uv.data.foreach_set('vector', values.ravel())
        indices = list(uv)
        values[indices] = [uv[index] for index in indices]
        layer.data.foreach_set('uv', values.ravel())
    mesh.update()
    mesh[REPORT] = json.dumps(summary, ensure_ascii=False)
    mesh[MARKER] = key


def restore_source_materials(mesh, rejected):
    """Restore the original slot and UV only for faces using rejected D5 materials."""
    rejected_indices = [index for index, material in enumerate(mesh.materials)
                        if material is not None and material.name in rejected]
    if not rejected_indices:
        return
    original = mesh.attributes.get(SOURCE_SLOT)
    if original is None:
        raise RuntimeError('橋接網格缺少原始材質槽，無法安全回退')
    current = np.empty(len(mesh.polygons), 'i4')
    mesh.polygons.foreach_get('material_index', current)
    mask = np.isin(current, rejected_indices)
    if mask.any():
        indices = np.empty_like(current)
        original.data.foreach_get('value', indices)
        current[mask] = indices[mask]
        mesh.polygons.foreach_set('material_index', current)
        original_uv = mesh.attributes.get(SOURCE_UV)
        if original_uv is not None:
            layer = mesh.uv_layers.active
            starts = np.empty_like(current)
            mesh.polygons.foreach_get('loop_start', starts)
            loops = np.repeat(mask, np.diff(starts, append=len(mesh.loops)))
            values = np.empty((len(mesh.loops), 2), 'f4')
            previous = np.empty_like(values)
            layer.data.foreach_get('uv', values.ravel())
            original_uv.data.foreach_get('vector', previous.ravel())
            values[loops] = previous[loops]
            layer.data.foreach_set('uv', values.ravel())
        mesh.update()
    for index in reversed(rejected_indices):
        mesh.materials.pop(index=index)


def summarize(plan, faces):
    counts = Counter((source, skp, old) for source, skp, old, _ in faces.values())
    failures = Counter(plan.failed.values())
    return {'matches': [[*row, count] for row, count in counts.items()],
            'issues': [[*row, count] for row, count in failures.items()]}


def combine_reports(reports):
    counts = Counter()
    failures = Counter()
    for report in reports:
        for source, skp, old, count in report['matches']:
            counts[source, skp, old] += count
        for source, reason, count in report['issues']:
            failures[source, reason] += count
    issues = defaultdict(list)
    for (source, reason), count in sorted(failures.items()):
        issues[source].append(f'{reason}（{count} 面）')
    matched = defaultdict(set)
    for source, _, old in counts:
        matched[source].add(old)
    return ({name: ' / '.join(sorted(values)) for name, values in sorted(matched.items())},
            {name: '；'.join(reasons) for name, reasons in issues.items()},
            {'matched_faces': sum(counts.values()), 'unmatched_faces': sum(failures.values()),
             'source_fallback_faces': sum(failures.values()),
             'appearance_pending_faces': sum(count for (_, reason), count in failures.items()
                                             if reason.startswith(('位置已核對', '同位置 D5A：已找到'))),
             'assignments': [{'igz': source, 'skp': skp, 'd5': old, 'faces': count}
                             for (source, skp, old), count in sorted(counts.items())]})
