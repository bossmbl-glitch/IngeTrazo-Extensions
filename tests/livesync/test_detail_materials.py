from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock
from zipfile import ZipFile
import json

import test_recovery_start
from ingetrazo_d5_livesync.material_recovery import (
    MaterialRecovery, native_material_properties, read_appearance,
    unhandled_material_fields,
)


class NativeMaterialTests(TestCase):
    def test_d5_archive_maps_and_controls_are_registered_with_native_sdk(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            archive = folder / 'material.d5a'
            params = {'Diffuse (Color)': '(R=1,G=1,B=1,A=1)',
                      'OpacityMap': 'maps/alpha.jpg', 'AOMap': 'maps/ao.jpg',
                      'Height Map': 'maps/height.jpg', 'SpecularMap': 'maps/gloss.jpg',
                      'Opacity Intensity': 'X=0.5', 'Utiling': 'X=1.43', 'Vtiling': 'X=1.43',
                      'UVAngle': 'X=90', 'AoIntensity': 'X=1', 'Height Ratio': 'X=0.3'}
            detail = {'styleDatas': [{'bActive': True, 'elements': [{'materialData': {
                'id': 'mesh-material', 'keyForFurniture': 'custom', 'matInfo': json.dumps([
                    {'name': key, 'value': value} for key, value in params.items()
                ])}}]}]}
            with ZipFile(archive, 'w') as output:
                output.writestr('info.json', json.dumps({'detailInfo': json.dumps(detail)}))
                output.writestr('1.d5mesh', b'fixture')
                for name in ('OpacityMap', 'AOMap', 'Height Map', 'SpecularMap'):
                    output.writestr('textures/' + params[name], b'\xff\xd8\xfffixture')
            issues = {}
            materials, _ = read_appearance(archive, folder, generic=True, unavailable=set(),
                                            appearance_issues=issues)
            self.assertEqual(issues, {})
            self.assertEqual(len(materials['custom'][1]), 4)
            payload = native_material_properties(*materials['custom'])
            recover = MaterialRecovery.__new__(MaterialRecovery)
            recover.generic, recover.public = True, False
            recover.public_material_exports = {'internal': params}
            recover.exported_recovery_names = {'internal': 'custom'}
            recover.native_properties = {'internal': payload}
            sdk = SimpleNamespace(D5SetMaterialStringProperty=Mock(), D5SetMaterialFloatProperty=Mock())
            adapter = SimpleNamespace(sdk=sdk, converter=SimpleNamespace(material=Mock(), active_session='d5'))
            with recover.d5_send(adapter, initial=False):
                adapter.converter.material('id', 'internal', {})
            adapter.converter.material.assert_called_once_with('id', 'custom', {})
            sdk.D5SetMaterialStringProperty.assert_any_call('d5', 'id', 'OpacityMap', payload['OpacityMap'])
            sdk.D5SetMaterialStringProperty.assert_any_call('d5', 'id', 'AOMap', payload['AOMap'])
            sdk.D5SetMaterialStringProperty.assert_any_call('d5', 'id', 'Height Map', payload['Height Map'])
            sdk.D5SetMaterialStringProperty.assert_any_call('d5', 'id', 'SpecularMap', payload['SpecularMap'])
            sdk.D5SetMaterialFloatProperty.assert_any_call('d5', 'id', 'Opacity Intensity', .5)
            sdk.D5SetMaterialFloatProperty.assert_any_call('d5', 'id', 'Utiling', 1.43)
            sdk.D5SetMaterialFloatProperty.assert_any_call('d5', 'id', 'UVAngle', 90.)

    def test_unknown_map_and_invalid_transform_are_still_reported(self):
        params = {'Diffuse Map': 'maps/diffuse.png', 'Utiling': 'invalid',
                  'Unrecognized Map': 'map.tga'}
        self.assertEqual(set(unhandled_material_fields(params, native=True)),
                         {'Utiling', 'Unrecognized Map'})


class AnchoredOverlapTests(TestCase):
    def resolve(self, points, slots, expected=1, uv=None, error='ambiguous'):
        import numpy as np
        from ingetrazo_d5_livesync.recovery_faces import resolve_anchored_overlap
        from ingetrazo_d5_livesync.surface_coverage import SurfaceIndex
        query = np.asarray([(0., 0., 0.), (1., 0., 0.), (0., 1., 0.)])
        index = SurfaceIndex(np.asarray(points), np.asarray(slots), uv)
        choices = next(index.candidate_batches(query[None]))
        return resolve_anchored_overlap(index, query, choices, expected,
                                        {expected} if uv is not None else set(), error)

    def test_full_matching_side_can_ignore_reverse_face(self):
        tri = [(0., 0., 0.), (1., 0., 0.), (0., 1., 0.)]
        self.assertEqual(self.resolve([tri, tri[::-1]], [1, 2]), (1, None, None))

    def test_a_second_full_same_side_material_stays_ambiguous(self):
        tri = [(0., 0., 0.), (1., 0., 0.), (0., 1., 0.)]
        self.assertEqual(self.resolve([tri, tri], [1, 2]), (None, None, 'ambiguous'))

    def test_confirmed_floor_material_can_survive_partial_coplanar_overlap(self):
        tri = [(0., 0., 0.), (1., 0., 0.), (0., 1., 0.)]
        overlap = [(0., 0., 0.), (.4, 0., 0.), (0., .4, 0.)]
        self.assertEqual(self.resolve([tri, overlap], [1, 2]), (1, None, None))

    def test_different_competing_materials_covering_a_full_side_remain_ambiguous(self):
        tri = [(0., 0., 0.), (1., 0., 0.), (0., 1., 0.)]
        middle = (.5, .5, 0.)
        left = [tri[0], tri[1], middle]
        right = [tri[0], middle, tri[2]]
        self.assertEqual(self.resolve([tri, left, right], [1, 2, 3]), (None, None, 'ambiguous'))

    def test_exact_uv_anchor_keeps_the_matching_side(self):
        import numpy as np
        tri = [(0., 0., 0.), (1., 0., 0.), (0., 1., 0.)]
        front = np.asarray(tri)[:, :2]
        uv = np.array([front, front[::-1] + .5])
        slot, assigned, error = self.resolve([tri, tri[::-1]], [1, 1], uv=uv, error='uv_conflict')
        self.assertEqual((slot, error), (1, None))
        np.testing.assert_array_equal(assigned, front)
        self.assertEqual(self.resolve([tri, tri], [1, 1], uv=np.array([front, front + .5]),
                                     error='uv_conflict'), (None, None, 'uv_conflict'))


    def test_single_exact_reversed_cloth_triangle_keeps_its_own_uv(self):
        import numpy as np
        from ingetrazo_d5_livesync.recovery_faces import resolve_anchored_overlap
        from ingetrazo_d5_livesync.surface_coverage import SurfaceIndex

        query = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]])
        reverse = query[::-1]
        sliver = np.array([[0., .8, 0.], [.2, .1, 0.], [0., 0., 0.]])
        uv = np.array([reverse[:, :2], sliver[:, :2] + .13])

        for competing_slot in (1, 2):
            idx = SurfaceIndex(np.array([reverse, sliver]), np.array([1, competing_slot]), uv)
            idx.uv_periods = {1: (.2, .2)}
            candidates = next(idx.candidate_batches(query[None]))
            slot, mapped, error = resolve_anchored_overlap(idx, query, candidates, 1, {1}, 'uv_conflict')
            if competing_slot == 1:
                self.assertIsNone(error)
                self.assertEqual(slot, 1)
                np.testing.assert_array_equal(mapped, query[:, :2])
            else:
                self.assertEqual(error, 'uv_conflict')

        index = SurfaceIndex(np.array([reverse + [1.5e-6, 0, 0], sliver]),
                             np.array([1, 1]), uv)
        index.uv_periods = {1: (.2, .2)}
        candidates = next(index.candidate_batches(query[None]))
        self.assertFalse(candidates[2].any())
        slot, _, error = resolve_anchored_overlap(index, query, candidates, 1, {1}, 'uv_conflict')
        self.assertEqual((slot, error), (1, None))
