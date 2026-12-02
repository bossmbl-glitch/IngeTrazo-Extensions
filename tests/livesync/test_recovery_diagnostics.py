"""Local archives and Qt setup failures must remain diagnosable before sync."""
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np
import test_0911_trial8 as ui
from ingetrazo_d5_livesync.material_recovery import UnsupportedAppearance,unhandled_material_fields
from ingetrazo_d5_livesync.perf_diagnostics import export_bundle
from ingetrazo_d5_livesync.recovery_diagnostics import MATCH_FILE,SETUP_FILE,TEXT_FILE,match_report,setup_report
from ingetrazo_d5_livesync.recovery_matching import merge_boundary_segments,planar_boundary,record_candidates,resolve_candidates,triangle_keys
from ingetrazo_d5_livesync.transport import write_json


class RecoveryDiagnosticsTests(TestCase):
    setUpClass = ui.UiTests.__dict__['setUpClass']
    setUp = ui.UiTests.setUp
    baseline = ui.UiTests.baseline
    session = ui.UiTests.session
    panel = ui.UiTests.panel
    isolated_panel = ui.UiTests.isolated_panel

    def test_selection_failure_is_visible_in_zip_without_session(self):
        from ingetrazo_d5_livesync.light_data import KEY
        from PySide6.QtWidgets import QFileDialog,QMessageBox
        panel=self.isolated_panel()
        panel.session=panel.process=None
        project_id='f'*32
        panel.app.scene.plugin_data[KEY]={'bridge_project_id':project_id}
        project=self.directory/project_id
        project.mkdir()
        target=self.directory/'輸出診斷.zip'
        unsupported=UnsupportedAppearance({'玻璃':['Diffuse Map 無法讀取'],'地板':['Utiling_D']},75)

        def choose_or_close(dialog):
            if dialog.windowTitle()=='首次設定 D5 舊材質':
                dialog.defaultButton().click()

        with (
            patch.dict('os.environ',{'LOCALAPPDATA':str(self.directory)}),
            patch.object(panel,'ensure_project',return_value=project),
            patch('ingetrazo_d5_livesync.material_recovery.install_recovery',side_effect=unsupported),
            patch.object(QMessageBox,'exec',choose_or_close),
            patch.object(QFileDialog,'getOpenFileName',side_effect=[(str(self.directory/'成品.d5a'),''),(str(self.directory/'原模.skp'),'')]),
        ):
            self.assertFalse(panel.choose_material_recovery())
            self.assertTrue(panel.recovery_setup_path().is_file())
            report=panel.recovery_diagnostic()
            panel.last_recovery_diagnostic=(None,{})
            self.assertEqual(panel.recovery_diagnostic(),report)
            with patch.object(QFileDialog,'getSaveFileName',return_value=(str(target),'')), patch.object(QMessageBox,'information'):
                panel.export_performance_bundle()
        with ZipFile(target) as package:
            setup=json.loads(package.read(SETUP_FILE))
            self.assertEqual(setup['catalog_materials'],75)
            self.assertEqual(setup['issues'],unsupported.issues)
            self.assertEqual(setup['d5a'],'成品.d5a')
            self.assertIn('地板',package.read(TEXT_FILE).decode('utf-8-sig'))
            self.assertNotIn(MATCH_FILE,package.namelist())
            self.assertFalse(any(n.endswith(('.igz','.d5a','.skp','.blend')) for n in package.namelist()))

    def test_latest_setup_does_not_mix_an_earlier_worker_result(self):
        case=self.directory/'logs';case.mkdir()
        previous=match_report('blocked','a'*32,1,issues={'舊': '缺面'})
        write_json(case/MATCH_FILE,previous)
        setup=setup_report('validated','試送.d5a','原模.skp')
        target=self.directory/'report.zip'
        export_bundle(case,target,'{}',recovery_setup=setup)
        with ZipFile(target) as package:
            self.assertNotIn(MATCH_FILE,package.namelist())
        newest=match_report('blocked','a'*32,2,matched={'木':'D5 木'},issues={'玻璃':'面不符'},
                            evidence={'materials':{'玻璃':{'igz_triangles':12,'same_name_d5_triangles':10}}})
        write_json(case/MATCH_FILE,newest)
        export_bundle(case,target,'{}',recovery_setup=setup)
        with ZipFile(target) as package:
            self.assertEqual(json.loads(package.read(MATCH_FILE)),newest)
            text=package.read(TEXT_FILE).decode('utf-8-sig')
            self.assertIn('IGZ 12 個三角面，同名 D5 10 個',text)
            self.assertIn('木 → D5 木',text)

    def test_inactive_uv_settings_do_not_block(self):
        self.assertEqual(unhandled_material_fields({'Utiling_N':'X=3.0'}),[])
        self.assertIn('Utiling_N',unhandled_material_fields({'Normal Map One':'maps/normal.png','Utiling_N':'X=3.0'}))


