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
