import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from wx4 import WECHAT_TIME_ZONE
from core.demo import DemoArchive
from core.summary_export import normalize_blacklists, time_range, write_summary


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