class SpatialRecoveryEvidenceTests(TestCase):
    def test_collinear_subdivision_has_same_boundary(self):
        large=np.asarray([[[0,0,0],[2,0,0],[0,1,0]]],dtype=float)
        split=np.asarray([[[0,0,0],[1,0,0],[0,1,0]],[[1,0,0],[2,0,0],[0,1,0]]],dtype=float)
        original,changed=(planar_boundary([m],0) for m in (large,split))
        self.assertFalse(np.array_equal(original,changed))
        self.assertTrue(np.array_equal(merge_boundary_segments(original),merge_boundary_segments(changed)))

    def test_materials_can_be_proved_by_different_geometry_methods(self):
        from collections import defaultdict
        a=triangle_keys(np.asarray([[[0,0,0],[1,0,0],[0,1,0]]]))[0]
        b=triangle_keys(np.asarray([[[3,0,0],[4,0,0],[3,1,0]]]))[0]
        proofs=defaultdict(dict)
        record_candidates({'a':a},{'a':a},proofs,(0,0.0))
        record_candidates({'b':b},{'b':b},proofs,(1,0.5))
        self.assertEqual(resolve_candidates(['a','b'],['a','b'],proofs),({'a':'a','b':'b'},{}))
        self.assertNotEqual(proofs['a']['a'],proofs['b']['b'])

    def test_new_boundary_corner_inherits_verified_uv(self):
        from types import SimpleNamespace
        from ingetrazo_d5_livesync import recovery_matching as engine
        original=np.asarray([[[0.,0,0],[2,0,0],[0,1,0]]])
        split=np.asarray([[[0.,0,0],[1,0,0],[0,1,0]],[[1,0,0],[2,0,0],[0,1,0]]])
        uv=np.asarray([[[0.,0],[1,0],[0,1]]])
        mesh=SimpleNamespace(name='地板',as_pointer=lambda:1)
        report={}
        with (patch.object(engine,'mesh_batches',return_value=[('舊',original,uv)]),
              patch.object(engine,'mesh_chunks',return_value=[('新',mesh,None,split,np.array([[0,1,2],[1,3,2]]))])):
            materials,prepared=engine.match_surfaces(None,None,None,{'舊'},None,report)
        self.assertEqual(materials,{'新':'舊'})
        _,loops,written=prepared[0]
        self.assertTrue(np.all(written[loops==1]==[.5,0.]))
        self.assertEqual(report['materials']['新']['interpolated_uv_corners'],1)

    def test_conflicting_edge_interpolation_is_rejected(self):
        from ingetrazo_d5_livesync import recovery_matching as engine
        corners=np.asarray([[[0,0,0],[2000,0,0],[0,1000,0]]]*2)
        uv=np.asarray([[[0.,0],[1,0],[0,1]],[[.5,0],[1,0],[0,1]]])
        with self.assertRaisesRegex(ValueError,'不同 UV'):
            engine.interpolate_edge_uv(np.array([1000,0,0]),corners,uv)

    def test_uncertain_uv_and_unsupported_finish_leave_other_materials_available(self):
        from types import SimpleNamespace
        from ingetrazo_d5_livesync import recovery_matching as engine
        face=np.asarray([[[0.,0,0],[1,0,0],[0,1,0]]])
        mesh=SimpleNamespace(name='兩款測試',as_pointer=lambda:1)
        with (
            patch.object(engine,'mesh_batches',return_value=[('木',face,None),('銀',face+3,None),('玻璃',face+6,None)]),
            patch.object(engine,'mesh_chunks',return_value=[(name,mesh,None,face+3*i,np.array([[i*3,i*3+1,i*3+2]]))
                                                         for i,name in enumerate(('木','銀','玻璃'))]),
        ):
            report={}
            mapping,writes=engine.match_surfaces(None,None,None,{'銀'},None,report,available={'木','銀'})
        self.assertEqual(mapping,{'木':'木'})
        self.assertEqual(writes,[])
        self.assertIn('UV',report['issues']['銀'])
        self.assertIn('缺少可用的還原設定',report['issues']['玻璃'])


