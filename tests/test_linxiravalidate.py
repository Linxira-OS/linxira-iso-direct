import importlib.util
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock


MODULE_PATH = (
    Path(__file__).parents[1]
    / "airootfs/usr/lib/calamares/modules/linxiravalidate/main.py"
)
CATALOG_PATH = Path(__file__).parents[2] / "linxira-catalog/catalog/catalog-v3.json"
sys.modules.setdefault("libcalamares", types.ModuleType("libcalamares"))
spec = importlib.util.spec_from_file_location("linxiravalidate", MODULE_PATH)
linxiravalidate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(linxiravalidate)


class InstalledSystemValidationTests(unittest.TestCase):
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

    def test_validator_requires_component_manager_and_catalog_v3(self):
        source = MODULE_PATH.read_text(encoding="utf-8")
        for value in (
            '"linxira-component-manager"',
            '"linxira-completion-agent"',
            '"linxira-gaming-manager"',
            '"linxira-hwd-detector"',
            '"linxira-hardware-driver-manager"',
            '"linxira-recovery-diagnostics"',
            '"linxira-update"',
            '"/usr/bin/linxira-component-manager"',
            '"/usr/bin/linxira-completion-agent"',
            '"/usr/bin/linxira-gaming-manager"',
            '"/usr/bin/linxira-hwd-detector"',
            '"/usr/bin/linxira-hardware-driver-manager"',
            '"/usr/bin/linxira-recovery-diagnostics"',
            '"/usr/bin/linxira-components-service"',
            '"/usr/lib/systemd/system/linxira-components.service"',
            'EXPECTED_VERSIONS_PATH',
            '"/usr/bin/linxira-components-worker"',
            '"/usr/lib/systemd/system/linxira-components-worker@.service"',
            '"/usr/bin/linxira-update"',
            '"/etc/xdg/autostart/org.linxira.Completion.desktop"',
            '"/usr/share/applications/org.linxira.ComponentManager.desktop"',
            '"/usr/share/linxira/catalog/catalog-v3.json"',
            '"/usr/share/linxira/catalog/catalog-v3.schema.json"',
        ):
            self.assertIn(value, source)

    def _esp_root(self, windows=False, fallback=False):
        import tempfile
        from pathlib import Path

        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        loader = root / "boot/efi/EFI/linxira/grubx64.efi"
        loader.parent.mkdir(parents=True)
        loader.write_bytes(b"grub")
        if windows:
            (root / "boot/efi/EFI/Microsoft/Boot").mkdir(parents=True)
            (root / "boot/efi/EFI/Microsoft/Boot/bootmgfw.efi").write_bytes(b"win")
        if fallback:
            (root / "boot/efi/EFI/BOOT").mkdir(parents=True)
            (root / "boot/efi/EFI/BOOT/BOOTX64.EFI").write_bytes(b"old")
        return root

    def test_efi_fallback_is_added_on_a_dedicated_esp(self):
        from pathlib import Path

        root = self._esp_root()
        self.assertTrue(linxiravalidate._ensure_efi_fallback(root))
        self.assertEqual(
            (root / "boot/efi/EFI/BOOT/BOOTX64.EFI").read_bytes(), b"grub"
        )

    def test_efi_fallback_never_touches_a_shared_windows_esp(self):
        root = self._esp_root(windows=True)
        self.assertFalse(linxiravalidate._ensure_efi_fallback(root))
        self.assertFalse((root / "boot/efi/EFI/BOOT/BOOTX64.EFI").exists())

    def test_efi_fallback_keeps_an_existing_file(self):
        root = self._esp_root(fallback=True)
        self.assertFalse(linxiravalidate._ensure_efi_fallback(root))
        self.assertEqual(
            (root / "boot/efi/EFI/BOOT/BOOTX64.EFI").read_bytes(), b"old"
        )

    def test_version_check_accepts_newer_and_rejects_older(self):
        newer = types.SimpleNamespace(returncode=0, stdout="1\n", stderr="")
        equal = types.SimpleNamespace(returncode=0, stdout="0\n", stderr="")
        older = types.SimpleNamespace(returncode=0, stdout="-1\n", stderr="")
        module = linxiravalidate
        with mock.patch.object(module.subprocess, "run", return_value=newer):
            self.assertTrue(module._version_is_newer_or_equal("1.24.0-1", "1.23.0-3"))
        with mock.patch.object(module.subprocess, "run", return_value=equal):
            self.assertTrue(module._version_is_newer_or_equal("1.23.0-3", "1.23.0-3"))
        with mock.patch.object(module.subprocess, "run", return_value=older):
            self.assertFalse(module._version_is_newer_or_equal("1.23.0-2", "1.23.0-3"))
        with mock.patch.object(module.subprocess, "run", side_effect=OSError):
            self.assertTrue(module._version_is_newer_or_equal("1.23.0-3", "1.23.0-3"))
            self.assertFalse(module._version_is_newer_or_equal("1.23.0-2", "1.23.0-3"))

    def test_validator_requires_installer_selection_receipt(self):
        source = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn('"/var/lib/linxira/installer-selection.json"', source)

    def test_cosmic_first_class_desktop_requirements_match_catalog(self):
        # 2026-09-20: COSMIC 第二个一等桌面 —— 会话文件 + 逐包校验集合,
        # 与 catalog desktop-cosmic artifact ids 完全一致。
        # 2026-09-21 修复: Arch cosmic-session 包的会话文件是 cosmic.desktop。
        session, packages = linxiravalidate.DESKTOP_REQUIREMENTS["desktop-cosmic"]
        self.assertEqual(session, "cosmic.desktop")
        self.assertEqual(
            list(packages),
            [
                "cosmic-app-library",
                "cosmic-applets",
                "cosmic-bg",
                "cosmic-comp",
                "cosmic-files",
                "cosmic-icon-theme",
                "cosmic-idle",
                "cosmic-launcher",
                "cosmic-monitor",
                "cosmic-notifications",
                "cosmic-osd",
                "cosmic-panel",
                "cosmic-randr",
                "cosmic-screenshot",
                "cosmic-session",
                "cosmic-settings",
                "cosmic-settings-daemon",
                "cosmic-sound-theme",
                "cosmic-store",
                "cosmic-terminal",
                "cosmic-text-editor",
                "cosmic-wallpapers",
                "cosmic-workspaces",
                "pop-icon-theme",
                "cosmic-greeter",
                "xdg-desktop-portal-cosmic",
                "vulkan-swrast",
            ],
        )
        catalog = json.loads(
            (CATALOG_PATH).read_text(encoding="utf-8")
        )
        cosmic = next(d for d in catalog["desktops"] if d["id"] == "desktop-cosmic")
        self.assertEqual(set(packages), set(cosmic["artifact"]["ids"]))

    def test_selected_catalog_packages_are_returned_for_validation(self):
        with tempfile.TemporaryDirectory() as temporary_root:
            root = Path(temporary_root)
            catalog_path = root / "usr/share/linxira/catalog/catalog-v3.json"
            catalog_path.parent.mkdir(parents=True)
            catalog_path.write_text(json.dumps({
                "catalogVersion": 3,
                "release": "test",
                "desktops": [{
                    "id": "desktop-plasma",
                    "provider": "pacman",
                    "source": "arch",
                    "artifact": {"type": "package-group", "ids": ["plasma-meta"]},
                }],
                "applications": [],
                "components": [],
                "operations": [],
            }), encoding="utf-8")
            receipt = self.receipt(["desktop-plasma"])
            receipt["catalogSha256"] = hashlib.sha256(catalog_path.read_bytes()).hexdigest()
            receipt["catalogRelease"] = "test"
            receipt["satisfiedItems"] = ["desktop-plasma"]
            receipt["pendingItems"] = []
            receipt["installedItems"] = ["desktop-plasma"]
            receipt["deferredItems"] = []
            receipt["itemStatuses"] = [
                {"id": "desktop-plasma", "status": "installed"}
            ]
            receipt["installedSelectedPackages"] = ["plasma-meta"]
            receipt_path = root / "var/lib/linxira/installer-selection.json"
            receipt_path.parent.mkdir(parents=True)
            receipt_path.write_text(json.dumps(receipt), encoding="utf-8")

            self.assertEqual(
                linxiravalidate._selected_package_requirements(root), ["plasma-meta"]
            )

    def test_selected_package_validation_rejects_status_disagreement(self):
        with tempfile.TemporaryDirectory() as temporary_root:
            root = Path(temporary_root)
            catalog_path = root / "usr/share/linxira/catalog/catalog-v3.json"
            catalog_path.parent.mkdir(parents=True)
            catalog_path.write_text(json.dumps({
                "catalogVersion": 3,
                "release": "test",
                "desktops": [{
                    "id": "desktop-plasma",
                    "provider": "pacman",
                    "source": "arch",
                    "artifact": {"type": "package", "ids": ["plasma-meta"]},
                }],
            }), encoding="utf-8")
            receipt = self.receipt(["desktop-plasma"])
            receipt.update({
                "catalogSha256": hashlib.sha256(catalog_path.read_bytes()).hexdigest(),
                "satisfiedItems": ["desktop-plasma"],
                "pendingItems": [],
                "installedItems": [],
                "deferredItems": [],
                "itemStatuses": [{"id": "desktop-plasma", "status": "installed"}],
                "installedSelectedPackages": ["plasma-meta"],
            })
            receipt_path = root / "var/lib/linxira/installer-selection.json"
            receipt_path.parent.mkdir(parents=True)
            receipt_path.write_text(json.dumps(receipt), encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "classifications disagree"):
                linxiravalidate._selected_package_requirements(root)

    def test_chromium_and_libreoffice_fresh_are_required_by_final_validation(self):
        with tempfile.TemporaryDirectory() as temporary_root:
            root = Path(temporary_root)
            catalog_path = root / "usr/share/linxira/catalog/catalog-v3.json"
            catalog_path.parent.mkdir(parents=True)
            catalog_path.write_text(json.dumps({
                "catalogVersion": 3,
                "release": "test",
                "desktops": [],
                "applications": [
                    {
                        "id": "chromium",
                        "provider": "pacman",
                        "source": "arch",
                        "artifact": {"type": "package", "ids": ["chromium"]},
                    },
                    {
                        "id": "libreoffice-fresh",
                        "provider": "pacman",
                        "source": "arch",
                        "artifact": {
                            "type": "package",
                            "ids": ["libreoffice-fresh"],
                        },
                    },
                ],
                "components": [],
                "operations": [],
            }), encoding="utf-8")
            selected = ["chromium", "libreoffice-fresh"]
            receipt = self.receipt(selected)
            receipt.update({
                "catalogSha256": hashlib.sha256(catalog_path.read_bytes()).hexdigest(),
                "satisfiedItems": selected,
                "pendingItems": [],
                "installedItems": selected,
                "deferredItems": [],
                "itemStatuses": [
                    {"id": leaf_id, "status": "installed"} for leaf_id in selected
                ],
                "installedSelectedPackages": ["chromium", "libreoffice-fresh"],
            })
            receipt["selectionDocument"]["selectedLeafIds"] = selected
            receipt_path = root / "var/lib/linxira/installer-selection.json"
            receipt_path.parent.mkdir(parents=True)
            receipt_path.write_text(json.dumps(receipt), encoding="utf-8")

            self.assertEqual(
                linxiravalidate._selected_package_requirements(root),
                ["chromium", "libreoffice-fresh"],
            )

    def test_package_group_is_satisfied_only_when_all_sync_group_members_are_installed(self):
        group = types.SimpleNamespace(returncode=0, stdout="gcc\nmake\n")
        with mock.patch.object(linxiravalidate, "_package_installed") as installed, mock.patch.object(
            linxiravalidate.subprocess, "run", return_value=group
        ):
            installed.side_effect = lambda _root, package: package in {"gcc", "make"}
            self.assertTrue(
                linxiravalidate._package_or_group_installed("/target", "base-devel")
            )
            installed.side_effect = lambda _root, package: package == "gcc"
            self.assertFalse(
                linxiravalidate._package_or_group_installed("/target", "base-devel")
            )

    def test_cosmic_receipt_adds_session_and_package_requirements(self):
        with tempfile.TemporaryDirectory() as temporary_root:
            receipt = Path(temporary_root) / "var/lib/linxira/installer-selection.json"
            receipt.parent.mkdir(parents=True)
            receipt.write_text(
                json.dumps(self.receipt(["desktop-cosmic"])),
                encoding="utf-8",
            )
            desktop, session, packages = linxiravalidate._selection_requirements(temporary_root)
        self.assertEqual(desktop, "desktop-cosmic")
        self.assertEqual(session, "cosmic.desktop")
        self.assertIn("cosmic-session", packages)
        self.assertIn("cosmic-settings", packages)
        self.assertIn("xdg-desktop-portal-cosmic", packages)

    def test_validator_rejects_inconsistent_nested_selection(self):
        with tempfile.TemporaryDirectory() as temporary_root:
            receipt_path = Path(temporary_root) / "var/lib/linxira/installer-selection.json"
            receipt_path.parent.mkdir(parents=True)
            receipt = self.receipt(["desktop-plasma"])
            receipt["selectionDocument"]["selectedBundleIds"] = ["app-web"]
            receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "inconsistent"):
                linxiravalidate._selection_requirements(temporary_root)

    def test_validator_enforces_per_desktop_login_managers(self):
        source = MODULE_PATH.read_text(encoding="utf-8")
        for value in (
            '"wireplumber"',
            '"xdg-desktop-portal"',
            '"xdg-desktop-portal-kde"',
            '"gdm"',
            '"plasma-login-manager"',
            '"desktop-plasma": "plasmalogin.service"',
            '"desktop-cosmic": "cosmic-greeter.service"',
            '"desktop-plasma": "plasma-login-manager"',
            '"plasma.desktop"',
            '"cosmic.desktop"',
        ):
            self.assertIn(value, source)

    def _run_validator(self, selected, queried, receipt_overrides=None):
        with tempfile.TemporaryDirectory() as temporary_root:
            root = Path(temporary_root)
            catalog_path = root / "usr/share/linxira/catalog/catalog-v3.json"
            catalog_path.parent.mkdir(parents=True)
            catalog_path.write_text(json.dumps({
                "catalogVersion": 3,
                "release": "test",
                "desktops": [{
                    "id": selected[0],
                    "provider": "pacman",
                    "source": "arch",
                    "artifact": {"type": "package", "ids": []},
                }],
                "applications": [],
                "components": [],
                "operations": [],
            }), encoding="utf-8")
            receipt = self.receipt(selected)
            receipt["catalogSha256"] = hashlib.sha256(catalog_path.read_bytes()).hexdigest()
            receipt["selectionDocument"]["catalogSha256"] = receipt["catalogSha256"]
            receipt["catalogRelease"] = "test"
            receipt["satisfiedItems"] = list(selected)
            receipt["pendingItems"] = []
            receipt["installedItems"] = list(selected)
            receipt["deferredItems"] = []
            receipt["itemStatuses"] = [
                {"id": leaf_id, "status": "installed"} for leaf_id in selected
            ]
            receipt["installedSelectedPackages"] = []
            receipt.update(receipt_overrides or {})
            receipt_path = root / "var/lib/linxira/installer-selection.json"
            receipt_path.parent.mkdir(parents=True)
            receipt_path.write_text(json.dumps(receipt), encoding="utf-8")

            versions = {
                "linxira-hwd-detector": "1.23.0-2",
                "linxira-components": "0.8.2-1",
                "linxira-hardware-driver-manager": "0.4.0-3",
            }
            globalstore = {
                "rootMountPoint": str(root),
                "packagechooser_bootloader": "grub",
            }
            with mock.patch("os.path.ismount", return_value=True), \
                    mock.patch.object(
                        linxiravalidate.libcalamares,
                        "globalstorage",
                        types.SimpleNamespace(value=globalstore.get),
                        create=True,
                    ), \
                    mock.patch.object(
                        linxiravalidate,
                        "_package_installed",
                        side_effect=lambda root, package: queried.append(package) or True,
                    ), \
                    mock.patch.object(
                        linxiravalidate,
                        "_package_or_group_installed",
                        return_value=True,
                    ), \
                    mock.patch.object(
                        linxiravalidate,
                        "_package_version",
                        side_effect=lambda root, package: versions[package],
                    ), \
                    mock.patch.object(
                        linxiravalidate,
                        "_expected_versions",
                        return_value=versions,
                    ):
                return linxiravalidate.run()

    def test_cosmic_selection_does_not_require_plasma_exclusive_packages(self):
        queried = []
        result = self._run_validator(["desktop-cosmic"], queried)
        self.assertIn("shelly", queried)
        self.assertIn("cosmic-greeter", queried)
        # SDDM is only probed by the unsupported-display-manager check.
        self.assertEqual(queried.count("sddm"), 1)
        self.assertNotIn("kinfocenter", queried)
        self.assertNotIn("plasma-systemmonitor", queried)
        self.assertNotIn("xdg-desktop-portal-kde", queried)
        self.assertIsNotNone(result)
        self.assertIn("missing file: /usr/share/wayland-sessions/cosmic.desktop", result[1])
        self.assertNotIn("plasma.desktop", result[1])

    def test_plasma_selection_requires_plasma_exclusive_packages(self):
        queried = []
        result = self._run_validator(["desktop-plasma"], queried)
        self.assertIn("linxira-zeta", queried)
        self.assertIn("linxira-zeta-c-bin", queried)
        self.assertIn("linxira-zeta-ide", queried)
        self.assertIn("kinfocenter", queried)
        self.assertIn("plasma-systemmonitor", queried)
        self.assertIn("xdg-desktop-portal-kde", queried)
        self.assertIn("wireplumber", queried)
        self.assertIn("plasma-login-manager", queried)
        # SDDM is only probed by the unsupported-display-manager check.
        self.assertEqual(queried.count("sddm"), 1)
        self.assertIsNotNone(result)
        self.assertIn("missing file: /usr/share/wayland-sessions/plasma.desktop", result[1])

    def test_minimal_baseline_uses_slim_requirement_set(self):
        queried = []
        result = self._run_validator(
            ["desktop-server-minimal"],
            queried,
            receipt_overrides={"minimalBaseline": True},
        )
        self.assertIn("base", queried)
        self.assertIn("linux-lts", queried)
        self.assertIn("grub", queried)
        self.assertNotIn("shelly", queried)
        self.assertNotIn("linxira-welcome", queried)
        self.assertNotIn("sddm", queried)
        self.assertIsNotNone(result)
        self.assertIn("missing file: /etc/fstab", result[1])
        self.assertNotIn("/usr/bin/linxira-config", result[1])


    def test_validator_rejects_arch_branded_grub_menu(self):
        source = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn('GRUB_DISTRIBUTOR="Linxira OS"', source)
        self.assertIn("Advanced options for Arch Linux", source)
        self.assertIn("GRUB menu still uses Arch Linux branding", source)

    def test_obsolete_initcpio_module_spellings_are_found_in_all_config_locations(self):
        with tempfile.TemporaryDirectory() as temporary_root:
            root = Path(temporary_root)
            main_config = root / "etc/mkinitcpio.conf"
            drop_in = root / "etc/mkinitcpio.conf.d/graphics.conf"
            preset = root / "etc/mkinitcpio.d/linux.preset"
            main_config.parent.mkdir(parents=True)
            drop_in.parent.mkdir(parents=True)
            preset.parent.mkdir(parents=True)
            main_config.write_text("MODULES=(crc32c-intel)\n", encoding="utf-8")
            drop_in.write_text("MODULES=(crc32c_intel)\n", encoding="utf-8")
            preset.write_text("ALL_kver=/boot/vmlinuz-linux\n", encoding="utf-8")

            self.assertEqual(
                linxiravalidate._obsolete_initcpio_configs(root),
                [
                    "/etc/mkinitcpio.conf",
                    "/etc/mkinitcpio.conf.d/graphics.conf",
                ],
            )

    def test_supported_crc32c_module_is_not_rejected(self):
        with tempfile.TemporaryDirectory() as temporary_root:
            config = Path(temporary_root) / "etc/mkinitcpio.conf"
            config.parent.mkdir(parents=True)
            config.write_text("MODULES=(amdgpu crc32c)\n", encoding="utf-8")

            self.assertEqual(
                linxiravalidate._obsolete_initcpio_configs(temporary_root), []
            )


