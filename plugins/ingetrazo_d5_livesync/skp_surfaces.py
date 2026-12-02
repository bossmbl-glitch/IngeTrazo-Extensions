# SPDX-License-Identifier: GPL-3.0-or-later
"""Export the original SKP faces for the Blender worker, without editing the SKP."""
import json
import os
from tempfile import NamedTemporaryFile

try:
    from .fs_paths import Path
    from .skp_material_names import source_stamp
except ImportError:
    from fs_paths import Path
    from skp_material_names import source_stamp

FORMAT = 2
MAX_TRIANGLES = 5_000_000


def surface_metadata(data, stamp):
    metadata = json.loads(str(data['metadata']))
    if metadata.get('format') != FORMAT or metadata.get('stamp') != stamp:
        raise ValueError('原 SKP 的面索引需要更新')
    return metadata


def read_surface_file(path, stamp):
    import numpy as np

    with np.load(path, allow_pickle=False) as data:
        metadata = surface_metadata(data, stamp)
        points = data['points']
        slots = data['slots']
    if (points.shape != (len(slots), 3, 3) or not 0 < len(slots) <= MAX_TRIANGLES
            or slots.ndim != 1 or slots.dtype.kind != 'i' or slots.min() < 0
            or slots.max() >= len(metadata['surface_names']) or not np.isfinite(points).all()):
        raise ValueError('原 SKP 的面索引格式無效')
    return metadata, points, slots


def build_surface_file(source, cache):
    """Run inside IngeTrazo using its SKP ring reader and triangulator."""
    import numpy as np
    from openskp import SkpFile
    from formats.skp_openskp import _ring_raw
    from core.triangulate import earcut

    source, cache = Path(source), Path(cache)
    stamp = source_stamp(source)
    model = SkpFile.open(source).parse()
    materials = {material.id: material.name for material in model.materials if material.id is not None}
    names = ['No Material']
    slots_by_name = {names[0]: 0}
    parts = []
    part_slots = []
    definitions = {}
    instance_slots = {}
    count = 0
    skipped = 0

    def definition_surfaces(definition):
        nonlocal skipped
        xyz, front, back = [], [], []
        for face in definition.faces.values():
            rings = [_ring_raw(definition, loop) for loop in face.loops]
            if not rings or any(ring is None or len(ring) < 3 for ring in rings):
                skipped += 1
                continue
            if len(rings) == 1 and len(rings[0]) == 3:
                triangles = np.asarray(rings, dtype='f8')
            else:
                vertices = np.asarray([point for ring in rings for point in ring], dtype='f8')
                ring = vertices[:len(rings[0])]
                vectors = ring - ring[0]
                normal = np.cross(vectors[:-1], vectors[1:]).sum(axis=0)
                if not normal.any():
                    skipped += 1
                    continue
                axes = [axis for axis in range(3) if axis != int(np.argmax(abs(normal)))]
                cuts = np.cumsum([len(ring) for ring in rings[:-1]]).tolist()
                indices = earcut([tuple(point) for point in (vertices - vertices[0])[:, axes]], cuts)
                if not indices:
                    skipped += 1
                    continue
                triangles = vertices[indices]
            xyz.append(triangles)
            front.extend([face.material_id] * len(triangles))
            back.extend([getattr(face, 'back_material_id', None)] * len(triangles))
        points = np.concatenate(xyz) * 0.0254 if xyz else np.empty((0, 3, 3))
        return points, front, back

    def visit(definition, matrix, inherited, ancestors):
        nonlocal count, skipped
        key = id(definition)
        if key in ancestors or len(ancestors) >= 64:
            raise ValueError('原 SKP 的元件層級無法展開')
        if key not in definitions:
            definitions[key] = definition_surfaces(definition)
        points, front, back = definitions[key]
        if len(points):
            count += len(points)
            if count > MAX_TRIANGLES:
                raise ValueError('原 SKP 三角面數量超出目前支援範圍')
            palette_key = (key, inherited)
            if palette_key not in instance_slots:
                inherited_name = materials.get(inherited) or names[0]
                slots = []
                for first, second in zip(front, back):
                    name = materials.get(first) or materials.get(second) or inherited_name
                    if name not in slots_by_name:
                        slots_by_name[name] = len(names)
                        names.append(name)
                    slots.append(slots_by_name[name])
                instance_slots[palette_key] = np.asarray(slots, dtype='i4')
            parts.append(points @ matrix[:3, :3].T + matrix[:3, 3])
            part_slots.append(instance_slots[palette_key])
        for instance in definition.instances:
            child = model.definitions.get(instance.ref_idx)
            if child is None:
                skipped += 1
                continue
            values = instance.matrix
            divisor = values[12] if len(values) > 12 and values[12] else 1.0
            placement = np.eye(4)
            placement[:3, :3] = np.asarray(values[:9]).reshape(3, 3) / divisor
            placement[:3, 3] = np.asarray(values[9:12]) * (0.0254 / divisor)
            if not np.isfinite(placement).all():
                raise ValueError('原 SKP 含無效的元件位置')
            paint = instance.material_id if instance.material_id in materials else inherited
            visit(child, matrix @ placement, paint, ancestors | {key})

    visit(model.root, np.eye(4), None, set())
    if not count or source_stamp(source) != stamp:
        raise ValueError('原 SKP 沒有可核對的面，或讀取期間已變更')
    metadata = {'format': FORMAT, 'status': 'read', 'stamp': stamp, 'version': str(model.version),
                'names': [material.name for material in model.materials if material.name], 'surface_names': names,
                'triangles': count, 'skipped_records': skipped}
    cache.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=cache.parent, delete=False) as temporary:
        pending = Path(temporary.name)
        try:
            with temporary:
                np.savez(temporary, metadata=json.dumps(metadata, ensure_ascii=False),
                         points=np.concatenate(parts), slots=np.concatenate(part_slots))
            os.replace(pending, cache)
        finally:
            pending.unlink(missing_ok=True)
    return metadata


def prepare_surface_catalog(source, cache):
    from zipfile import BadZipFile

    source, cache = Path(source), Path(cache)
    try:
        stamp = source_stamp(source)
        # Key the file by the source stamp so concurrent sessions cannot
        # replace a different version of the model under a running worker.
        cache = cache.with_name(cache.stem + f'-v{FORMAT}-' + str(stamp[1]) + '-' + stamp[2][:16] + '.npz')
        try:
            metadata, _, _ = read_surface_file(cache, stamp)
        except (OSError, ValueError, TypeError, KeyError, BadZipFile):
            metadata = build_surface_file(source, cache)
        return {**metadata, 'surface_file': str(cache)}
    except Exception as error:
        return {'status': 'unavailable', 'error_type': type(error).__name__,
                'message': str(error).replace(str(source), source.name)}
