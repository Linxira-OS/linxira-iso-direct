import importlib.util
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock


MODULE_PATH = (
    Path(__file__).parents[1]
    / "airootfs/usr/lib/calamares/modules/linxirabranding/main.py"
)
sys.modules.setdefault("libcalamares", types.ModuleType("libcalamares"))
spec = importlib.util.spec_from_file_location("linxirabranding", MODULE_PATH)
linxirabranding = importlib.util.module_from_spec(spec)
spec.loader.exec_module(linxirabranding)


class BrandingConfigurationTests(unittest.TestCase):
    def test_invalid_console_keymap_falls_back_to_us(self):
        with tempfile.TemporaryDirectory() as temporary_root:
            root = Path(temporary_root)
            keymaps = root / "usr/share/kbd/keymaps/i386/qwerty"
            keymaps.mkdir(parents=True)
            (keymaps / "us.map.gz").touch()
            vconsole = root / "etc/vconsole.conf"
            vconsole.parent.mkdir(parents=True)
            vconsole.write_text("KEYMAP=cn\nXKBLAYOUT=cn\n", encoding="utf-8")

            linxirabranding._fix_console_keymap(root)

            self.assertEqual(
                vconsole.read_text(encoding="utf-8"),
                "KEYMAP=us\nXKBLAYOUT=cn\n",
            )

    def test_valid_console_keymap_is_preserved(self):
        with tempfile.TemporaryDirectory() as temporary_root:
            root = Path(temporary_root)
            keymaps = root / "usr/share/kbd/keymaps/i386/qwerty"
            keymaps.mkdir(parents=True)
            (keymaps / "de-latin1.map.gz").touch()
            vconsole = root / "etc/vconsole.conf"
            vconsole.parent.mkdir(parents=True)
            vconsole.write_text('KEYMAP="de-latin1"\n', encoding="utf-8")

            linxirabranding._fix_console_keymap(root)

            self.assertEqual(vconsole.read_text(encoding="utf-8"), 'KEYMAP="de-latin1"\n')

    def test_initramfs_configuration_removes_obsolete_modules_and_adds_plymouth(self):
        with tempfile.TemporaryDirectory() as temporary_root:
            mkinitcpio = Path(temporary_root) / "mkinitcpio.conf"
            mkinitcpio.write_text(
                "MODULES=(amdgpu crc32c-intel crc32c_intel crc32c)\n"
                "HOOKS=(base systemd autodetect keyboard filesystems)\n",
                encoding="utf-8",
            )

            linxirabranding._remove_obsolete_modules(mkinitcpio)
            linxirabranding._enable_plymouth(mkinitcpio)
            linxirabranding._remove_obsolete_modules(mkinitcpio)

            self.assertEqual(
                mkinitcpio.read_text(encoding="utf-8"),
                "MODULES=(amdgpu crc32c)\n"
                "HOOKS=(base systemd plymouth autodetect keyboard filesystems)\n",
            )

    def test_grub_distributor_is_branded_for_installed_system(self):
        with tempfile.TemporaryDirectory() as temporary_root:
            root = Path(temporary_root)
            grub = root / "etc/default/grub"
            grub.parent.mkdir(parents=True)
            grub.write_text(
                'GRUB_DEFAULT=0\nGRUB_DISTRIBUTOR="Arch"\nGRUB_TIMEOUT=5\n',
                encoding="utf-8",
            )

            linxirabranding._configure_grub_distributor(root)

            self.assertEqual(
                grub.read_text(encoding="utf-8"),
                'GRUB_DEFAULT=0\nGRUB_DISTRIBUTOR="Linxira OS"\nGRUB_TIMEOUT=5\n',
            )

    def test_target_plasma_layout_removes_live_installer_launcher(self):
        with tempfile.TemporaryDirectory() as temporary_root:
            temporary_root = Path(temporary_root)
            source_root = temporary_root / "source"
            target_root = temporary_root / "target"
            source = source_root / "etc/skel/.config/plasma-layout"
            source.parent.mkdir(parents=True)
            source.write_text(
                "launchers=applications:linxira-installer.desktop,"
                "applications:org.linxira.Welcome.desktop,"
                "applications:com.shellyorg.shelly.desktop\n",
                encoding="utf-8",
            )

            relative_target = Path("etc/skel/.config/plasma-layout")
            linxirabranding._install_target_plasma_layout(
                source, target_root, relative_target
            )

            target = target_root / relative_target
            contents = target.read_text(encoding="utf-8")
            self.assertNotIn("linxira-installer.desktop", contents)
            self.assertIn("org.linxira.Welcome.desktop", contents)
            self.assertIn("com.shellyorg.shelly.desktop", contents)

    def test_run_copies_dark_kde_defaults_to_target(self):
        source = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn('_copy_file("/etc/skel/.config/kdeglobals", root)', source)
        self.assertIn('_copy_file("/etc/skel/.config/kwinrc", root)', source)

    def test_terminal_defaults_use_fish_with_bash_login(self):
        source = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn('_copy_file("/etc/skel/.config/konsolerc", root)', source)
        self.assertIn('_copy_file("/usr/share/konsole/Linxira.profile", root)', source)
        self.assertIn(
            '"/etc/skel/.config/cosmic/com.system76.CosmicTerm/v1/profiles"',
            source,
        )
        self.assertNotIn("nushell", source)

        users = (
            MODULE_PATH.parents[5] / "etc/calamares/modules/users.conf"
        ).read_text(encoding="utf-8")
        self.assertIn("shell: /bin/bash", users)

        konsolerc = (
            MODULE_PATH.parents[5] / "etc/skel/.config/konsolerc"
        ).read_text(encoding="utf-8")
        self.assertIn("DefaultProfile=Linxira.profile", konsolerc)

        konsole_profile = (
            MODULE_PATH.parents[5] / "usr/share/konsole/Linxira.profile"
        ).read_text(encoding="utf-8")
        self.assertIn("Command=/usr/bin/fish", konsole_profile)

        cosmic_profile = (
            MODULE_PATH.parents[5]
            / "etc/skel/.config/cosmic/com.system76.CosmicTerm/v1/profiles"
        ).read_text(encoding="utf-8")
        self.assertIn('command: "/usr/bin/fish"', cosmic_profile)

    def test_plasma_defaults_are_selection_aware(self):
        storage = types.SimpleNamespace(value=lambda key: {"selectedLeafIds": ["desktop-plasma"]})
        with mock.patch.object(linxirabranding.libcalamares, "globalstorage", storage, create=True):
            self.assertTrue(linxirabranding._plasma_selected())
            self.assertFalse(linxirabranding._cosmic_selected())
        storage = types.SimpleNamespace(value=lambda key: {"selectedLeafIds": ["desktop-cosmic"]})
        with mock.patch.object(linxirabranding.libcalamares, "globalstorage", storage, create=True):
            self.assertFalse(linxirabranding._plasma_selected())
            self.assertTrue(linxirabranding._cosmic_selected())

    def test_cosmic_favorites_are_copied_for_cosmic_installs(self):
        source = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn(
            '_copy_file(\n                "/etc/skel/.config/cosmic/com.system76.CosmicAppList/v1/favorites",\n                root,\n            )',
            source,
        )

    def test_cosmic_background_uses_origin_deep(self):
        source = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn(
            '"/etc/skel/.config/cosmic/com.system76.CosmicBackground/v1/all"',
            source,
        )
        config = (
            MODULE_PATH.parents[5]
            / "etc/skel/.config/cosmic/com.system76.CosmicBackground/v1/all"
        )
        contents = config.read_text(encoding="utf-8")
        self.assertIn(
            'source: Path("/usr/share/backgrounds/linxira/origin-deep.png")',
            contents,
        )
        self.assertIn("scaling_mode: Zoom", contents)

    def test_cosmic_panel_and_dock_are_translucent(self):
        source = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn(
            '"/etc/skel/.config/cosmic/com.system76.CosmicPanel.Panel/v1/opacity"',
            source,
        )
        self.assertIn(
            '"/etc/skel/.config/cosmic/com.system76.CosmicPanel.Dock/v1/opacity"',
            source,
        )
        self.assertIn(
            '"/etc/skel/.config/cosmic/com.system76.CosmicTheme.Mode/v1/is_dark"',
            source,
        )
        skel = MODULE_PATH.parents[5] / "etc/skel/.config/cosmic"
        self.assertEqual(
            (skel / "com.system76.CosmicPanel.Panel/v1/opacity").read_text().strip(),
            "0.78",
        )
        self.assertEqual(
            (skel / "com.system76.CosmicPanel.Dock/v1/opacity").read_text().strip(),
            "0.82",
        )
        self.assertEqual(
            (skel / "com.system76.CosmicTheme.Mode/v1/is_dark").read_text().strip(),
            "true",
        )

    def test_kde_panel_pins_terminal_before_the_installer(self):
        panel = (
            MODULE_PATH.parents[5]
            / "etc/skel/.config/plasma-org.kde.plasma.desktop-appletsrc"
        )
        contents = panel.read_text(encoding="utf-8")
        self.assertIn(
            "launchers=applications:org.kde.konsole.desktop,"
            "applications:linxira-installer.desktop,",
            contents,
        )

    def test_branding_installs_desktop_neutral_welcome_autostart(self):
        source = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn(
            '_copy_file("/etc/xdg/autostart/org.linxira.Welcome.desktop", root)',
            source,
        )


if __name__ == "__main__":
    unittest.main()