class StartMaterialRecoveryTests(TestCase):
    setUpClass = ui.UiTests.__dict__['setUpClass']
    setUp = ui.UiTests.setUp
    baseline = ui.UiTests.baseline
    session = ui.UiTests.session
    panel = ui.UiTests.panel
    isolated_panel = ui.UiTests.isolated_panel
    def test_selecting_files_starts_one_sync_even_if_paused_and_material_has_warnings(self):
        from ingetrazo_d5_livesync.light_data import KEY
        from PySide6.QtWidgets import QFileDialog,QMessageBox
        panel=self.isolated_panel()
        panel.session=panel.process=None
        project_id='f'*32
        panel.app.scene.plugin_data[KEY]={'bridge_project_id':project_id}
        project=self.directory/project_id
        project.mkdir()
        panel.schedule.paused=True

        def begin(*, reapply_materials):
            self.assertTrue(reapply_materials)
            panel.checking=True

        with (
            patch.dict('os.environ',{'LOCALAPPDATA':str(self.directory)}),
            patch.object(panel,'ensure_project',return_value=project),
            patch.object(panel,'start',side_effect=begin) as start,
            patch('ingetrazo_d5_livesync.material_recovery.install_recovery',
                  return_value={'catalog_materials':75,'issues':{'玻璃':['Diffuse Map 無法讀取']}}),
            patch.object(QMessageBox,'exec',lambda dialog:dialog.defaultButton().click()),
            patch.object(QFileDialog,'getOpenFileName',side_effect=[(str(self.directory/'成品.d5a'),''),(str(self.directory/'原模.skp'),'')]),
        ):
            panel.start_material_recovery()
            start.assert_called_once_with(reapply_materials=True)
        self.assertTrue(panel.schedule.paused)
        self.assertEqual(panel.recovery_diagnostic()['stage'],'validated_with_warnings')


