import tempfile
import unittest
from threading import RLock
from datetime import datetime
from pathlib import Path

from wx4 import WECHAT_TIME_ZONE
from core.demo import DemoArchive
from core.data import Archive
from tests.test_core import fixture, SESSION
from core.service import Service, export_selection_key
from core.summary_export import normalize_blacklists, sessions_in_range, time_range, write_summary


class SummaryExportTests(unittest.TestCase):
    def test_today_exact_cutoff(self):
        now = datetime(2026, 12, 4, 10, 31, 27, tzinfo=WECHAT_TIME_ZONE)
        start, end = time_range(now)
        self.assertEqual(start, int(now.replace(hour=0, minute=0, second=0).timestamp()))
        self.assertEqual(end, int(now.timestamp()))
        self.assertEqual(time_range(now, "yesterday")[1], start - 1)

    def test_blacklist_scope_normalization(self):
        self.assertEqual(normalize_blacklists({"a": ["x", "x", "", 1], "b": ["y"], "c": "bad"}),
                         {"a": ["x"], "b": ["y"]})

    def test_blacklist_is_scoped_and_saved(self):
        service = Service.__new__(Service)
        service.lock = RLock()
        service.config = {"summary_blacklists": {}}
        service.library = {"account_dir": "fictional_account_a"}
        saves = []
        service.save = lambda: saves.append(dict(service.config["summary_blacklists"]))
        first = export_selection_key(service.library)
        self.assertEqual(service.summary_blacklist({"scope": first}), [])
        self.assertEqual(service.summary_blacklist({"scope": first, "session": "fictional_group", "blocked": True}),
                         ["fictional_group"])
        service.library = {"account_dir": "fictional_account_b"}
        second = export_selection_key(service.library)
        self.assertNotEqual(first, second)
        self.assertEqual(service.summary_blacklist({"scope": second}), [])
        with self.assertRaises(ValueError):
            service.summary_blacklist({"scope": first})
        service.library = {"account_dir": "fictional_account_a"}
        self.assertEqual(service.summary_blacklist({"scope": first}), ["fictional_group"])
        self.assertEqual(service.summary_blacklist({"scope": first, "session": "fictional_group", "blocked": False}), [])
        self.assertEqual(len(saves), 2)

    def test_session_filter_reads_message_timestamps_across_shards(self):
        with tempfile.TemporaryDirectory() as temp:
            library = fixture(Path(temp), count=12)
            archive = Archive(library)
            try:
                self.assertTrue(archive.has_messages_in_range(SESSION, 1800000000, 1800000000))
                self.assertTrue(archive.has_messages_in_range(SESSION, 1800000002, 1800000002))
                self.assertFalse(archive.has_messages_in_range(SESSION, 1800000003, 1800000010))
                self.assertEqual([row['username'] for row in sessions_in_range(
                    archive, (1800000002, 1800000002))], [SESSION])
                self.assertEqual(sessions_in_range(archive, (1800000003, 1800000010)), [])
                self.assertEqual(sessions_in_range(archive, (1800000000, 1800000002), requested=set()), [])
            finally:
                archive.close()

    def test_range_filter_does_not_remove_blacklisted_sessions(self):
        archive = DemoArchive()
        now = datetime(2026, 10, 30, 10, 31, tzinfo=WECHAT_TIME_ZONE)
        rows = sessions_in_range(archive, time_range(now))
        self.assertEqual(len(rows), len(archive.sessions()))
        self.assertEqual(sessions_in_range(archive, time_range(now, 'yesterday')), [])
        service = Service.__new__(Service)
        service.lock = RLock()
        service.library = {'demo': True}
        service.config = {'summary_blacklists': {'demo': [rows[0]['username']]}}
        service._closed = False
        service._library_epoch = service._storage_epoch = 0
        from contextlib import nullcontext
        service.read_archive = lambda library: nullcontext(archive)
        found = service.summary_sessions({'scope': 'demo', 'period': 'custom',
                                          'start': '2026-10-30T10:10', 'end': '2026-10-30T10:31'})
        self.assertIn(rows[0]['username'], [row['username'] for row in found])
        self.assertEqual(service.summary_blacklist({'scope': 'demo'}), [rows[0]['username']])

    def test_single_file_and_repeat(self):
        archive = DemoArchive()
        now = datetime(2026, 10, 30, 10, 31, tzinfo=WECHAT_TIME_ZONE)
        sessions = archive.sessions()[:2]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            first = write_summary(archive, sessions, time_range(now), root, root,
                                  lambda: None, lambda *_: None, demo=True, requested_at=now)
            second = write_summary(archive, sessions, time_range(now), root, root,
                                   lambda: None, lambda *_: None, demo=True, requested_at=now)
            self.assertNotEqual(first["path"], second["path"])
            self.assertEqual(len(list(root.iterdir())), 2)
            content = Path(first["path"]).read_text(encoding="utf-8")
            self.assertIn(sessions[0]["display"], content)
            self.assertIn(sessions[1]["display"], content)
            self.assertIn("2026-10-30 10:31:00", content)
            self.assertIn("2026-10-30 10:30:00", content)
            self.assertNotIn("2026-10-30 10:34:00", content)

    def test_cancel_leaves_no_partial_file(self):
        archive = DemoArchive()
        now = datetime(2026, 10, 30, 15, tzinfo=WECHAT_TIME_ZONE)
        def stop(*_):
            raise RuntimeError("cancelled")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with self.assertRaises(RuntimeError):
                write_summary(archive, archive.sessions()[:2], time_range(now), root, root,
                              lambda: None, stop, demo=True, requested_at=now)
            self.assertEqual(list(root.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
