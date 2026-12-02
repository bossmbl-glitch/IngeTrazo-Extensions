from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED
import json

import numpy as np

import test_recovery_start  # initializes the package import path
from ingetrazo_d5_livesync.material_recovery import MaterialRecovery
from ingetrazo_d5_livesync.recovery_faces import (MeshPlan, OPENING_FALLBACK, REASONS,
                                                combine_reports, recheck_openings)
from ingetrazo_d5_livesync.surface_coverage import SurfaceIndex


def xy(rows):
    return np.pad(np.asarray(rows, dtype='f8'), ((0, 0), (0, 0), (0, 1)))


class SurfaceCoverageTests(TestCase):
    def test_broad_phase_exact_proof_does_not_hide_competitor_or_uv(self):
        from ingetrazo_d5_livesync import surface_coverage
        query = xy([[(0, 0), (3, 0), (0, 3)], [(8, 0), (11, 0), (8, 3)],
                    [(16, 0), (19, 0), (16, 3)]])
        partial = xy([[ (.5, .5), (1, .5), (.5, 1)]])
        archive = np.concatenate([query, partial, partial+[8,0,0], partial+[16,0,0]])
        slots = np.asarray([0,1,2,0,3,2])
        uv = archive[:, :, :2].copy()
        uv[-1] += 0.5
        index = SurfaceIndex(archive, slots, uv)
        baseline = [index.resolve(t, c, textured={2})
                    for t, c in zip(query, index.candidate_batches(query))]
        with (patch.object(surface_coverage,'MAX_BROAD_PAIRS',4),
              patch.object(surface_coverage,'CANDIDATE_PAIR_BATCH',1),
              ThreadPoolExecutor(max_workers=2) as pool):
            actual = [index.resolve(t,c,textured={2}) for t,c in zip(
                query,index.candidate_batches(query,untextured=(0,1,3),executor=pool))]
        self.assertEqual(actual,baseline)
        self.assertEqual(actual,[(0,None,None),(None,None,'ambiguous'),(2,None,'uv_conflict')])

    def test_resume_reopens_exact_input_and_rejects_stale_or_invalid_face_count(self):
        from ingetrazo_d5_livesync.surface_resume import SurfaceResume
        with TemporaryDirectory() as directory:
            path=Path(directory)/'resume.sqlite3'
            faces={0:('igz','skp','d5',{2:[0.25,0.5]})}
            failed={1:('igz','ambiguous')}
            with SurfaceResume(path,'actual input') as resume:
                resume.store('mesh signature',faces,failed)
            with SurfaceResume(path,'actual input') as resume:
                self.assertEqual(resume.load('mesh signature',2,3),(faces,failed))
                self.assertIsNone(resume.load('mesh signature',2,2))
            with SurfaceResume(path,'changed input') as resume:
                self.assertIsNone(resume.load('mesh signature',2,3))

    def test_streamed_scope_document_matches_original_json_bytes(self):
        from ingetrazo_d5_livesync.layer_scope import write_large_document
        document={'format':'igz','scene':{'groups':[{'面':i} for i in range(257)],
                                         'protos':[], 'other':{'value':[3,1,2]}}}
        with TemporaryDirectory() as directory:
            path=Path(directory)/'scope.igz'
            with ZipFile(path,'w',compression=ZIP_DEFLATED,compresslevel=1) as archive:
                write_large_document(archive,document)
            with ZipFile(path) as archive:
                self.assertEqual(archive.read('document.json'),
                                 json.dumps(document,ensure_ascii=False,separators=(',',':')).encode())

    def test_opening_uses_one_confirmed_surface_without_changing_neighbor(self):
        triangles = xy([[(0, 0), (1, 0), (0, 1)], [(0, 1), (1, 0), (1, 1)]])
        competitor = xy([[(.6, .6), (.9, .6), (.6, .9)]])
        for case in ('covered', 'd5_gap', 'skp_conflict', 'different_targets', 'textured'):
            with self.subTest(case=case):
                plan = MeshPlan(None)
                plan.matches[0] = [('paint', 'paint', 'ceiling', [])]
                plan.matches[2] = [('paint', 'paint', 'panel', [])]
                if case == 'different_targets':
                    plan.matches[1] = [('paint', 'paint', 'panel', [])]
                else:
                    plan.failed[1] = ('paint', '同位置 D5A：' + REASONS['ambiguous'])
                d5_triangles = triangles[:1] if case == 'd5_gap' else triangles
                d5 = SurfaceIndex(np.concatenate([d5_triangles, competitor]),
                                  np.asarray([0] * len(d5_triangles) + [1]))
                skp = SurfaceIndex(triangles, np.asarray([0, 1 if case == 'skp_conflict' else 0]))
                rows = [(plan, i, 'paint', triangle, np.arange(i * 3, i * 3 + 3))
                        for i, triangle in enumerate(triangles)]
                with patch('ingetrazo_d5_livesync.recovery_faces.world_triangles', return_value=iter(rows)):
                    recheck_openings(plan, ([0, 1],), skp, ['paint', 'other'], {'paint': [0]},
                                     d5, {'ceiling': 0, 'panel': 1}, {0} if case == 'textured' else ())
                faces = plan.finish()
                self.assertEqual(faces[2][2], 'panel')
                if case == 'covered':
                    self.assertEqual([faces[i][2] for i in (0, 1)], ['ceiling', 'ceiling'])
                    self.assertEqual(plan.failed, {})
                else:
                    self.assertEqual(set(faces), {2})
                    self.assertEqual(plan.failed, {i: ('paint', OPENING_FALLBACK) for i in (0, 1)})

    def resolve(self, query, source, slots, *, uv=None, textured=()):
        index = SurfaceIndex(source, np.asarray(slots), uv)
        queries = zip(query, index.candidate_batches(query))
        return [index.resolve(triangle, candidates, textured=textured)
                for triangle, candidates in queries]

    def test_a_different_diagonal_recovers_same_texture_position(self):
        query = xy([[(0, 0), (1, 0), (1, 1)], [(0, 0), (1, 1), (0, 1)]])
        archive = xy([[(0, 0), (1, 0), (0, 1)], [(1, 0), (1, 1), (0, 1)]])
        uv = archive[..., :2] * [3., 2.] + [.1, -.5]
        rows = self.resolve(query, archive, [4, 4], uv=uv, textured={4})
        for triangle, (slot, values, error) in zip(query, rows):
            self.assertEqual((slot, error), (4, None))
            np.testing.assert_allclose(values, triangle[:, :2] * [3., 2.] + [.1, -.5])

    def test_partial_overlap_overrides_cannot_be_hidden_by_an_exact_match(self):
        query = xy([[(0, 0), (3, 0), (0, 3)]])
        part = xy([[(.5, .5), (1, .5), (.5, 1)]])
        result, = self.resolve(query, np.concatenate([query, part]), [1, 2])
        self.assertEqual(result, (None, None, 'ambiguous'))

    def test_exact_and_partial_candidates_in_same_slot_keep_uv_check(self):
        query = xy([[(0, 0), (3, 0), (0, 3)]])
        part = xy([[(.5, .5), (1, .5), (.5, 1)]])
        archive = np.concatenate([query, part])
        solid, = self.resolve(query, archive, [2, 2])
        self.assertEqual(solid, (2, None, None))
        uv = archive[..., :2].copy()
        uv[1] += 1
        textured, = self.resolve(query, archive, [2, 2], uv=uv, textured={2})
        self.assertEqual(textured, (2, None, 'uv_conflict'))

    def test_candidate_subbatches_keep_same_match_and_order(self):
        from unittest.mock import patch
        from ingetrazo_d5_livesync import surface_coverage
        triangle = xy([[(0, 0), (1, 0), (0, 1)]])
        query = np.concatenate([triangle, triangle + [10, 10, 0]])
        archive = np.concatenate([triangle, triangle[:, ::-1], query[1:]])
        slots = [3, 3, 4]
        base = self.resolve(query, archive, slots)
        with patch.object(surface_coverage, 'CANDIDATE_PAIR_BATCH', 1):
            self.assertEqual(self.resolve(query, archive, slots), base)

    def test_duplicate_patches_do_not_count_a_hole_as_covered(self):
        query = xy([[(0, 0), (1, 0), (0, 1)]])
        half = xy([[(0, 0), (.5, 0), (0, 1)]])
        result, = self.resolve(query, np.concatenate([half, half]), [1, 1])
        self.assertEqual(result, (None, None, 'partial'))

    def test_adjacent_or_nearby_parallel_triangles_do_not_steal_material(self):
        query = xy([[(0, 0), (1, 0), (0, 1)]])
        other = xy([[(1, 0), (1, 1), (0, 1)]])
        result, = self.resolve(query, np.concatenate([query, other, query + [0, 0, .001]]), [3, 4, 5])
        self.assertEqual(result, (3, None, None))

    def test_identical_triangles_with_conflicting_uv_are_not_reused(self):
        query = xy([[(0, 0), (1, 0), (0, 1)]])
        source = np.concatenate([query, query[:, ::-1]])
        uv = source[:, :, :2].copy()
        uv[1] += .5
        result, = self.resolve(query, source, [3, 3], uv=uv, textured={3})
        self.assertEqual(result, (3, None, 'uv_conflict'))

    def test_uv_seam_cannot_be_collapsed_to_different_triangulation(self):
        query = xy([[(0, 0), (1, 0), (1, 1)]])
        archive = xy([[(0, 0), (1, 0), (0, 1)], [(1, 0), (1, 1), (0, 1)]])
        uv = archive[..., :2].copy()
        uv[1] += 1
        result, = self.resolve(query, archive, [4, 4], uv=uv, textured={4})
        self.assertEqual(result, (4, None, 'uv_conflict'))

    def test_two_existing_faces_with_same_name_keep_distinct_overrides(self):
        mesh = MeshPlan(None)
        mesh.matches[0] = [('共用材質', '原材料', '改名玻璃', [])]
        mesh.matches[1] = [('共用材質', '原材料', '鐵框', [])]
        faces = mesh.finish()
        self.assertEqual(faces[0][2], '改名玻璃')
        self.assertEqual(faces[1][2], '鐵框')
        matched, issues, summary = combine_reports([{'matches': [
            [f[0], f[1], f[2], 1] for f in faces.values()], 'issues': []}])
        self.assertEqual(summary['matched_faces'], 2)
        self.assertEqual(matched, {'共用材質': '改名玻璃 / 鐵框'})
        self.assertEqual(issues, {})

    def test_different_slots_inside_one_face_require_separate_review(self):
        mesh = MeshPlan(None)
        mesh.matches[0] = [('共用材質', '原材料', '玻璃', []),
                          ('共用材質', '原材料', '鐵框', [])]
        self.assertEqual(mesh.finish(), {})
        self.assertIn('單一 IGZ 面', mesh.failed[0][1])

    def test_converter_uses_the_d5a_slot_name_without_replacing_the_material_id(self):
        recovery = MaterialRecovery.__new__(MaterialRecovery)
        recovery.generic = True
        recovery.public = False
        recovery.exported_recovery_names = {'D5_private_name': '案場改名玻璃'}
        register = Mock()
        converter = SimpleNamespace(material=register, active_session='session')
        with recovery.d5_send(SimpleNamespace(sdk=SimpleNamespace(), converter=converter), initial=False):
            converter.material('stable-id', 'D5_private_name', {})
        register.assert_called_once_with('stable-id', '案場改名玻璃', {})
