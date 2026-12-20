import json
import os
import stat
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from src.shape_packing.client.controller import WorkerController, WorkerState
from src.shape_packing.client.gui import (
    DesktopConfig,
    WorkerApp,
    load_desktop_config,
    save_desktop_config,
)
from src.shape_packing.client.native_worker import WorkerConfig


def _make_tk_root(test_case: unittest.TestCase):
    import tkinter as tk

    try:
        root = tk.Tk()
    except tk.TclError as exc:
        test_case.skipTest(f"Tk display unavailable: {exc}")
    root.withdraw()
    return root


class TestGUIConfig(unittest.TestCase):
    def test_save_and_load_desktop_config(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_path = os.path.join(tmpdir, "worker.json")
            cfg = DesktopConfig(
                server_url="http://example.com:8000",
                username="alice",
                worker_id="w-1234",
                cores=6,
                autostart=True,
                schedule_enabled=True,
                schedule_start="23:00",
                schedule_end="06:30",
            )
            save_desktop_config(cfg, path=temp_path)

            loaded = load_desktop_config(path=temp_path)
            self.assertEqual(loaded.server_url, "http://example.com:8000")
            self.assertEqual(loaded.username, "alice")
            self.assertEqual(loaded.worker_id, "w-1234")
            self.assertEqual(loaded.cores, 6)
            self.assertTrue(loaded.autostart)
            self.assertTrue(loaded.schedule_enabled)
            self.assertEqual(loaded.schedule_start, "23:00")
            self.assertEqual(loaded.schedule_end, "06:30")

    def test_save_desktop_config_preserves_worker_secret_and_mode(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_path = os.path.join(tmpdir, "worker.json")
            with open(temp_path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "username": "alice",
                        "worker_id": "w-orig",
                        "worker_secret": "s3cr3t-token",
                    },
                    f,
                )

            cfg = DesktopConfig(username="alice", worker_id="w-orig", cores=2)
            save_desktop_config(cfg, path=temp_path)

            with open(temp_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            self.assertEqual(raw["worker_secret"], "s3cr3t-token")
            self.assertEqual(raw["worker_id"], "w-orig")
            self.assertEqual(raw["cores"], 2)
            if os.name == "posix":
                mode = stat.S_IMODE(os.stat(temp_path).st_mode)
                self.assertEqual(mode, 0o600)

    def test_controller_ignores_pause_resume_snooze_when_stopped(self):
        ctrl = WorkerController(cycle_fn=lambda *a, **kw: {})
        ctrl.snooze(minutes=30)
        self.assertEqual(ctrl.get_state(), WorkerState.STOPPED)
        ctrl.pause()
        self.assertEqual(ctrl.get_state(), WorkerState.STOPPED)
        ctrl.resume()
        self.assertEqual(ctrl.get_state(), WorkerState.STOPPED)

    @patch("src.shape_packing.client.controller.deregister_with_server")
    @patch("src.shape_packing.client.controller.flush_in_flight_heartbeat")
    @patch("src.shape_packing.client.controller.run_worker_cycle", return_value={})
    @patch("src.shape_packing.client.gui.TrayManager")
    def test_worker_app_initialization(
        self, mock_tray_cls, _mock_cycle, _mock_flush, _mock_deregister
    ):
        mock_tray_cls.return_value = MagicMock()
        root = _make_tk_root(self)
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_cfg = os.path.join(tmpdir, "worker.json")
            with patch("src.shape_packing.client.gui.CONFIG_PATH", temp_cfg):
                try:
                    app = WorkerApp(root, start_minimized=False)
                    self.assertIsNotNone(app)
                    self.assertIsNotNone(app.controller)
                    self.assertIsNotNone(app.status_label)
                    self.assertEqual(str(app.snooze_btn["state"]), "disabled")
                    # Test UI slider interaction writes to temp config only
                    app._on_cores_slider("2")
                    self.assertEqual(app.controller.config.cores, 2)
                    self.assertTrue(os.path.exists(temp_cfg))
                    app.tray.stop()
                    app.controller.stop()
                finally:
                    root.destroy()

    @patch("src.shape_packing.client.controller.deregister_with_server")
    @patch("src.shape_packing.client.controller.flush_in_flight_heartbeat")
    @patch("src.shape_packing.client.gui.TrayManager")
    def test_window_close_minimize_to_tray(
        self, mock_tray_cls, _mock_flush, _mock_deregister
    ):
        mock_tray = MagicMock()
        mock_tray.is_active.return_value = True
        mock_tray_cls.return_value = mock_tray

        root = _make_tk_root(self)
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_cfg = os.path.join(tmpdir, "worker.json")
            with patch("src.shape_packing.client.gui.CONFIG_PATH", temp_cfg):
                try:
                    app = WorkerApp(root, start_minimized=False)
                    app.min_close_var.set(True)

                    app._on_close_window()
                    self.assertEqual(root.state(), "withdrawn")

                    app.min_close_var.set(False)
                    with patch.object(app, "_on_quit") as mock_quit:
                        app._on_close_window()
                        mock_quit.assert_called_once()

                    app.tray.stop()
                    app.controller.stop()
                finally:
                    root.destroy()

    @patch("src.shape_packing.client.controller.deregister_with_server")
    @patch("src.shape_packing.client.controller.flush_in_flight_heartbeat")
    @patch("src.shape_packing.client.controller.run_worker_cycle", return_value={})
    @patch("src.shape_packing.client.gui.TrayManager")
    def test_worker_app_registration_callbacks_and_secret_preservation(
        self, mock_tray_cls, _mock_cycle, _mock_flush, _mock_deregister
    ):
        mock_tray_cls.return_value = MagicMock()
        root = _make_tk_root(self)
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_cfg = os.path.join(tmpdir, "worker.json")
            with open(temp_cfg, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "username": "tester",
                        "worker_id": "w-abc",
                        "worker_secret": "keep-me",
                    },
                    f,
                )
            with patch("src.shape_packing.client.gui.CONFIG_PATH", temp_cfg):
                try:
                    app = WorkerApp(root, start_minimized=False)
                    cfg = WorkerConfig(
                        server_url="http://localhost:8000",
                        username="tester",
                        worker_id="w-abc",
                        cores=1,
                    )
                    app._on_register_success(cfg)
                    self.assertEqual(app.toggle_btn["text"], "Pause Crunching")
                    self.assertEqual(app.controller.get_state(), WorkerState.RUNNING)
                    self.assertEqual(app.desktop_cfg.worker_id, "w-abc")

                    with open(temp_cfg, "r", encoding="utf-8") as f:
                        saved = json.load(f)
                    self.assertEqual(saved["worker_secret"], "keep-me")
                    self.assertEqual(saved["worker_id"], "w-abc")

                    # Test error handler
                    with patch("tkinter.messagebox.showerror"):
                        app._on_register_error("http://localhost:8000", "Connection error")
                        self.assertEqual(app.toggle_btn["text"], "Start Crunching")
                        self.assertEqual(app.status_label["text"], "STOPPED")

                    app.tray.stop()
                    app.controller.stop()
                finally:
                    root.destroy()

    @patch("src.shape_packing.client.controller.deregister_with_server")
    @patch("src.shape_packing.client.controller.flush_in_flight_heartbeat")
    @patch("src.shape_packing.client.gui.TrayManager")
    def test_autostart_toggle_reverts_on_failure(
        self, mock_tray_cls, _mock_flush, _mock_deregister
    ):
        mock_tray_cls.return_value = MagicMock()
        root = _make_tk_root(self)
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_cfg = os.path.join(tmpdir, "worker.json")
            with patch("src.shape_packing.client.gui.CONFIG_PATH", temp_cfg):
                try:
                    app = WorkerApp(root, start_minimized=False)
                    app.autostart_mgr.enable = MagicMock(return_value=False)
                    app.autostart_var.set(True)
                    with patch("tkinter.messagebox.showerror") as mock_err:
                        app._on_autostart_toggle()
                        mock_err.assert_called_once()
                    self.assertFalse(app.autostart_var.get())
                    self.assertFalse(app.desktop_cfg.autostart)
                    self.assertFalse(os.path.exists(temp_cfg))

                    app.tray.stop()
                    app.controller.stop()
                finally:
                    root.destroy()


if __name__ == "__main__":
    unittest.main()
