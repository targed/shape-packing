import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from src.shape_packing.client.autostart import AutostartManager


class TestAutostartManager(unittest.TestCase):
    def test_autostart_supported(self):
        mgr = AutostartManager()
        self.assertIn(mgr.platform, ["windows", "darwin", "linux"])

    @patch("src.shape_packing.client.autostart.winreg", create=True)
    def test_windows_registry_enable_and_disable(self, mock_winreg):
        mgr = AutostartManager()
        mgr.platform = "windows"
        mock_key = MagicMock()
        mock_winreg.OpenKey.return_value.__enter__.return_value = mock_key
        mock_winreg.HKEY_CURRENT_USER = 1
        mock_winreg.KEY_SET_VALUE = 2
        mock_winreg.REG_SZ = 3

        self.assertTrue(mgr.enable(minimized=True))
        mock_winreg.SetValueEx.assert_called_once()

        self.assertTrue(mgr.disable())
        mock_winreg.DeleteValue.assert_called_once()

        mock_winreg.DeleteValue.side_effect = FileNotFoundError("missing")
        self.assertTrue(mgr.disable())

    def test_macos_enable_minimized_and_disable(self):
        with tempfile.TemporaryDirectory() as tmp:
            plist_path = os.path.join(tmp, "LaunchAgents", "worker.plist")
            mgr = AutostartManager()
            mgr.platform = "darwin"
            with patch.object(mgr, "_get_macos_plist_path", return_value=plist_path):
                self.assertTrue(mgr.enable(minimized=False))
                with open(plist_path, encoding="utf-8") as f:
                    self.assertNotIn("--minimized", f.read())

                self.assertTrue(mgr.enable(minimized=True))
                with open(plist_path, encoding="utf-8") as f:
                    self.assertIn("--minimized", f.read())

                self.assertTrue(mgr.disable())
                self.assertFalse(os.path.exists(plist_path))

    def test_linux_enable_and_disable(self):
        with tempfile.TemporaryDirectory() as tmp:
            desktop_path = os.path.join(tmp, "autostart", "worker.desktop")
            mgr = AutostartManager()
            mgr.platform = "linux"
            with patch.object(mgr, "_get_linux_desktop_path", return_value=desktop_path):
                self.assertTrue(mgr.enable(minimized=False))
                with open(desktop_path, encoding="utf-8") as f:
                    content = f.read()
                self.assertIn("shape_packing.client.gui", content)
                self.assertNotIn("--minimized", content)

                self.assertTrue(mgr.disable())
                self.assertFalse(os.path.exists(desktop_path))

    def test_makedirs_error_returns_false(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocker = os.path.join(tmp, "not_a_dir")
            with open(blocker, "w", encoding="utf-8") as f:
                f.write("x")
            mgr = AutostartManager()

            mgr.platform = "darwin"
            with patch.object(mgr, "_get_macos_plist_path", return_value=os.path.join(blocker, "a.plist")):
                self.assertFalse(mgr.enable())

            mgr.platform = "linux"
            with patch.object(mgr, "_get_linux_desktop_path", return_value=os.path.join(blocker, "a.desktop")):
                self.assertFalse(mgr.enable())

    def test_status_dict(self):
        mgr = AutostartManager()
        status = mgr.status()
        self.assertIn("platform", status)
        self.assertIn("enabled", status)
        self.assertIn("command", status)


if __name__ == "__main__":
    unittest.main()
