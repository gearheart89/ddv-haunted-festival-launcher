"""Tests for refusal policy, path containment, and launcher lifecycle."""
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from queue import Queue
import tempfile
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import core
from app import Worker, verification_cli


class PolicyTests(unittest.TestCase):
    def setUp(self):
        # Keep compatibility-fixture tests useful after the real patch expires.
        # Expiry tests still pass explicit dates or mock check_date itself.
        date_patch = patch('core.date', wraps=date)
        self.addCleanup(date_patch.stop)
        date_patch.start().today.return_value = date(2026, 12, 2)

    def test_expiry_includes_december_tenth(self):
        core.check_date(date(2026, 12, 10))
        with self.assertRaisesRegex(core.Refused, 'expired'):
            core.check_date(date(2026, 12, 11))

    def test_festival_end_is_exclusive_midnight_after_december_tenth(self):
        end = int(core.festival_end_seconds(timezone.utc))
        self.assertEqual(datetime.fromtimestamp(end, timezone.utc), datetime(2026, 12, 11, tzinfo=timezone.utc))
        self.assertEqual(datetime.fromtimestamp(end - 1, timezone.utc).date(), core.CUTOFF)

    def test_festival_end_matches_local_cutoff_in_central_time(self):
        central_december = timezone(timedelta(hours=-6))
        end = int(core.festival_end_seconds(central_december))
        self.assertEqual(datetime.fromtimestamp(end, timezone.utc), datetime(2026, 12, 11, 6, tzinfo=timezone.utc))
        self.assertEqual(datetime.fromtimestamp(end - 1, central_december), datetime(2026, 12, 10, 23, 59, 59, tzinfo=central_december))

    def test_script_uses_cutoff_date_and_accepts_known_legacy_value_for_upgrade(self):
        with patch('core.festival_end_seconds', return_value='1796968800'):
            source = core.script_source('C:/tested/GameAssembly.dll')
        settings = json.loads(source.split('const SETTINGS = ', 1)[1].split(';', 1)[0])
        self.assertEqual(settings['extendedEnd'], '1796968800')
        self.assertEqual(settings['legacyEnd'], '4070908800')
        self.assertNotEqual(settings['extendedEnd'], settings['legacyEnd'])
        self.assertIn('function createFestivalWellFix(runtime)', source)
        self.assertIn('wellFix.tick(root.readPointer(),Date.now())', source)

    def installation(self, root):
        (root / 'FullVersion.txt').write_text(core.EXPECTED_BUILD)
        (root / 'engine.bin').write_bytes(b'tested engine')
        (root / 'asset.bundle').write_bytes(b'asset')
        return {'hashes': {'engine.bin': sha256(b'tested engine').hexdigest()},
                'assetInventory': {'asset.bundle': 5}}

    def test_matching_installation_passes(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.assertEqual(core.validate_installation(root, self.installation(root)), root.resolve())

    def test_build_rejection_precedes_file_access(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            manifest = self.installation(root)
            (root / 'FullVersion.txt').write_text('new build')
            (root / 'engine.bin').unlink()
            with patch('core.file_digest') as digest:
                with self.assertRaisesRegex(core.Refused, 'different version'):
                    core.validate_installation(root, manifest)
                digest.assert_not_called()

    def test_hash_mismatch_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            manifest = self.installation(root)
            # Same size: refusal must be due to content, not file length.
            (root / 'engine.bin').write_bytes(b'Tested engine')
            with self.assertRaisesRegex(core.Refused, 'differs'):
                core.validate_installation(root, manifest)

    def test_missing_asset_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            manifest = self.installation(root)
            (root / 'asset.bundle').unlink()
            with self.assertRaisesRegex(core.Refused, 'missing or incomplete'):
                core.validate_installation(root, manifest)

    def test_truncated_asset_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            manifest = self.installation(root)
            (root / 'asset.bundle').write_bytes(b'a')
            with self.assertRaisesRegex(core.Refused, 'missing or incomplete'):
                core.validate_installation(root, manifest)

    def test_manifest_cannot_escape_installation(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(core.Refused, 'Invalid'):
                core.contained(Path(d), '../elsewhere')

    def test_multiple_processes_refuse(self):
        class Process:
            name = 'ddv.exe'
        class Device:
            def enumerate_processes(self):
                return [Process(), Process()]
        with self.assertRaisesRegex(core.Refused, 'More than one'):
            core.game_process(Device())

    def test_expired_worker_never_discovers_or_launches_game(self):
        events = Queue()
        with patch('app.check_date', side_effect=core.Refused('expired')), patch('app.steam_executable') as steam:
            Worker(events).run()
            steam.assert_not_called()
        self.assertEqual(events.get()['event'], 'failed')

    def test_process_exit_announces_countdown_state(self):
        events = Queue()
        worker = Worker(events)
        def emit(event, **detail):
            events.put({'event': event, **detail})
            worker.stop.set()
        worker.emit = emit
        with patch.object(worker, 'cycle') as cycle:
            worker.run()
            cycle.assert_called_once()
        self.assertEqual(events.get()['event'], 'closed')

    def test_restart_repeats_entire_cycle(self):
        worker = Worker(Queue())
        calls = []
        def cycle():
            calls.append(True)
            if len(calls) == 2:
                worker.stop.set()
        def emit(event, **_):
            if event == 'closed':
                worker.restart.set()
        worker.emit = emit
        with patch.object(worker, 'cycle', side_effect=cycle):
            worker.run()
        self.assertEqual(len(calls), 2)

    def test_slow_process_enumeration_does_not_repeat_per_asset(self):
        # A snapshot taking longer than the polling interval must still leave
        # a quiet interval afterward, rather than repeating for every file.
        clock = [10.0]
        proc = SimpleNamespace(pid=123, name='ddv.exe')
        root = Path('C:/tested-game').resolve()
        class Gone(Exception):
            pass
        class Device:
            def attach(self, _):
                raise Gone()
        fake_frida = SimpleNamespace(get_local_device=lambda: Device(), ProcessNotFoundError=Gone)
        def snapshot(_):
            clock[0] += 3
            return proc
        def validate(_root, _manifest, _progress, interrupted):
            self.assertFalse(interrupted())
            self.assertFalse(interrupted())
            self.assertFalse(interrupted())
            return root
        with patch.dict('sys.modules', {'frida': fake_frida}), \
             patch('app.game_process', side_effect=snapshot) as snapshots, \
             patch('app.time.monotonic', side_effect=lambda: clock[0]), \
             patch('app.process_path', return_value=root / 'ddv.exe'), \
             patch('app.steam_executable', return_value=None), \
             patch('app.load_manifest', return_value={}), \
             patch('app.validate_installation', side_effect=validate):
            Worker(Queue()).cycle()
        self.assertEqual(snapshots.call_count, 2)

    def test_steam_update_in_same_folder_is_rechecked_before_attach(self):
        root = Path('C:/tested-game').resolve()
        proc = SimpleNamespace(pid=123, name='ddv.exe')
        device = SimpleNamespace(attach=unittest.mock.Mock())
        fake_frida = SimpleNamespace(get_local_device=lambda: device)
        worker = Worker(Queue())
        with patch.dict('sys.modules', {'frida': fake_frida}), \
             patch('app.game_process', side_effect=[None, proc]), \
             patch('app.steam_executable', return_value=Path('C:/Steam/steam.exe')), \
             patch('app.find_installation', return_value=root), \
             patch('app.process_path', return_value=root / 'ddv.exe'), \
             patch('app.load_manifest', return_value={}), \
             patch('app.launch_game') as launch, \
             patch.object(worker.stop, 'wait', return_value=False), \
             patch('app.validate_installation', side_effect=[root, core.Refused('Steam updated the build')]) as validate:
            with self.assertRaisesRegex(core.Refused, 'updated'):
                worker.cycle()
        launch.assert_called_once()
        self.assertEqual(validate.call_count, 2)
        device.attach.assert_not_called()

    def assert_worker_refuses_before_launch_or_attach(self, wrong_version):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            manifest = self.installation(root)
            if wrong_version:
                (root / 'FullVersion.txt').write_text('untested build')
            else:
                (root / 'engine.bin').write_bytes(b'Tested engine')
            device = SimpleNamespace(attach=unittest.mock.Mock())
            fake_frida = SimpleNamespace(get_local_device=lambda: device)
            worker = Worker(Queue())
            with patch.dict('sys.modules', {'frida': fake_frida}), \
                 patch('app.game_process', return_value=None), \
                 patch('app.steam_executable', return_value=Path('C:/Steam/steam.exe')), \
                 patch('app.find_installation', return_value=root), \
                 patch('app.load_manifest', return_value=manifest), \
                 patch('app.launch_game') as launch, \
                 patch('core.file_digest', wraps=core.file_digest) as digest:
                with self.assertRaisesRegex(core.Refused, 'different version' if wrong_version else 'differs'):
                    worker.cycle()
                if wrong_version:
                    digest.assert_not_called()
                else:
                    digest.assert_called_once()
                launch.assert_not_called()
                device.attach.assert_not_called()

    def test_worker_version_mismatch_never_launches_or_attaches(self):
        self.assert_worker_refuses_before_launch_or_attach(True)

    def test_worker_checksum_mismatch_never_launches_or_attaches(self):
        self.assert_worker_refuses_before_launch_or_attach(False)

    def test_readonly_verification_never_constructs_worker(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / 'game'
            root.mkdir()
            manifest = self.installation(root)
            (root / 'FullVersion.txt').write_text('untested build')
            report = Path(d) / 'report.json'
            with patch('core.load_manifest', return_value=manifest), patch('app.Worker') as worker:
                self.assertEqual(verification_cli(['--verify-installation', str(root), '--verification-report', str(report)]), 3)
                worker.assert_not_called()
            import json
            result = json.loads(report.read_text())
            self.assertEqual(result['status'], 'refused')
            self.assertFalse(result['checksumVerificationStarted'])


if __name__ == '__main__':
    unittest.main()
