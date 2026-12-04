"""The fork must never fetch or offer the upstream update channel."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from core.online import OnlineChannel


class ForkChannelTests(unittest.TestCase):
    def test_bundled_channel_is_disabled(self):
        assets = Path(__file__).resolve().parents[1] / "ui"
        with tempfile.TemporaryDirectory() as folder:
            service = SimpleNamespace(root=Path(folder), assets=assets)
            channel = OnlineChannel(service)
            try:
                with patch.object(channel, "_bytes", side_effect=AssertionError("network not allowed")) as fetch:
                    state = channel.check(startup=True)
                    self.assertFalse(state["configured"])
                    self.assertTrue(state["initial_check_done"])
                    self.assertFalse(state["has_update"])
                    self.assertEqual(channel.status(True)["announcements"], [])
                    fetch.assert_not_called()
            finally:
                channel.close()