if __name__ == "__main__":
    unittest.main()


class GrubEnvValidationTests(unittest.TestCase):
    def test_esp_grubenv_is_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "etc").mkdir()
            (root / "etc/fstab").write_text(
                "UUID=0123-4567 /boot/efi vfat umask=0077 0 2\n",
                encoding="utf-8",
            )
            env = root / "boot/efi/EFI/linxira/grubenv"
            env.parent.mkdir(parents=True)
            env.write_text("saved_entry=0\n", encoding="utf-8")
            self.assertEqual(linxiravalidate._grub_env_failures(root), [])

    def test_btrfs_grubenv_is_rejected_when_esp_exists(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "etc").mkdir()
            (root / "etc/fstab").write_text(
                "UUID=0123-4567 /boot/efi vfat umask=0077 0 2\n",
                encoding="utf-8",
            )
            legacy = root / "boot/grub/grubenv"
            legacy.parent.mkdir(parents=True)
            legacy.write_text("saved_entry=0\n", encoding="utf-8")
            failures = linxiravalidate._grub_env_failures(root)
            self.assertTrue(any("ESP" in item for item in failures))
            self.assertTrue(any("/boot/grub/grubenv" in item for item in failures))

    def test_final_cleanup_removes_btrfs_env_after_grub_mkconfig(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "etc").mkdir()
            (root / "etc/fstab").write_text(
                "UUID=0123-4567 /boot/efi vfat umask=0077 0 2\n",
                encoding="utf-8",
            )
            esp_env = root / "boot/efi/EFI/linxira/grubenv"
            esp_env.parent.mkdir(parents=True)
            esp_env.write_text("saved_entry=0\n", encoding="utf-8")
            legacy = root / "boot/grub/grubenv"
            legacy.parent.mkdir(parents=True)
            legacy.write_text("", encoding="utf-8")
            self.assertTrue(linxiravalidate._remove_btrfs_grubenv(root))
            self.assertFalse(legacy.exists())
            self.assertEqual(linxiravalidate._grub_env_failures(root), [])

    def test_final_cleanup_does_not_touch_bios_block(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "etc").mkdir()
            (root / "etc/fstab").write_text(
                "UUID=root-uuid / btrfs rw,subvol=@ 0 0\n",
                encoding="utf-8",
            )
            legacy = root / "boot/grub/grubenv"
            legacy.parent.mkdir(parents=True)
            legacy.write_text("saved_entry=0\n", encoding="utf-8")
            self.assertFalse(linxiravalidate._remove_btrfs_grubenv(root))
            self.assertTrue(legacy.exists())

    def test_bios_install_without_esp_is_not_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "etc").mkdir()
            (root / "etc/fstab").write_text(
                "UUID=root-uuid / btrfs rw,subvol=@ 0 0\n",
                encoding="utf-8",
            )
            legacy = root / "boot/grub/grubenv"
            legacy.parent.mkdir(parents=True)
            legacy.write_text("saved_entry=0\n", encoding="utf-8")
            self.assertEqual(linxiravalidate._grub_env_failures(root), [])
