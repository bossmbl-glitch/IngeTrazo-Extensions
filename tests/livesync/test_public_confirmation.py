"""Public recovery confirmation in Qt and across worker restarts."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import test_0911_trial8 as ui
from ingetrazo_d5_livesync.material_recovery import PUBLIC_ARCHIVE_SHA256, PROFILE_MARKER, public_scene_confirmed
from ingetrazo_d5_livesync.transport import read_json, write_json


class PublicConfirmationTests(TestCase):
    setUpClass = ui.UiTests.__dict__['setUpClass']
    setUp = ui.UiTests.setUp
    baseline = ui.UiTests.baseline
    session = ui.UiTests.session
    panel = ui.UiTests.panel
    isolated_panel = ui.UiTests.isolated_panel

    def test_already_confirmed_skips_dialog(self):
        panel = self.isolated_panel()
        config_path = panel.session.directory/'config.json'
        write_json(config_path, {'public_recovery_project': True})
        with patch('ingetrazo_d5_livesync.panel.QMessageBox') as dialog:
            self.assertTrue(panel.confirm_public_recovery({'public_recovery_confirmed': True}))
        dialog.assert_not_called()
        self.assertNotIn('public_recovery_test', read_json(config_path))

    def test_cancel_keeps_confirmation_pending(self):
        panel = self.isolated_panel()
        config_path = panel.session.directory/'config.json'
        write_json(config_path, {'public_recovery_project': True})
        with patch('ingetrazo_d5_livesync.panel.QMessageBox') as dialog:
            dialog.return_value.addButton.side_effect = ['start', 'cancel']
            dialog.return_value.clickedButton.return_value = 'cancel'
            self.assertFalse(panel.confirm_public_recovery({'public_recovery_confirmed': False}))
        self.assertNotIn('public_recovery_test', read_json(config_path))

    def test_pressing_start_only_authorizes_this_session(self):
        panel = self.isolated_panel()
        config_path = panel.session.directory/'config.json'
        write_json(config_path, {'public_recovery_project': True})
        with patch('ingetrazo_d5_livesync.panel.QMessageBox') as dialog:
            dialog.return_value.addButton.side_effect = ['start', 'cancel']
            dialog.return_value.clickedButton.return_value = 'start'
            self.assertTrue(panel.confirm_public_recovery({'public_recovery_confirmed': False}))
        self.assertTrue(read_json(config_path)['public_recovery_test'])
        self.assertFalse((panel.session.directory/'bridge-state.json').exists())

    def test_saved_material_alone_is_not_a_receipt(self):
        base = 'scope-'+'0'*64+'.igz'
        project = 'a'*32
        scene = {'bridge_project_id':project, PROFILE_MARKER:PUBLIC_ARCHIVE_SHA256, 'bridge_scope_baseline':base}
        self.assertFalse(public_scene_confirmed(scene, project))
        scene['bridge_has_receipt'] = True
        self.assertFalse(public_scene_confirmed(scene, 'b'*32))
        self.assertFalse(public_scene_confirmed(scene, project, 'different scope'))
        self.assertTrue(public_scene_confirmed(scene, project, base))
