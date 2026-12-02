import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

import test_0911_trial8 as ui
from ingetrazo_d5_livesync.material_recovery import (
    CASE_PROJECT_ID, PUBLIC_PROJECT_ID, MaterialRecovery, PROFILE_NAME,
    SKP_HEADER, SOURCE_IDS, archive_member, check_source_path, install_recovery, parse_public_appearance,
    read_appearance, read_material_catalog, recovery_required,
)
from ingetrazo_d5_livesync.transport import read_json


class RecoveryProfileTests(unittest.TestCase):
    def test_public_glass_and_metal_win_after_official_registration(self):
        recovery = MaterialRecovery.__new__(MaterialRecovery)
        recovery.public = recovery.allow_public_test = True
        recovery.public_material_exports = {
            "pane": {"Refraction": "X=1.01 Y=1 Z=3", "Opacity ": "X=0.9"},
            "frame": {"Metallic": "X=0.99", "Specular": "X=1", "Roughness Map (opacity)": "X=0.29"},
        }
        calls = Mock()
        converter = SimpleNamespace(material=calls.register, active_session="session")
        sdk = SimpleNamespace(D5SetMaterialType=calls.template, D5SetMaterialFloatProperty=calls.value,
                              D5MaterialType=SimpleNamespace(MT_OPACITY="glass"))
        with recovery.d5_send(SimpleNamespace(sdk=sdk, converter=converter), initial=False):
            converter.material("pane-id", "pane", {})
            converter.material("frame-id", "frame", {})
        self.assertEqual(calls.mock_calls[0].args, ("pane-id", "pane", {}))
        calls.template.assert_called_once_with("session", "pane-id", "glass")
        calls.value.assert_any_call("session", "pane-id", "Refraction", 1.01)
        calls.value.assert_any_call("session", "pane-id", "Opacity ", 0.9)
        calls.value.assert_any_call("session", "frame-id", "Metallic", 0.99)
        calls.value.assert_any_call("session", "frame-id", "Roughness Map (opacity)", 0.29)

    def test_public_archive_uses_numbered_materials_without_mesh_and_blocks_sending(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            export = folder / "public.d5a"
            params = [
                {"name": "Diffuse (Color)", "value": "(R=1,G=1,B=1,A=1)"},
                {"name": "Diffuse Map", "value": "m2/white_texture.jpg"},
            ]
            material = {"id": "shared", "keyForFurniture": "材料37", "matInfo": json.dumps(params)}
            detail = {"styleDatas": [{"bActive": True, "elements": [{"materialData": material}]}]}
            with ZipFile(export, "w") as archive:
                archive.writestr("info.json", json.dumps({"detailInfo": json.dumps(detail)}))
            with ZipFile(export) as archive:
                materials, uv = parse_public_appearance(archive, folder)
            self.assertEqual(set(materials), {"*37"})
            self.assertEqual(materials["*37"][1], {})
            self.assertEqual(uv, {})
            recovery = MaterialRecovery.__new__(MaterialRecovery)
            recovery.public = True
            with self.assertRaisesRegex(RuntimeError, "已停止向 D5 傳送"), recovery.d5_send(None, initial=True):
                self.fail("Public preview must never reach SDK transmission")
            recovery.allow_public_test = True
            converter = SimpleNamespace(material=lambda mat_id, name, props: mat_id)
            with recovery.d5_send(SimpleNamespace(sdk=None, converter=converter), initial=False):
                self.assertEqual(converter.material("id", "*37", {}), "id")

    def test_info_over_one_mib_reaches_model_validation(self):
        with TemporaryDirectory() as temp:
            project = Path(temp)
            export = project / "model.d5a"
            elements = [
                {"materialData": {"id": name, "keyForFurniture": name, "matInfo": "[]"}}
                for name in SOURCE_IDS
            ]
            detail = {"styleDatas": [{"bActive": True, "elements": elements}]}
            info = {"detailInfo": json.dumps(detail), "padding": "x" * (1024 * 1024)}
            with ZipFile(export, "w") as archive:
                archive.writestr("info.json", json.dumps(info))
            with self.assertRaisesRegex(ValueError, "缺少必要資料.*1.d5mesh"):
                read_appearance(export, project)

    def test_shared_materials_can_be_read_without_loading_meshes(self):
        with TemporaryDirectory() as temp:
            project = Path(temp)
            export = project / "model.d5a"
            definition = {"id": "shared", "keyForFurniture": "材料13", "matInfo": "[]"}
            elements = [{"materialData": {"id": "shared"}}, {"materialData": definition}]
            detail = {"styleDatas": [{"bActive": True, "elements": elements}]}
            with ZipFile(export, "w") as archive:
                archive.writestr("info.json", json.dumps({"detailInfo": json.dumps(detail)}))
            with ZipFile(export) as archive:
                self.assertEqual(read_material_catalog(archive), {"材料13": {}})
            with self.assertRaisesRegex(ValueError, "1 款材質.*材質對應不符"):
                read_appearance(export, project)

    def test_empty_and_oversized_archive_members_have_distinct_errors(self):
        with TemporaryDirectory() as temp:
            with ZipFile(Path(temp) / "model.d5a", "w") as archive:
                archive.writestr("empty", "")
                archive.writestr("large", "12345")
                with self.assertRaisesRegex(ValueError, "empty 是空的"):
                    archive_member(archive, "empty", 4)
                with self.assertRaisesRegex(ValueError, "large 解壓後為 5 位元組，上限為 4 位元組"):
                    archive_member(archive, "large", 4)

    def test_source_path_accepts_resaved_skp_and_reports_unreadable_files(self):
        with TemporaryDirectory() as temp:
            skp = Path(temp) / "當初匯入.SKP"
            with self.assertRaisesRegex(ValueError, "找不到 SketchUp 檔"):
                check_source_path(skp)
            skp.write_bytes(b"renamed text file")
            with self.assertRaisesRegex(ValueError, "SketchUp 檔頭"):
                check_source_path(skp)
            skp.write_bytes(SKP_HEADER + b"resaved SketchUp model")
            check_source_path(skp)

    def test_invalid_export_leaves_previous_profile_in_place(self):
        with TemporaryDirectory() as temp:
            project = Path(temp)
            profile_dir = project / PROFILE_NAME
            profile_dir.mkdir()
            profile = profile_dir / "profile.json"
            profile.write_text('{"source": "previous.skp"}', encoding="utf-8")
            skp = project / "model.skp"
            skp.write_bytes(SKP_HEADER + b"sample source")
            export = project / "model.d5a"
            export.write_bytes(b"invalid archive")
            with self.assertRaisesRegex(ValueError, "無法解開"):
                install_recovery(project, export, skp)
            with ZipFile(export, "w") as incomplete:
                incomplete.writestr("summary.txt", "model.skp")
            with self.assertRaisesRegex(ValueError, "缺少必要資料.*info.json"):
                install_recovery(project, export, skp)
            self.assertEqual(read_json(profile), {"source": "previous.skp"})
            self.assertEqual(list(profile_dir.iterdir()), [profile])

    def test_recovery_imports_without_unittest_mock(self):
        plugins = Path(__file__).resolve().parents[2] / "plugins"
        subprocess.run(
            [sys.executable, "-c", """
import sys
sys.modules["unittest.mock"] = None
sys.path[:0] = [sys.argv[1], sys.argv[1] + "/ingetrazo_d5_livesync"]
from ingetrazo_d5_livesync import material_recovery
import material_recovery as worker_recovery
""", str(plugins)],
            check=True, capture_output=True, text=True,
        )

    def test_initial_send_restores_module_functions_and_inherited_method(self):
        class Converter:
            def material(self, mat_id, mat_name, props):
                return mat_id

        recovery = MaterialRecovery.__new__(MaterialRecovery)
        recovery.public = False
        recovery.source = Path("original/A.skp")
        sdk = ModuleType("test_d5_sdk")
        sdk.D5RenderInProject = 1
        sdk.GetD5RenderStatus = lambda _: 1
        sdk.StartLinkD5Render = start = lambda path: path
        sdk.D5ProcessedSyncConnect = connect = lambda session: session
        paths = []
        sdk.SetRelevantModelFilePath = lambda session, path: paths.append((session, path))
        converter = Converter()
        adapter = SimpleNamespace(sdk=sdk, converter=converter)
        from enum import Enum
        keys = Enum("D5MatKey", {"DIFFUSE": "Diffuse Map"})
        name = "Heather_PantShadow"
        with self.assertRaisesRegex(RuntimeError, "未識別"):
            with recovery.d5_send(adapter, initial=True):
                self.assertEqual(sdk.StartLinkD5Render("bridge.blend"), str(recovery.source))
                self.assertEqual(sdk.D5ProcessedSyncConnect("session"), "session")
                self.assertEqual(converter.material("id", name, {keys.DIFFUSE: "base.jpg"}), "id")
                converter.material("id", name, {})
        self.assertEqual(paths, [("session", str(recovery.source))])
        self.assertIs(sdk.StartLinkD5Render, start)
        self.assertIs(sdk.D5ProcessedSyncConnect, connect)
        self.assertNotIn("material", vars(converter))
        self.assertEqual(converter.material("id", name, {}), "id")

    def test_required_profile_never_falls_back_to_source_materials(self):
        with TemporaryDirectory() as temp:
            project = Path(temp)
            self.assertTrue(recovery_required(CASE_PROJECT_ID))
            self.assertFalse(recovery_required("different"))
            self.assertIsNone(MaterialRecovery.load(project, {}))
            with self.assertRaisesRegex(RuntimeError, "尚未載入"):
                MaterialRecovery.load(project, {}, required=True)


class RecoveryStartTests(unittest.TestCase):
    setUpClass = classmethod(ui.UiTests.setUpClass.__func__)
    setUp = ui.UiTests.setUp
    baseline = ui.UiTests.baseline
    session = ui.UiTests.session
    panel = ui.UiTests.panel
    isolated_panel = ui.UiTests.isolated_panel

    def test_saved_recovery_and_path_settings_use_separate_actions(self):
        from PySide6.QtWidgets import QDialog, QFileDialog, QPushButton

        panel = self.isolated_panel()
        panel.process = None

        def click_saved(dialog):
            buttons = {button.text(): button for button in dialog.findChildren(QPushButton)}
            self.assertTrue(buttons['只更新原 SKP 路徑…'].isHidden())
            buttons['套用已保存的 D5A'].click()

        def click_rebind(dialog):
            buttons = {button.text(): button for button in dialog.findChildren(QPushButton)}
            buttons['▶ 路徑設定'].click()
            self.assertFalse(buttons['只更新原 SKP 路徑…'].isHidden())
            buttons['只更新原 SKP 路徑…'].click()

        with patch.object(panel, 'saved_recovery_configured', return_value=True):
            panel.refresh_material_recovery_status()
            self.assertEqual(panel.material_recovery_button.text(), '重新套用 D5A 材質…')
            with (patch.object(QDialog, 'exec', click_saved),
                  patch.object(panel, 'start') as start,
                  patch.object(QFileDialog, 'getOpenFileName') as picker):
                panel.choose_material_recovery(start_after=True)
                start.assert_called_once_with(reapply_materials=True)
                picker.assert_not_called()
            with (patch.object(QDialog, 'exec', click_rebind),
                  patch.object(panel, 'start') as start,
                  patch.object(QFileDialog, 'getOpenFileName', return_value=('', '')) as picker):
                self.assertFalse(panel.choose_material_recovery(start_after=True))
                self.assertIn('SketchUp', picker.call_args.args[1])
                self.assertEqual(picker.call_count, 1)
                start.assert_not_called()

    def test_replacement_file_guide_can_return_to_saved_recovery(self):
        from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox, QPushButton

        panel = self.isolated_panel()
        panel.process = None
        choices = iter(('更換來源檔…', '取消'))

        def click_choice(dialog):
            choice = next(choices)
            next(button for button in dialog.findChildren(QPushButton) if button.text() == choice).click()

        def go_back(guide):
            self.assertEqual(guide.escapeButton().text(), '返回')
            guide.escapeButton().click()

        with (patch.object(panel, 'saved_recovery_configured', return_value=True),
              patch.object(QDialog, 'exec', click_choice),
              patch.object(QMessageBox, 'exec', go_back),
              patch.object(QFileDialog, 'getOpenFileName') as picker):
            self.assertFalse(panel.choose_material_recovery(start_after=True))
            self.assertIsNone(next(choices, None))
            picker.assert_not_called()

    def test_recovery_guide_precedes_numbered_file_pickers(self):
        from PySide6.QtWidgets import QFileDialog, QMessageBox

        panel = self.isolated_panel()
        panel.process = None
        from ingetrazo_d5_livesync.light_data import KEY
        panel.app.scene.plugin_data[KEY] = {'bridge_project_id': CASE_PROJECT_ID}
        events = []

        def confirm(guide):
            self.assertIn("先在 D5 開啟替換前的專案副本", guide.text())
            events.append(guide.windowTitle())
            guide.defaultButton().click()

        def pick(parent, title, directory, file_filter):
            events.append(title)
            return (str(self.directory / "已調材質.d5a"), "") if len(events) == 2 else ("", "")

        with (
            patch.object(QMessageBox, "exec", confirm),
            patch.object(QFileDialog, "getOpenFileName", side_effect=pick),
        ):
            self.assertFalse(panel.choose_material_recovery())
        self.assertEqual(events, [
            "首次設定 D5 舊材質",
            "1/2 選擇 D5 模型匯出檔（.d5a）",
            "2/2 選擇 D5 原始匯入的 SketchUp 檔（.skp）",
        ])

        with (
            patch.object(QMessageBox, "exec", lambda guide: guide.escapeButton().click()),
            patch.object(QFileDialog, "getOpenFileName") as pick_file,
        ):
            self.assertFalse(panel.choose_material_recovery())
        pick_file.assert_not_called()

    def test_new_project_does_not_open_recovery_even_with_old_group_ids(self):
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        from ingetrazo_d5_livesync.light_data import KEY

        panel = self.isolated_panel()
        panel.process = None
        project = self.directory / ('e' * 32)
        project.mkdir()
        panel.app.scene.plugin_data[KEY] = {'bridge_project_id': project.name}
        panel.app.scene.groups = [SimpleNamespace(uid='117175312c5e4796'),
                                  SimpleNamespace(uid='dadf776d0bb64f06')]
        def cancel(dialog):
            self.assertIn('啟動連線', dialog.informativeText())
            dialog.escapeButton().click()
        with patch.object(QMessageBox, 'exec', cancel), patch.object(QFileDialog, 'getOpenFileName') as choose:
            self.assertFalse(panel.choose_material_recovery())
        choose.assert_not_called()
        blender = self.directory / 'blender.exe'
        d5 = self.directory / 'd5'
        blender.touch()
        d5.mkdir()
        (d5 / 'd5_launcher.exe').touch()
        panel.blender.setText(str(blender))
        panel.d5.setText(str(d5))
        with (
            patch.dict("os.environ", {"LOCALAPPDATA": str(self.directory)}),
            patch.object(panel, 'ensure_project', return_value=project),
            patch.object(panel, 'detect'),
            patch.object(panel, 'choose_material_recovery') as setup,
            patch('ingetrazo_d5_livesync.panel.launch') as launch,
        ):
            panel.start()
        setup.assert_not_called()
        launch.assert_called_once()
        config = read_json(panel.session.directory/'config.json')
        self.assertFalse(config['explicit_material_reapply'])
        self.assertFalse(config['public_recovery_project'])
        panel.timer.stop()
        panel.log_file.close()
        panel.process = None

    def test_daily_start_never_prompts_on_known_old_project(self):
        self.check_start(configure=False)

    def test_reapply_starts_explicit_worker_with_saved_profile(self):
        self.check_start(configure=True)

    def test_public_trial_cancel_never_launches_sync_worker(self):
        self.check_start(configure=True, public_confirm=False)

    def test_public_trial_confirmation_reaches_worker_configuration(self):
        self.check_start(configure=True, public_confirm=True)

    def check_start(self, configure, public_confirm=None):
        from PySide6.QtWidgets import QMessageBox

        panel = self.isolated_panel()
        panel.process = None
        blender = self.directory / "blender.exe"
        d5 = self.directory / "d5"
        project = self.directory / (CASE_PROJECT_ID if public_confirm is None else PUBLIC_PROJECT_ID)
        blender.touch()
        d5.mkdir()
        (d5 / "d5_launcher.exe").touch()
        project.mkdir()
        panel.blender.setText(str(blender))
        panel.d5.setText(str(d5))

        if configure:
            profile = project / PROFILE_NAME
            profile.mkdir()
            (profile / "profile.json").write_text("{}", encoding="utf-8")

        def confirm(dialog):
            self.assertEqual(dialog.windowTitle(), "公區材質試送")
            self.assertEqual(dialog.defaultButton().text(), "取消")
            if public_confirm:
                next(button for button in dialog.buttons() if dialog.buttonRole(button) == QMessageBox.ButtonRole.AcceptRole).click()
            else:
                dialog.defaultButton().click()

        with (
            patch.dict("os.environ", {"LOCALAPPDATA": str(self.directory)}),
            patch.object(panel, "ensure_project", return_value=project),
            patch.object(panel, "detect"),
            patch.object(panel, "choose_material_recovery") as setup,
            patch.object(QMessageBox, "exec", confirm),
            patch("ingetrazo_d5_livesync.panel.launch") as launch,
        ):
            panel.start(reapply_materials=configure)
            if configure and public_confirm is not None:
                from ingetrazo_d5_livesync.transport import write_json
                write_json(panel.session.directory/'preflight.json', {'ok':True,'public_recovery_confirmed':False})
                launch.return_value.poll.return_value = 0
                with patch.object(panel,'start_worker') as worker:
                    panel.tick()
                self.assertEqual(worker.call_count, int(public_confirm))
        setup.assert_not_called()
        launch.assert_called_once()
        config = read_json(panel.session.directory / "config.json")
        self.assertEqual(config["explicit_material_reapply"], configure)
        self.assertEqual(config.get("public_recovery_test", False), public_confirm is True)
        panel.timer.stop()
        panel.process = None
        if panel.log_file:panel.log_file.close()
