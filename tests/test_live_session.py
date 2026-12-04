from pathlib import Path
import json
import unittest
import xml.etree.ElementTree as ET


PROFILE_ROOT = Path(__file__).parents[1]
BUILD_SCRIPT = PROFILE_ROOT / "build-direct-iso.sh"
LIVE_SESSION = PROFILE_ROOT / "airootfs/usr/local/bin/linxira-live-session"
INSTALLER_SHELL = PROFILE_ROOT / "airootfs/usr/local/bin/linxira-installer-shell"
SDDM_CONFIG = PROFILE_ROOT / "airootfs/etc/sddm.conf.d/10-linxira-live.conf"
WELCOME_SOURCE = PROFILE_ROOT.parent / "linxira-welcome"
WELCOME = WELCOME_SOURCE / "src/linxira-welcome"
WELCOME_AUTOSTART = PROFILE_ROOT / "airootfs/etc/xdg/autostart/org.linxira.Welcome.desktop"
WELCOME_I18N = WELCOME_SOURCE / "data/i18n"
CANONICAL_LOGO = PROFILE_ROOT.parent / "linxira-artwork/assets/logo/linxira-l.svg"
SHIPPED_LOGO = PROFILE_ROOT / "airootfs/etc/calamares/branding/linxira/linxira-logo.svg"
BOOT_CONFIGS = (
    PROFILE_ROOT / "grub/grub.cfg",
    PROFILE_ROOT / "grub/loopback.cfg",
    PROFILE_ROOT / "syslinux/archiso_sys-linux.cfg",
)
LIVE_PACKAGES = PROFILE_ROOT / "packages.x86_64"
TARGET_PACKAGES = PROFILE_ROOT / "target-packages.x86_64"
CANDIDATE_PACKAGES = PROFILE_ROOT / "offline-candidate-packages.x86_64"
DESKTOP_PACKAGES = PROFILE_ROOT / "desktop-packages.x86_64"
PACMAN_CONFIG = PROFILE_ROOT / "pacman.conf"
INSTALLER_METAINFO = (
    PROFILE_ROOT / "airootfs/usr/share/metainfo/org.linxira.Installer.metainfo.xml"
)


