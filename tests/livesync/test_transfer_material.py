from hashlib import sha256
from pathlib import Path
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import test_project_transfer as fixtures
from ingetrazo_d5_livesync import backup_replica, material_recovery as recovery
from ingetrazo_d5_livesync import project_transfer as transfer, bridge_backups as backups
from ingetrazo_d5_livesync.shared_storage import publish


class MaterialTransferTests(unittest.TestCase):
    setUp = fixtures.TransferTests.setUp
    save = fixtures.TransferTests.save
    rewrite = fixtures.TransferTests.rewrite
    export = fixtures.TransferTests.export

    def material(self, project, data=b'd5 export'):
        directory = project / recovery.PROFILE_NAME
        directory.mkdir(parents=True, exist_ok=True)
        digest = sha256(data).hexdigest()
        path = directory / f'appearance-{digest}.d5a'
        path.write_bytes(data)
        backups.atomic_json(directory / 'profile.json', {
            'source': r'X:\模型\原始模型.skp',
            'archive_sha256': digest,
        })
        return path

    def test_package_roundtrip_and_local_source_rebind(self):
        material = self.material(self.source)
        cache = material.parent / 'textures'
        cache.mkdir()
        (cache / 'temporary.bin').write_bytes(b'must not be exported')
        manifest = self.export()
        self.assertEqual(manifest['format'], 2)
        self.assertFalse(any('textures/' in n or n.lower().endswith('.skp') for n in manifest['files']))
        result = transfer.import_project(self.target, self.archive)
        self.assertTrue(result['material_recovery_included'])
        new_source = self.base / '模型.skp'
        new_source.write_bytes(recovery.SKP_HEADER)
        recovery.rebind_source(self.target, new_source)
        source, digest, name = recovery.read_profile(self.target / recovery.PROFILE_NAME)
        self.assertEqual(source, str(new_source))
        self.assertEqual(digest, sha256(material.read_bytes()).hexdigest())
        self.assertEqual((self.target / recovery.PROFILE_NAME / name).read_bytes(), material.read_bytes())
        transfer.import_project(self.target, self.archive)
        self.assertEqual(recovery.read_profile(self.target / recovery.PROFILE_NAME)[0], str(new_source))

    def test_broken_material_digest_rejected_before_restore(self):
        material = self.material(self.source)
        self.export()
        relative = material.relative_to(self.source).as_posix()
        self.rewrite(lambda files: files.update({relative: b'XX export'}))
        self.save(self.target, 99)
        with self.assertRaisesRegex(ValueError, '雜湊'):
            transfer.import_project(self.target, self.archive)
        self.assertEqual(backups.current_state(self.target)['revision'], 99)
        self.assertFalse(recovery.recovery_configured(self.target))

    def test_existing_different_profile_stops_before_restore(self):
        self.material(self.source)
        self.export()
        self.save(self.target, 99)
        old = self.material(self.target, b'different')
        with self.assertRaisesRegex(ValueError, '不同'):
            transfer.import_project(self.target, self.archive)
        self.assertEqual(backups.current_state(self.target)['revision'], 99)
        self.assertEqual(recovery.read_profile(old.parent)[2], old.name)

    def test_failure_after_profile_write_rolls_back_pair_and_profile(self):
        self.material(self.source)
        self.export()
        self.save(self.target, 99)
        atomic = backups.atomic_json
        def fail(path, value):
            atomic(path, value)
            if path == self.target / recovery.PROFILE_NAME / 'profile.json':
                raise OSError('injected failure after publication')
        with patch.object(backups, 'atomic_json', side_effect=fail):
            with self.assertRaises(OSError):
                transfer.import_project(self.target, self.archive)
        self.assertEqual(backups.current_state(self.target)['revision'], 99)
        self.assertFalse(recovery.recovery_configured(self.target))

    def test_shared_publication_and_cloud_zip_keep_material_data(self):
        material = self.material(self.source)
        share = self.base / '共用工作位置'
        share.mkdir()
        publish(self.source, share)
        shared_project = share / self.source.name
        self.assertEqual((shared_project / recovery.PROFILE_NAME / material.name).read_bytes(), material.read_bytes())
        cloud = self.base / '另一處備份'
        cloud.mkdir()
        backup_replica.save_settings(shared_project, cloud)
        self.assertGreater(backup_replica.copy_pending(shared_project)['copied'], 0)
        for archive in (cloud / 'D5BridgeBackups' / self.source.name).glob('point-*.zip'):
            with ZipFile(archive) as package:
                self.assertIn(transfer.PROFILE_JSON, package.namelist())
            self.assertTrue(transfer.import_project(self.target, archive)['material_recovery_included'])
        self.assertEqual(backup_replica.copy_pending(shared_project)['copied'], 0)
