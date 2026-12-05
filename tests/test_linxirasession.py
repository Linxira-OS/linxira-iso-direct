import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock


MODULE_PATH = (
    Path(__file__).parents[1]
    / "airootfs/usr/lib/calamares/modules/linxirasession/main.py"
)
libcalamares = types.ModuleType("libcalamares")
GLOBALSTORE = {}
libcalamares.globalstorage = types.SimpleNamespace(value=GLOBALSTORE.get)
libcalamares.job = types.SimpleNamespace(setprogress=lambda value: None)
libcalamares.utils = types.SimpleNamespace(target_env_call=lambda args: 0)
sys.modules["libcalamares"] = libcalamares
spec = importlib.util.spec_from_file_location("linxirasession", MODULE_PATH)
linxirasession = importlib.util.module_from_spec(spec)
spec.loader.exec_module(linxirasession)


class DesktopSessionTests(unittest.TestCase):
    @staticmethod
    def receipt(selected):
        return {
            "schemaVersion": "org.linxira.installer.selection-receipt.v1",
            "status": "installed",
            "catalogSha256": "a" * 64,
            "catalogRelease": "test",
            "selectedLeafIds": selected,
            "selectedBundleIds": ["desktop-environments"],
            "selectionDocument": {
                "schemaVersion": "org.linxira.component-selection.v1",
                "catalogSha256": "a" * 64,
                "catalogRelease": "test",
                "selectedLeafIds": selected,
                "selectedBundleIds": ["desktop-environments"],
            },
        }

    def target(self, desktop):
        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name)
        receipt = root / "var/lib/linxira/installer-selection.json"
        receipt.parent.mkdir(parents=True)
        receipt.write_text(json.dumps(self.receipt([desktop])), encoding="utf-8")
        session = linxirasession.DESKTOP_SESSIONS[desktop]
        session_file = root / "usr/share/wayland-sessions" / session
        session_file.parent.mkdir(parents=True)
        session_file.touch()
        return temporary, root

    def test_selected_plasma_session_is_plasma_desktop(self):
        temporary, root = self.target("desktop-plasma")
        with temporary:
            session = linxirasession._selected_session(root)
        self.assertEqual(session, "plasma.desktop")

    def test_selected_cosmic_session_is_cosmic_desktop(self):
        temporary, root = self.target("desktop-cosmic")
        with temporary:
            session = linxirasession._selected_session(root)
        self.assertEqual(session, "cosmic.desktop")

    def test_each_desktop_maps_to_its_own_login_manager(self):
        self.assertEqual(
            linxirasession.DESKTOP_DISPLAY_MANAGERS["desktop-plasma"],
            "plasmalogin.service",
        )
        self.assertEqual(
            linxirasession.DESKTOP_DISPLAY_MANAGERS["desktop-cosmic"],
            "cosmic-greeter.service",
        )

    def test_cosmic_login_uses_cosmic_greeter_and_masks_sddm(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            session = root / "usr/share/wayland-sessions/cosmic.desktop"
            session.parent.mkdir(parents=True)
            session.touch()
            units = root / "usr/lib/systemd/system"
            units.mkdir(parents=True)
            (units / "cosmic-greeter.service").touch()
            (units / "cosmic-greeter-daemon.service").touch()
            calls = []
            with mock.patch.object(
                linxirasession,
                "_systemctl",
                side_effect=lambda _root, action, unit: calls.append((action, unit)) or True,
            ), mock.patch.object(linxirasession, "_link_display_manager") as link:
                linxirasession._configure_cosmic(root, "cosmic.desktop")
        self.assertIn(("mask", "sddm.service"), calls)
        self.assertIn(("mask", "greetd.service"), calls)
        self.assertIn(("enable", "cosmic-greeter-daemon.service"), calls)
        link.assert_called_once_with(root, "cosmic-greeter.service")

    def test_plasma_login_uses_plasma_login_manager(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            session = root / "usr/share/wayland-sessions/plasma.desktop"
            session.parent.mkdir(parents=True)
            session.touch()
            units = root / "usr/lib/systemd/system"
            units.mkdir(parents=True)
            (units / "plasmalogin.service").touch()
            calls = []
            with mock.patch.object(
                linxirasession,
                "_systemctl",
                side_effect=lambda _root, action, unit: calls.append((action, unit)) or True,
            ), mock.patch.object(linxirasession, "_link_display_manager") as link:
                linxirasession._configure_plasma(root, "plasma.desktop")
        self.assertIn(("enable", "plasmalogin.service"), calls)
        self.assertIn(("mask", "sddm.service"), calls)
        link.assert_called_once_with(root, "plasmalogin.service")

    def test_plasma_autologin_writes_drop_in(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            linxirasession._configure_plasma_autologin(root, "alice")
            config = root / "etc/plasmalogin.conf.d/10-linxira-autologin.conf"
            self.assertEqual(
                config.read_text(encoding="utf-8"),
                "[Autologin]\nUser=alice\nSession=plasma.desktop\n",
            )

    def test_plasma_autologin_is_removed_when_disabled(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "etc/plasmalogin.conf.d/10-linxira-autologin.conf"
            config.parent.mkdir(parents=True)
            config.write_text("[Autologin]\nUser=alice\n", encoding="utf-8")
            linxirasession._configure_plasma_autologin(root, None)
            self.assertFalse(config.exists())

    def test_cosmic_autologin_sets_greetd_initial_session(self):
        import tomllib

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "etc/greetd/cosmic-greeter.toml"
            config.parent.mkdir(parents=True)
            config.write_text(
                '[terminal]\nvt = "1"\n\n'
                '[default_session]\ncommand = "cosmic-greeter-start"\n'
                'user = "cosmic-greeter"\n',
                encoding="utf-8",
            )
            launcher = root / "usr/bin/start-cosmic"
            launcher.parent.mkdir(parents=True)
            launcher.touch()
            linxirasession._configure_cosmic_autologin(root, "alice")
            data = tomllib.loads(config.read_text(encoding="utf-8"))
            self.assertEqual(data["terminal"]["vt"], "1")
            self.assertEqual(data["default_session"]["command"], "cosmic-greeter-start")
            self.assertEqual(
                data["initial_session"],
                {"command": "/usr/bin/start-cosmic", "user": "alice"},
            )

    def test_cosmic_autologin_is_removed_when_disabled(self):
        import tomllib

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "etc/greetd/cosmic-greeter.toml"
            config.parent.mkdir(parents=True)
            config.write_text(
                '[default_session]\ncommand = "cosmic-greeter-start"\n'
                'user = "cosmic-greeter"\n\n'
                '[initial_session]\ncommand = "/usr/bin/start-cosmic"\n'
                'user = "alice"\n',
                encoding="utf-8",
            )
            linxirasession._configure_cosmic_autologin(root, None)
            data = tomllib.loads(config.read_text(encoding="utf-8"))
            self.assertNotIn("initial_session", data)
            self.assertEqual(data["default_session"]["user"], "cosmic-greeter")

    def test_run_applies_autologin_for_selected_desktop(self):
        temporary, root = self.target("desktop-plasma")
        units = root / "usr/lib/systemd/system"
        units.mkdir(parents=True)
        (units / "plasmalogin.service").touch()
        GLOBALSTORE["rootMountPoint"] = str(root)
        GLOBALSTORE["autoLoginUser"] = "alice"
        try:
            with mock.patch("os.path.ismount", return_value=True), mock.patch.object(
                linxirasession, "_systemctl"
            ), mock.patch.object(linxirasession, "_link_display_manager"):
                self.assertIsNone(linxirasession.run())
        finally:
            GLOBALSTORE.clear()
        config = root / "etc/plasmalogin.conf.d/10-linxira-autologin.conf"
        self.assertIn("User=alice", config.read_text(encoding="utf-8"))
        temporary.cleanup()

    def test_missing_or_multiple_desktops_fail_closed(self):
        for selected in ([], ["desktop-plasma", "desktop-cosmic"], ["desktop-cosmic", "desktop-server"]):
            with self.subTest(selected=selected), tempfile.TemporaryDirectory() as directory:
                receipt = Path(directory) / "var/lib/linxira/installer-selection.json"
                receipt.parent.mkdir(parents=True)
                receipt.write_text(json.dumps(self.receipt(selected)), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "exactly one desktop"):
                    linxirasession._selected_session(directory)

    def test_inconsistent_nested_selection_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            receipt_path = Path(directory) / "var/lib/linxira/installer-selection.json"
            receipt_path.parent.mkdir(parents=True)
            receipt = self.receipt(["desktop-plasma"])
            receipt["selectionDocument"]["selectedLeafIds"] = ["desktop-cosmic"]
            receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "inconsistent"):
                linxirasession._selected_session(directory)

    def test_only_fixed_session_values_are_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "unsupported desktop session"):
                linxirasession._require_session_file(directory, "gdm.desktop")

    def test_server_desktops_have_no_login_manager(self):
        for desktop in ("desktop-server", "desktop-server-minimal"):
            with self.subTest(desktop=desktop), tempfile.TemporaryDirectory() as directory:
                receipt = Path(directory) / "var/lib/linxira/installer-selection.json"
                receipt.parent.mkdir(parents=True)
                receipt.write_text(json.dumps(self.receipt([desktop])), encoding="utf-8")
                self.assertIsNone(linxirasession._selected_session(directory))
                GLOBALSTORE["rootMountPoint"] = str(directory)
                try:
                    with mock.patch("os.path.ismount", return_value=True):
                        self.assertIsNone(linxirasession.run())
                finally:
                    GLOBALSTORE.clear()
                self.assertFalse((Path(directory) / "var/lib/sddm/state.conf").exists())


if __name__ == "__main__":
    unittest.main()