class IndependentGridTests(TestCase):
    def test_different_axis_rounding_can_verify_without_guessing(self):
        from collections import defaultdict
        from ingetrazo_d5_livesync import recovery_matching as engine
        # X is on the standard grid boundary. Y is on the shifted grid boundary.
        a=np.asarray([[[.00049,-.00001,0.],[1.00049,-.00001,0.],[.00049,.99999,0.]]])
        b=a+[.00002,.00002,0.]
        assert not np.array_equal(engine.triangle_keys(a,0.)[0],engine.triangle_keys(b,0.)[0])
        assert not np.array_equal(engine.triangle_keys(a,.5)[0],engine.triangle_keys(b,.5)[0])
        proofs=defaultdict(dict)
        engine.verify_named_grids({'地板':[a]},{'地板':[b]},['地板'],proofs)
        self.assertIn('地板',proofs['地板'])
        bad=defaultdict(dict)
        engine.verify_named_grids({'地板':[a]},{'地板':[b+[.02,0.,0.]]},['地板'],bad)
        self.assertFalse(bad)

    def test_exporter_missing_recovered_diffuse_marks_material_for_source_retry(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from ingetrazo_d5_livesync.material_recovery import MaterialRecovery
        recovery=MaterialRecovery.__new__(MaterialRecovery)
        recovery.generic=True
        recovery.public=False
        recovery.expected_diffuse={'橡木'}
        vendor=SimpleNamespace(material=Mock())
        adapter=SimpleNamespace(sdk=SimpleNamespace(),converter=vendor)
        with recovery.d5_send(adapter, initial=False):
            vendor.material('id', '橡木', {})
            self.assertEqual(set(recovery.export_rejections), {'橡木'})
        vendor.material.assert_not_called()


class MixedMaterialStartTests(TestCase):
    setUpClass = ui.UiTests.__dict__['setUpClass']
    setUp = ui.UiTests.setUp
    baseline = ui.UiTests.baseline
    session = ui.UiTests.session
    panel = ui.UiTests.panel
    isolated_panel = ui.UiTests.isolated_panel

    def test_legacy_start_needs_no_separate_source_material_confirmation(self):
        from PySide6.QtWidgets import QMessageBox
        panel=self.isolated_panel()
        panel.session=panel.process=None
        project=self.directory/('e'*32)
        profile=project/'d5-material-recovery'
        profile.mkdir(parents=True)
        (profile/'profile.json').write_text('{}')
        blender=self.directory/'blender.exe';blender.touch()
        d5=self.directory/'d5';d5.mkdir();(d5/'d5_launcher.exe').touch()
        panel.blender.setText(str(blender))
        panel.d5.setText(str(d5))

        with (
            patch.dict('os.environ',{'LOCALAPPDATA':str(self.directory)}),
            patch.object(panel,'ensure_project',return_value=project),
            patch.object(panel,'detect'),
            patch('ingetrazo_d5_livesync.panel.launch'),
        ):
            with patch.object(QMessageBox, 'question') as prompt:
                panel.start()
            prompt.assert_not_called()
            config = json.loads((panel.session.directory/'config.json').read_text())
            self.assertNotIn('allow_source_material_fallback', config)
            panel.timer.stop()
            panel.log_file.close()
            panel.process = None


class MatchRecheckTests(TestCase):
    def test_old_or_incomplete_matching_is_rechecked_after_restart(self):
        from ingetrazo_d5_livesync.material_recovery import (
            cached_material_match, MATERIAL_MAP, MATCHER_REVISION, PROFILE_MARKER,
        )
        digest='1'*64
        saved={'archive':digest,'mapping':{'a':'b'},'unresolved':{'c':'issue'}}
        scene={PROFILE_MARKER:digest,MATERIAL_MAP:json.dumps(saved)}
        self.assertEqual(cached_material_match(scene,digest,first_check=True),(None,'matcher_updated'))
        saved['matcher']=MATCHER_REVISION
        scene[MATERIAL_MAP]=json.dumps(saved)
        self.assertEqual(cached_material_match(scene,digest,first_check=True),(None,'retry_incomplete'))
        self.assertEqual(cached_material_match(scene,digest,first_check=False),(saved,'cached'))
        saved['unresolved']={}
        scene[MATERIAL_MAP]=json.dumps(saved)
        self.assertEqual(cached_material_match(scene,digest,first_check=True),(None,'unconfirmed'))
        scene['bridge_has_receipt']=True
        self.assertEqual(cached_material_match(scene,digest,first_check=True),(saved,'cached'))

    def test_material_with_triangles_on_different_grids_can_recover_uv(self):
        from types import SimpleNamespace
        from ingetrazo_d5_livesync import recovery_matching as engine
        a=np.array([[[.00049,0,0],[1.00049,0,0],[.00049,1,0]],
                    [[1.99999,0,0],[2.99999,0,0],[1.99999,1,0]]])
        b=(a+[.00002,0,0])[:,[1,2,0]]
        uv=np.array([[[0.,0],[1,0],[0,1]],[[.3,.4],[.5,.4],[.3,.6]]])
        self.assertIsNotNone(engine.pair_nearby_triangles(a,b))
        self.assertIsNone(engine.pair_nearby_triangles(a,b+[.003,0,0]))
        mesh=SimpleNamespace(name='橡木',as_pointer=lambda:1)
        with (
            patch.object(engine,'mesh_batches',return_value=[('橡木',a,uv)]),
            patch.object(engine,'mesh_chunks',return_value=[('橡木',mesh,None,b,np.array([[1,2,0],[4,5,3]]))]),
        ):
            report={}
            mapping,prepared=engine.match_surfaces(None,None,None,{'橡木'},None,report)
        self.assertEqual(mapping,{'橡木':'橡木'})
        self.assertEqual(report['materials']['橡木']['method'],'逐三角面座標核對')
        self.assertTrue(np.allclose(prepared[0][2],uv.reshape(-1,2)))

    def test_coincident_triangles_do_not_get_an_arbitrary_nearby_pair(self):
        from ingetrazo_d5_livesync import recovery_matching as engine
        a=np.tile(np.array([[[0.,0,0],[1,0,0],[0,1,0]]]),(2,1,1))
        self.assertIsNone(engine.pair_nearby_triangles(a,a))


class DuplicateFaceRecoveryTests(TestCase):
    def test_identical_duplicate_with_same_uv_keeps_all_original_model_loops(self):
        from types import SimpleNamespace
        from ingetrazo_d5_livesync import recovery_matching as engine
        faces=np.array([[[.00049,0,0],[1.00049,0,0],[.00049,1,0]],
                        [[1.99999,0,0],[2.99999,0,0],[1.99999,1,0]]])
        uv=np.array([[[0.,0],[1,0],[0,1]],[[.3,.4],[.5,.4],[.3,.6]]])
        duplicate=[1,2,0]
        d5=np.concatenate((faces,faces[[0]][:,duplicate]))
        d5_uv=np.concatenate((uv,uv[[0]][:,duplicate]))
        host=(faces+[.00002,0,0])[:,duplicate]
        host=np.concatenate((host,host[[1]],host[[1]]))
        engine_data=SimpleNamespace(name='原本的模型',as_pointer=lambda:1)
        loops=np.array([[1,2,0],[4,5,3],[7,8,6],[10,11,9]])
        report={}
        with (
            patch.object(engine,'mesh_batches',return_value=[('地板',d5,d5_uv)]),
            patch.object(engine,'mesh_chunks',return_value=[('地板',engine_data,None,host,loops)]),
        ):
            pair,writes=engine.match_surfaces(None,None,None,{'地板'},None,report)
        self.assertEqual(pair,{'地板':'地板'})
        self.assertEqual(report['materials']['地板']['method'],'移除重複面後逐三角面核對')
        self.assertEqual(report['materials']['地板']['distinct_geometry']['地板'],
                         {'d5_distinct_triangles':2,'igz_distinct_triangles':2})
        self.assertTrue(np.allclose(writes[0][2],uv[[0,1,1,1]].reshape(-1,2)))

        d5_uv[-1,:,0]+=.2
        with (
            patch.object(engine,'mesh_batches',return_value=[('地板',d5,d5_uv)]),
            patch.object(engine,'mesh_chunks',return_value=[('地板',engine_data,None,host,loops)]),
        ):
            pair,writes=engine.match_surfaces(None,None,None,{'地板'},None,report,available={'地板'})
        self.assertEqual(pair,{})
        self.assertEqual(writes,[])
        self.assertIn('不同貼圖座標',report['issues']['地板'])

    def test_missing_geometry_cannot_be_resolved_by_duplicate_count(self):
        from ingetrazo_d5_livesync import recovery_matching as engine
        a=np.array([[[0.,0,0],[1,0,0],[0,1,0]]])
        b=a+[3.,0,0]
        proof,counts=engine.pair_distinct_triangles(np.concatenate((a,a)),np.concatenate((a,b)))
        self.assertIsNone(proof)
        self.assertEqual(counts,(1,2))
