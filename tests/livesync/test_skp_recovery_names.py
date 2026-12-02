import json
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import numpy as np
import test_0911_trial8 as ui
from ingetrazo_d5_livesync import recovery_matching as engine
from ingetrazo_d5_livesync.skp_material_names import CATALOG_FILE,name_candidates,read_catalog


class NameRecoveryTests(TestCase):
    def test_exact_name_and_numbered_alias_require_three_unique_names(self):
        actual,_=name_candidates({'石材','*13','未確認'},['石材','*13'],{'石材':{},'材料13':{},'未確認':{}})
        self.assertEqual(actual,{'石材':'石材','*13':'材料13'})
        self.assertEqual(name_candidates({'石材 (2)'},['石材','石材','石材 (2)'],['石材 (2)'])[0],{})
        for skp,d5 in ((['*13','材料13'],['材料13']),
                       (['*13','*13'],['材料13']),
                       (['*13'],['材料13','材料13']),
                       (['*13'],['*13','材料13'])):
            with self.subTest(skp=skp,d5=d5):
                self.assertEqual(name_candidates({'*13'},skp,d5)[0],{})

    def test_name_verified_solid_material_does_not_need_geometric_match(self):
        triangle=np.array([[[0.,0,0],[1,0,0],[0,1,0]]])
        mesh=SimpleNamespace(name='石材',as_pointer=lambda:1)
        report={}
        with (patch.object(engine,'mesh_batches',return_value=[('石材',triangle,None)]),
              patch.object(engine,'mesh_chunks',return_value=[('石材',mesh,None,triangle+3,np.array([[0,1,2]]))])):
            self.assertEqual(engine.match_surfaces(None,None,None,set(),None,report,
                                                   skp_names=['石材'],d5_names=['石材']),({'石材':'石材'},[]))
        self.assertEqual(report['name_matches'],{'石材':'石材'})
        self.assertEqual(report['materials']['石材']['method'],'IGZ → SKP → D5A 材質名稱')

    def test_name_verified_textured_material_still_needs_uv(self):
        triangle=np.array([[[0.,0,0],[1,0,0],[0,1,0]]])
        mesh=SimpleNamespace(name='石材',as_pointer=lambda:1)
        report={}
        with (patch.object(engine,'mesh_batches',return_value=[('石材',triangle,np.zeros((1,3,2)))]),
              patch.object(engine,'mesh_chunks',return_value=[('石材',mesh,None,triangle+3,np.array([[0,1,2]]))])):
            result=engine.match_surfaces(None,None,None,{'石材'},None,report,
                                         available={'石材'},skp_names=['石材'],d5_names=['石材'])
        self.assertEqual(result,({},[]))
        self.assertEqual(report['name_matches'],{'石材':'石材'})
        self.assertIn('貼圖位置',report['issues']['石材'])

    def test_fallback_geometry_cannot_take_a_name_reserved_for_another_slot(self):
        triangle=np.array([[[0.,0,0],[1,0,0],[0,1,0]]])
        mesh=SimpleNamespace(name='物件',as_pointer=lambda:1)
        arrays=[('橡木',triangle,None),('玻璃',triangle+3,None)]
        items=[('橡木',mesh,None,triangle+3,np.array([[0,1,2]])),
               ('其他',mesh,None,triangle,np.array([[0,1,2]]))]
        report={}
        with patch.object(engine,'mesh_batches',return_value=arrays),patch.object(engine,'mesh_chunks',return_value=items):
            mapping,_=engine.match_surfaces(None,None,None,set(),None,report,available={'橡木','玻璃'},
                                            skp_names=['橡木'],d5_names=['橡木','玻璃'])
        self.assertEqual(mapping,{'橡木':'橡木'})
        self.assertIn('其他',report['issues'])

    def test_unresolved_name_can_still_be_recovered_using_face_evidence(self):
        triangle=np.array([[[0.,0,0],[1,0,0],[0,1,0]]])
        mesh=SimpleNamespace(name='物件',as_pointer=lambda:1)
        arrays=[('橡木',triangle,None),('舊名玻璃',triangle+3,None)]
        items=[('橡木',mesh,None,triangle+6,np.array([[0,1,2]])),
               ('新名玻璃',mesh,None,triangle+3,np.array([[0,1,2]]))]
        with patch.object(engine,'mesh_batches',return_value=arrays),patch.object(engine,'mesh_chunks',return_value=items):
            mapping,_=engine.match_surfaces(None,None,None,set(),None,available={'橡木','舊名玻璃'},
                                            skp_names=['橡木','舊名玻璃'],d5_names=['橡木','舊名玻璃'])
        self.assertEqual(mapping,{'橡木':'橡木','新名玻璃':'舊名玻璃'})

    def test_reader_cache_is_reused_only_for_same_original_file(self):
        from tempfile import TemporaryDirectory
        from ingetrazo_d5_livesync import skp_material_names as names
        with TemporaryDirectory() as folder:
            path=Path(folder)/'one.skp'
            cache=Path(folder)/'cache.json'
            other=Path(folder)/'two.skp'
            path.write_bytes(b'one')
            other.write_bytes(b'two')
            def read(candidate):
                return {'status':'read','format':names.CATALOG_FORMAT,'stamp':names.source_stamp(candidate),'names':[candidate.stem]}
            with patch.object(names,'read_catalog',side_effect=read) as read_mock:
                self.assertEqual(names.read_catalog_cached(path,cache)['names'],['one'])
                self.assertTrue(names.read_catalog_cached(path,cache)['cache_hit'])
                self.assertEqual(names.read_catalog_cached(other,cache)['names'],['two'])
                self.assertEqual(read_mock.call_count,2)

    def test_host_reader_reports_failed_skp_file_without_mutating_it(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as folder:
            file=Path(folder)/'original.skp'
            file.write_bytes(b'bad')
            reader=SimpleNamespace(open=lambda path:(_ for _ in ()).throw(ValueError('unreadable')))
            with patch.dict('sys.modules',{'openskp':SimpleNamespace(SkpFile=reader)}):
                self.assertEqual(read_catalog(file)['status'],'unavailable')
            self.assertEqual(file.read_bytes(),b'bad')


class CatalogTaskTests(TestCase):
    setUpClass = ui.UiTests.__dict__['setUpClass']
    setUp = ui.UiTests.setUp
    baseline = ui.UiTests.baseline
    session = ui.UiTests.session
    panel = ui.UiTests.panel
    isolated_panel = ui.UiTests.isolated_panel

    def test_generic_catalog_is_written_to_its_own_session(self):
        panel=self.isolated_panel()
        project=self.directory/'project'
        profile=project/'d5-material-recovery'
        profile.mkdir(parents=True)
        (profile/'profile.json').write_text(json.dumps({'source':'old.skp','matching':'surfaces-v1'}))
        answer={'status':'read','stamp':[1,1],'names':['石材']}
        with patch('ingetrazo_d5_livesync.skp_surfaces.prepare_surface_catalog',return_value=answer) as reader:
            panel.start_skp_catalog(project,'override.skp')
            self.assertTrue(panel.skp_catalog_task.wait(5000))
        self.assertEqual(reader.call_args.args[0],'override.skp')
        self.assertEqual(json.loads((panel.session.directory/CATALOG_FILE).read_text()),answer)
