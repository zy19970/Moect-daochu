"""Portable storage regression tests; all data is synthetic."""
import ctypes
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.portable import canonical_directory, prepare_portable, read_config
from core.service import Service, export_selection_key, summary_scope_key, migrate_summary_scope


class PortableTests(unittest.TestCase):
    def test_fresh_start_and_fixed_locations(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            root = prepare_portable(base/'program'/'Data', base/'unused-legacy')
            config = read_config(root/'config.json')
            self.assertEqual(config['storage_dir'], str(root))
            self.assertEqual(config['export_dir'], str(root/'exports'))
            self.assertTrue((root/'exports').is_dir())
            self.assertFalse((base/'unused-legacy').exists())
            service = Service(Path(__file__).resolve().parents[1]/'ui', root, portable=True)
            try:
                self.assertTrue(service.state()['portable'])
                self.assertEqual(service.storage_root, root)
                with self.assertRaises(ValueError):
                    service.set_export_directory(base/'outside')
                with self.assertRaises(ValueError):
                    service.storage_job('storage_migrate', base/'outside')
            finally:
                service.shutdown()

    def test_legacy_copy_relocation_and_blacklist(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder).resolve()
            legacy = base/'legacy'
            legacy.mkdir()
            snapshot = legacy/'archives'/'test'/'snapshot_123456789abc'
            snapshot.mkdir(parents=True)
            (snapshot/'fixture.txt').write_text('synthetic', encoding='utf-8')
            old_export = base/'Documents'/'Moect'/'exports'
            old_export.mkdir(parents=True)
            record = old_export/'summary.md'
            record.write_text('synthetic export', encoding='utf-8')
            lib = {'root': str(snapshot), 'account_dir': str(base/'external-wechat'),
                   'wxid': 'synthetic_account', 'storage_root': str(legacy)}
            old_scope = export_selection_key(lib)
            original = {'library': lib, 'export_dir': str(old_export),
                        'summary_blacklists': {old_scope: ['fictional_group']},
                        'tasks': [{'id':'a','kind':'export','status':'completed','folder':str(old_export),
                                   'files':[{'path':str(record)}]}]}
            (legacy/'config.json').write_text(json.dumps(original), encoding='utf-8')
            with patch.object(Path, 'home', return_value=base):
                root = prepare_portable(base/'program'/'Data', legacy)
            migrated = read_config(root/'config.json')
            self.assertEqual(migrated['summary_blacklists'], original['summary_blacklists'])
            self.assertEqual(Path(migrated['library']['root']), root/'archives'/'test'/'snapshot_123456789abc')
            self.assertEqual((root/'exports'/'summary.md').read_text(), 'synthetic export')
            self.assertTrue(snapshot.is_dir())
            self.assertTrue(record.is_file())
            self.assertEqual(read_config(legacy/'config.json'), original)

            new_root = base/'moved'/'Data'
            new_root.parent.mkdir()
            root.rename(new_root)
            prepare_portable(new_root, legacy)
            moved = read_config(new_root/'config.json')
            self.assertEqual(moved['storage_dir'], str(new_root))
            self.assertEqual(moved['tasks'][0]['files'][0]['path'], str(new_root/'exports'/'summary.md'))
            self.assertEqual(moved['library']['root'], str(new_root/'archives'/'test'/'snapshot_123456789abc'))
            self.assertEqual(moved['library']['account_dir'], lib['account_dir'])
            migrate_summary_scope(moved, moved['library'])
            other_machine = dict(moved['library'], account_dir=str(base/'other-wechat'))
            self.assertEqual(moved['summary_blacklists'][summary_scope_key(other_machine)], ['fictional_group'])
            self.assertEqual(summary_scope_key(moved['library']), summary_scope_key(other_machine))

    def test_custom_export_not_copied_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            legacy = base/'legacy'
            legacy.mkdir()
            custom = base/'custom'
            custom.mkdir()
            (custom/'unrelated.txt').write_text('synthetic', encoding='utf-8')
            (legacy/'config.json').write_text(json.dumps({'export_dir':str(custom), 'theme':'dark'}), encoding='utf-8')
            root = prepare_portable(base/'program'/'Data', legacy)
            self.assertFalse((root/'exports'/'unrelated.txt').exists())
            self.assertTrue((custom/'unrelated.txt').exists())
            config = read_config(root/'config.json')
            config['theme'] = 'light'
            (root/'config.json').write_text(json.dumps(config), encoding='utf-8')
            prepare_portable(root, legacy)
            self.assertEqual(read_config(root/'config.json')['theme'], 'light')

    @unittest.skipUnless(os.name == 'nt', 'Windows 8.3 aliases')
    def test_short_path_alias_is_not_a_link(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder).resolve()
            legacy = base/'Legacy Long Name'
            legacy.mkdir()
            snapshot = legacy/'archives'/'test'/'snapshot_123456789abc'
            snapshot.mkdir(parents=True)
            (snapshot/'fixture.txt').write_text('synthetic', encoding='utf-8')
            get_short = ctypes.windll.kernel32.GetShortPathNameW
            get_short.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32]
            get_short.restype = ctypes.c_uint32
            buffer = ctypes.create_unicode_buffer(32768)
            size = get_short(str(legacy), buffer, len(buffer))
            if not size or size >= len(buffer) or Path(buffer.value) == legacy:
                # The runner may disable new 8.3 names. Its TEMP path can
                # still have an existing short-name component.
                alias = Path(folder)/legacy.name
                if alias == legacy:
                    self.skipTest('Volume does not expose a distinct short alias')
            else:
                alias = Path(buffer.value)
            self.assertEqual(canonical_directory(alias), legacy)
            old_snapshot = alias/'archives'/'test'/'snapshot_123456789abc'
            (legacy/'config.json').write_text(json.dumps({
                'storage_dir': str(alias), 'library': {'root': str(old_snapshot), 'storage_root': str(alias)}
            }), encoding='utf-8')
            root = prepare_portable(Path(folder)/'program'/'Data', alias)
            self.assertEqual(root, base/'program'/'Data')
            config = read_config(root/'config.json')
            self.assertEqual(config['library']['root'], str(root/'archives'/'test'/'snapshot_123456789abc'))
            self.assertTrue((root/'archives'/'test'/'snapshot_123456789abc'/'fixture.txt').is_file())
            self.assertTrue((snapshot/'fixture.txt').is_file())

    def test_real_directory_link_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder).resolve()
            target = base/'target'
            target.mkdir()
            link = base/'linked'
            if os.name == 'nt':
                result = subprocess.run(['cmd.exe', '/d', '/c', 'mklink', '/J', str(link), str(target)],
                                        capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
            else:
                link.symlink_to(target, target_is_directory=True)
            try:
                with self.assertRaises(ValueError):
                    prepare_portable(link/'Data', base/'unused-legacy')
                with self.assertRaises(ValueError):
                    prepare_portable(base/'program'/'Data', link)
                self.assertFalse((target/'Data').exists())
            finally:
                if os.name == 'nt':
                    link.rmdir()
                else:
                    link.unlink()

    def test_unknown_existing_data_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)/'Data'
            root.mkdir()
            (root/'existing.txt').write_text('keep', encoding='utf-8')
            with self.assertRaises(ValueError):
                prepare_portable(root, Path(folder)/'legacy')
            self.assertEqual((root/'existing.txt').read_text(), 'keep')
            self.assertFalse((root/'config.json').exists())