class LiveSessionTests(unittest.TestCase):
    def test_live_session_only_starts_plasma(self):
        script = LIVE_SESSION.read_text(encoding="utf-8")
        self.assertIn("plasma-dbus-run-session-if-needed", script)
        self.assertIn("startplasma-wayland", script)
        self.assertNotIn("sleep", script)
        self.assertNotIn("linxira-installer-shell", script)
        self.assertNotIn("linxira.mode", script)
        self.assertNotIn("kwin_wayland --xwayland --exit-with-session", script)

    def test_boot_menu_has_one_live_entry_and_no_mode_switch(self):
        for path in BOOT_CONFIGS:
            config = path.read_text(encoding="utf-8")
            self.assertIn("Start Linxira OS", config)
            self.assertNotIn("linxira.mode", config)
            self.assertNotIn("Try Linxira OS", config)

    def test_media_and_vpn_apps_follow_the_preinstall_policy(self):
        live_packages = set(LIVE_PACKAGES.read_text(encoding="utf-8").splitlines())
        target_packages = set(TARGET_PACKAGES.read_text(encoding="utf-8").splitlines())
        candidate_packages = set(
            CANDIDATE_PACKAGES.read_text(encoding="utf-8").splitlines()
        )
        self.assertTrue({"openconnect", "stoken", "haruna"}.isdisjoint(live_packages))
        self.assertTrue({"pptpclient", "vpnc"}.isdisjoint(live_packages))
        self.assertTrue({"networkmanager-openvpn", "wireguard-tools"}.issubset(live_packages))
        self.assertTrue({"networkmanager-openvpn", "wireguard-tools"}.issubset(target_packages))
        # 2026-08-12 产品决策: KDE 生态应用随 Plasma 桌面走 offline-candidate, 不再进无条件 baseline
        self.assertNotIn("gwenview", target_packages)
        self.assertIn("gwenview", candidate_packages)
        self.assertTrue({"haruna", "vlc"}.isdisjoint(target_packages))
        mimeapps = (PROFILE_ROOT / "airootfs/etc/xdg/mimeapps.list").read_text(encoding="utf-8")
        self.assertNotIn("haruna", mimeapps.lower())

    def test_multilib_is_enabled_for_the_reviewed_gaming_workflow(self):
        config = PACMAN_CONFIG.read_text(encoding="utf-8")
        self.assertIn("\n[multilib]\nInclude = /etc/pacman.d/mirrorlist\n", config)
        self.assertNotIn("\n#[multilib]\n", config)

    def test_global_mime_policy_only_sets_firefox_web_handlers(self):
        mimeapps = (PROFILE_ROOT / "airootfs/etc/xdg/mimeapps.list").read_text(encoding="utf-8")
        for desktop in ("org.kde", "dolphin", "kate", "okular", "gwenview", "ark"):
            self.assertNotIn(desktop, mimeapps.lower())
        self.assertIn("x-scheme-handler/http=firefox.desktop", mimeapps)
        self.assertIn("x-scheme-handler/https=firefox.desktop", mimeapps)
        self.assertIn("text/html=firefox.desktop", mimeapps)

    def test_grub_loads_png_support_before_the_background(self):
        config = BOOT_CONFIGS[0].read_text(encoding="utf-8")
        self.assertLess(config.index("insmod png"), config.index("background_image"))
        self.assertIn('loadfont "/boot/grub/fonts/unicode.pf2"', config)
        self.assertIn('background_image "/boot/grub/splash.png"', config)

    def test_build_includes_the_grub_font_required_by_gfxterm(self):
        script = BUILD_SCRIPT.read_text(encoding="utf-8")
        self.assertIn("/usr/share/grub/unicode.pf2", script)
        self.assertIn('grub/fonts/unicode.pf2', script)

    def test_welcome_autostarts_without_starting_calamares(self):
        self.assertFalse(WELCOME_AUTOSTART.exists())
        self.assertIn(
            "etc/xdg/autostart/org.linxira.Welcome.desktop",
            (PROFILE_ROOT / "build-direct-iso.sh").read_text(encoding="utf-8"),
        )

    def test_welcome_has_fixed_launchers_and_no_privileged_shell(self):
        script = WELCOME.read_text(encoding="utf-8")
        self.assertIn('"installer": (LIVE_INSTALLER, [])', script)
        self.assertIn("QProcess.startDetached(executable, list(arguments))", script)
        for forbidden in ("shell=True", "bash -c", "sudo", "pkexec"):
            self.assertNotIn(forbidden, script)

    def test_welcome_translations_have_a_complete_base_and_allow_fallback(self):
        translations = [
            json.loads(path.read_text(encoding="utf-8"))
            for path in sorted(WELCOME_I18N.glob("*.json"))
        ]
        self.assertEqual(len(translations), 9)
        base_keys = {
            "home", "status", "help", "install", "open_software",
            "open_components", "open_config", "open_settings", "health",
            "first_completion", "docs", "website", "wiki", "github",
        }
        for translation in translations:
            self.assertTrue(base_keys.issubset(translation))
        simplified_chinese = json.loads((WELCOME_I18N / "zh_CN.json").read_text(encoding="utf-8"))
        for key in ("home", "status", "help", "open_config", "open_components"):
            self.assertIn(key, simplified_chinese)

    def test_welcome_only_routes_to_fixed_product_surfaces(self):
        script = WELCOME.read_text(encoding="utf-8")
        self.assertIn('"package_center": ("/usr/bin/linxira-package-center", [])', script)
        self.assertIn('"component_manager": ("/usr/bin/linxira-component-manager", [])', script)
        self.assertIn('"config": ("/usr/bin/konsole"', script)
        self.assertNotIn('"mirrors":', script)
        self.assertNotIn('"miniforge":', script)
        self.assertNotIn('self.catalog.get("applications", [])', script)

    def test_canonical_logo_is_the_shipped_mark(self):
        """品牌标志 = 艺术仓的 Origin Frame(原点框), 且随 ISO 发出的副本一致。"""
        canonical = CANONICAL_LOGO.read_text(encoding="utf-8").replace("\r\n", "\n")
        shipped = SHIPPED_LOGO.read_text(encoding="utf-8").replace("\r\n", "\n")
        self.assertEqual(canonical, shipped)
        for marker in (
            'aria-label="Linxira Origin Frame mark"',
            'stroke="#20B8B0" stroke-width="76"',
            'stroke="#0E1417" stroke-width="36"',
            'fill="#F36F5D"',
        ):
            self.assertIn(marker, canonical)

    def test_default_desktop_uses_dark_kde_settings(self):
        kdeglobals = (PROFILE_ROOT / "airootfs/etc/skel/.config/kdeglobals").read_text(encoding="utf-8")
        self.assertIn("ColorScheme=BreezeDark", kdeglobals)
        self.assertIn("LookAndFeelPackage=org.kde.breezedark.desktop", kdeglobals)
        desktop = (PROFILE_ROOT / "airootfs/etc/skel/.config/plasma-org.kde.plasma.desktop-appletsrc").read_text(encoding="utf-8")
        self.assertIn("Image=/usr/share/wallpapers/LinxiraOS/contents/images/current.svg", desktop)
        tmpfiles = (PROFILE_ROOT / "airootfs/usr/lib/tmpfiles.d/linxira-live-tmpfiles.conf").read_text(encoding="utf-8")
        self.assertIn("/home/installer/.config/kdeglobals", tmpfiles)

    def test_live_session_does_not_lock_or_suspend_on_idle(self):
        tmpfiles = (PROFILE_ROOT / "airootfs/usr/lib/tmpfiles.d/linxira-live-tmpfiles.conf").read_text(encoding="utf-8")
        lock_config = (PROFILE_ROOT / "airootfs/usr/share/linxira/live/kscreenlockerrc").read_text(encoding="utf-8")
        power_config = (PROFILE_ROOT / "airootfs/usr/share/linxira/live/powermanagementprofilesrc").read_text(encoding="utf-8")
        self.assertIn("/home/installer/.config/kscreenlockerrc", tmpfiles)
        self.assertIn("/home/installer/.config/powermanagementprofilesrc", tmpfiles)
        self.assertIn("Autolock=false", lock_config)
        self.assertIn("LockOnResume=false", lock_config)
        self.assertIn("noScreenManagement=true", power_config)
        self.assertIn("noSuspend=true", power_config)
        self.assertIn("lockBeforeTurnOff=0", power_config)

    def test_offline_repository_uses_a_build_scoped_reusable_cache(self):
        script = BUILD_SCRIPT.read_text(encoding="utf-8")
        self.assertIn('package_cache="${build_parent}/.linxira-package-cache"', script)
        self.assertNotIn("LINXIRA_PACKAGE_CACHE", script)

    def test_failed_session_does_not_autologin_forever(self):
        config = SDDM_CONFIG.read_text(encoding="utf-8")
        self.assertIn("Relogin=false", config)
        self.assertNotIn("Relogin=true", config)

    def test_kickoff_uses_the_linxira_launcher_mark(self):
        applets = (
            PROFILE_ROOT
            / "airootfs/etc/skel/.config/plasma-org.kde.plasma.desktop-appletsrc"
        ).read_text(encoding="utf-8")
        self.assertIn("icon=linxira-launcher-dark", applets)

    def test_each_desktop_owns_its_login_manager(self):
        # Live ISO stays on SDDM/Plasma; the installed target picks the login
        # manager from the selected desktop inside linxirasession.
        links = (PROFILE_ROOT / "profile-symlinks.list").read_text(encoding="utf-8")
        self.assertIn(
            "airootfs/etc/systemd/system/display-manager.service|/usr/lib/systemd/system/sddm.service",
            links,
        )
        self.assertNotIn("gdm.service", links)
        settings = (
            PROFILE_ROOT / "airootfs/etc/calamares/settings.conf"
        ).read_text(encoding="utf-8")
        self.assertNotIn("displaymanager", settings)
        events = (
            PROFILE_ROOT
            / "airootfs/usr/lib/calamares/modules/linxirasession/main.py"
        ).read_text(encoding="utf-8")
        self.assertIn('"desktop-plasma": "plasmalogin.service"', events)
        self.assertIn('"desktop-cosmic": "cosmic-greeter.service"', events)
        services = (
            PROFILE_ROOT / "airootfs/etc/calamares/modules/services-systemd.conf"
        ).read_text(encoding="utf-8")
        self.assertNotIn("sddm.service", services)

    def test_gnome_wallpaper_defaults_have_an_explicit_tested_deferral(self):
        readme = (PROFILE_ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("GNOME wallpaper gsettings are intentionally deferred", readme)
        self.assertFalse(any((PROFILE_ROOT / "airootfs").rglob("*gsettings*")))

    def test_installer_failure_is_visible_and_logged(self):
        script = INSTALLER_SHELL.read_text(encoding="utf-8")
        self.assertIn("/tmp/linxira-installer.log", script)
        # 2026-09-30: 失败不再 konsole --fullscreen 抢焦点 —— 桌面通知 +
        # 自动收集/上传诊断报告, 短链放进通知(paste.rs/termbin/dpaste)
        self.assertNotIn("konsole --fullscreen", script)
        self.assertIn("notify-send", script)
        self.assertIn("logs collect", script)
        self.assertIn("logs upload", script)
        # 2026-09-28: pkexec 内先清理失败现场再 exec calamares
        self.assertIn("sh /usr/local/bin/linxira-install-cleanup 2>/dev/null || true", script)
        self.assertIn('exec "$7"', script)
        self.assertIn("lock=/tmp/linxira-installer.lock", script)
        self.assertIn("flock -n 9", script)
        self.assertIn("status == 87", script)
        self.assertNotIn("is-active polkit.service", script)
        self.assertIn("if (( status != 0 ))", script)
        # 2026-09-30: pkexec 剥离会话环境 -> Qt wayland abort(134);
        # 必须显式注入 installer 会话凭据
        self.assertIn('export XDG_RUNTIME_DIR="$1"', script)
        self.assertIn('runtime_dir=${LINXIRA_RUNTIME_DIR:-/run/user/$uid}', script)
        self.assertIn('export QT_QPA_PLATFORM="$2"', script)
        # 2026-10-26: 不再写死 wayland —— 有合成器 socket 才用 wayland, 否则回退 xcb
        self.assertIn('wayland_socket=$(ls -1 "$runtime_dir"/wayland-*', script)
        self.assertIn("display_platform=xcb", script)

    def test_installer_metadata_owns_its_maintenance_links(self):
        root = ET.parse(INSTALLER_METAINFO).getroot()
        self.assertEqual(root.findtext("id"), "org.linxira.Installer")
        self.assertEqual(
            root.find("launchable").text,
            "linxira-installer.desktop",
        )
        urls = {item.attrib.get("type"): item.text for item in root.findall("url")}
        self.assertEqual(
            urls["vcs-browser"],
            "https://github.com/Linxira-OS/linxira-iso-direct",
        )
        self.assertEqual(
            urls["bugtracker"],
            "https://github.com/Linxira-OS/linxira-iso-direct/issues",
        )

    def test_installer_branding_is_linxira_rolling_release(self):
        branding = (
            PROFILE_ROOT / "airootfs/etc/calamares/branding/linxira/branding.desc"
        ).read_text(encoding="utf-8")
        self.assertIn("version: Rolling Release", branding)
        self.assertNotIn("Direct Arch", branding)

    def test_calamares_sequence_has_valid_indentation(self):
        settings = (PROFILE_ROOT / "airootfs/etc/calamares/settings.conf").read_text(encoding="utf-8")
        self.assertIn(
            "      - keyboard\n      - partition\n      - linxirasoftware\n      - users\n      - summary",
            settings,
        )
        self.assertNotIn("       - partition", settings)
        self.assertNotIn("packagechooser@desktop", settings)
        self.assertNotIn("packagechooser@applications", settings)
        self.assertNotIn("packagechooser@components", settings)
        self.assertIn("linxirasoftware", settings)
        self.assertIn("      - users\n      - linxirasession\n", settings)
        self.assertNotIn("      - displaymanager\n", settings)

    def test_initramfs_jobs_are_ordered_and_consolefont_is_removed(self):
        settings = (PROFILE_ROOT / "airootfs/etc/calamares/settings.conf").read_text(encoding="utf-8")
        initcpiocfg = (
            PROFILE_ROOT / "airootfs/etc/calamares/modules/initcpiocfg.conf"
        ).read_text(encoding="utf-8")
        self.assertIn(
            "      - initcpiocfg\n      - linxirabranding\n      - linxiraboot\n      - initcpio",
            settings,
        )
        self.assertIn("  remove:\n    - consolefont\n", initcpiocfg)

    def test_target_manifest_excludes_live_installer_packages(self):
        target_packages = set(TARGET_PACKAGES.read_text(encoding="utf-8").splitlines())
        self.assertNotIn("calamares", target_packages)
        self.assertNotIn("archiso", target_packages)

    def test_zeta_is_desktop_only_and_bio_sdk_stays_forbidden(self):
        # 产品策略: Zeta 只随桌面安装, 通过 linxira-zeta 全家桶进入目标系统;
        # bio-sdk 不进任何默认系统。目标清单本身不应无条件包含二者。
        target_packages = set(TARGET_PACKAGES.read_text(encoding="utf-8").splitlines())
        candidate_packages = set(
            CANDIDATE_PACKAGES.read_text(encoding="utf-8").splitlines()
        )
        desktop_packages = {
            line.strip()
            for line in DESKTOP_PACKAGES.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        }
        self.assertNotIn("linxira-zeta", target_packages)
        self.assertNotIn("linxira-zeta", candidate_packages)
        self.assertNotIn("linxira-bio-sdk", target_packages)
        self.assertNotIn("linxira-bio-sdk", candidate_packages)
        self.assertEqual(
            desktop_packages,
            {"linxira-zeta", "linxira-zeta-c-bin", "linxira-zeta-ide"},
        )
        build = BUILD_SCRIPT.read_text(encoding="utf-8")
        self.assertIn("grep -E '^linxira-bio-sdk(-|$)'", build)
        self.assertIn("--zeta-package-dir DIR", build)
        self.assertIn("desktop-packages.x86_64", build)
        self.assertIn('target_packages+=("${desktop_packages[@]}")', build)
        self.assertIn('validate_zeta_packages "${zeta_packages[@]}"', build)
        target_config = (
            PROFILE_ROOT
            / "airootfs/usr/lib/calamares/modules/linxirapacstrap/main.py"
        ).read_text(encoding="utf-8")
        self.assertIn("desktopExtrasPackages", target_config)
        self.assertIn("include_zeta=bool", target_config)
        self.assertIn("[linxira-zeta]", target_config)

    def test_system_software_is_package_owned_in_live_and_target(self):
        live_packages = set(LIVE_PACKAGES.read_text(encoding="utf-8").splitlines())
        target_packages = set(TARGET_PACKAGES.read_text(encoding="utf-8").splitlines())
        artifact_contracts = {
            "catalog_package": "linxira-catalog",
            "component_manager_package": "linxira-component-manager",
            "completion_agent_package": "linxira-completion-agent",
            "components_package": "linxira-components",
            "config_hub_package": "linxira-config-hub",
            "crash_watch_package": "linxira-crash-watch",
            "gaming_manager_package": "linxira-gaming-manager",
            "hwd_detector_package": "linxira-hwd-detector",
            "hardware_driver_manager_package": "linxira-hardware-driver-manager",
            "recovery_diagnostics_package": "linxira-recovery-diagnostics",
            "hooks_package": "linxira-hooks",
            "kernel_manager_package": "linxira-kernel-manager",
            "package_center_package": "linxira-package-center",
            "update_package": "linxira-update",
            "welcome_package": "linxira-welcome",
        }
        system_packages = set(artifact_contracts.values())
        self.assertTrue(
            (system_packages - {"linxira-completion-agent", "linxira-hooks", "linxira-kernel-manager"})
            .issubset(live_packages)
        )
        self.assertTrue(system_packages.issubset(target_packages))
        build = BUILD_SCRIPT.read_text(encoding="utf-8")
        self.assertNotIn('profile_dir}/../linxira-', build)
        for variable, package in artifact_contracts.items():
            self.assertIn(
                f'validate_package_artifact "${variable}" {package}', build
            )
        for variable, version in (
            ("components_package", "0.8.3-4"),
            ("hwd_detector_package", "1.23.0-3"),
            ("hardware_driver_manager_package", "0.4.1-1"),
        ):
            self.assertIn(f'validate_package_version "${variable}" {version}', build)

    def test_initramfs_integration_covers_both_kernels(self):
        script = (
            PROFILE_ROOT / "scripts/test-initramfs-target.sh"
        ).read_text(encoding="utf-8")
        self.assertIn("base btrfs-progs linux linux-lts", script)
        self.assertIn('mkfs.btrfs -q -f "$filesystem_image"', script)
        self.assertIn('mount -o loop "$filesystem_image" "$target"', script)
        self.assertIn('test -s "$target/etc/mkinitcpio.d/linux.preset"', script)
        self.assertIn('test -s "$target/etc/mkinitcpio.d/linux-lts.preset"', script)
        self.assertIn('arch-chroot "$target" mkinitcpio -P', script)
        self.assertIn("grep -q '^==> ERROR:'", script)
        self.assertIn('test -s "$target/boot/initramfs-linux.img"', script)
        self.assertIn('test -s "$target/boot/initramfs-linux-lts.img"', script)

    def test_target_validator_rejects_live_only_paths(self):
        validator = (
            PROFILE_ROOT
            / "airootfs/usr/lib/calamares/modules/linxiravalidate/main.py"
        ).read_text(encoding="utf-8")
        for path in (
            "/etc/calamares",
            "/etc/sddm.conf.d/10-linxira-live.conf",
            "/etc/polkit-1/rules.d/49-linxira-installer.rules",
            "/usr/local/bin/linxira-installer-shell",
            "/usr/local/bin/linxira-live-session",
        ):
            self.assertIn(path, validator)

        self.assertIn("/boot/initramfs-linux.img", validator)
        self.assertIn("/boot/initramfs-linux-lts.img", validator)
        self.assertIn("crc32c(?:-|_)intel", validator)


if __name__ == "__main__":
    unittest.main()
