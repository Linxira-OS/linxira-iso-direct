from pathlib import Path
import re
import unittest


ROOT = Path(__file__).parents[1]
LAUNCHER = ROOT / "airootfs/usr/local/bin/linxira-installer-shell"
CLEANUP = ROOT / "airootfs/usr/local/bin/linxira-install-cleanup"
SETTINGS = ROOT / "airootfs/etc/calamares/settings.conf"
SHELLCONF = ROOT / "airootfs/etc/calamares/modules/shellprocess_linxira-cleanup.conf"
PARTITION = ROOT / "airootfs/etc/calamares/modules/partition.conf"


class InstallRetryCleanupTests(unittest.TestCase):
    """2026-09-28 用户实测: 安装失败一次后, 分区页整体不可操作, 无法进入下一步。

    根因: 失败后 Calamares 不执行收尾 umount, 同一 live 会话重试时目标分区
    仍挂载, 分区页看到全部 busy → 无任何可用操作。修复: 安装器启动时
    (任何页面渲染之前)清理现场 + exec 序列兜底 + 擦盘预选。
    """

    def test_launcher_cleans_before_calamares_starts(self):
        script = LAUNCHER.read_text(encoding="utf-8")
        cleanup_at = script.index("linxira-install-cleanup")
        calamares_at = script.index('exec "$7"')
        self.assertLess(cleanup_at, calamares_at)
        # 同一次 pkexec 内先清理后 exec, 不产生额外授权弹窗
        self.assertIn('exec "$7"', script)
        # 清理失败不阻断安装
        self.assertIn("sh /usr/local/bin/linxira-install-cleanup 2>/dev/null || true", script)

    def test_cleanup_script_clears_stale_mounts_and_never_fails(self):
        script = CLEANUP.read_text(encoding="utf-8")
        self.assertIn("/tmp/calamares-root-", script)
        self.assertIn("/target", script)
        self.assertIn("umount -R", script)
        self.assertIn("swapoff -a", script)
        self.assertIn("vgchange -an", script)
        self.assertIn("crypto_LUKS", script)
        self.assertTrue(script.rstrip().endswith("exit 0"))

    def test_cleanup_module_runs_before_partition_job(self):
        settings = SETTINGS.read_text(encoding="utf-8")
        exec_at = settings.index("  - exec:")
        self.assertLess(settings.index("shellprocess@linxira-cleanup", exec_at),
                        re.search(r"^\s*- partition$", settings[exec_at:], re.MULTILINE).start() + exec_at)
        conf = SHELLCONF.read_text(encoding="utf-8")
        # 2026-09-29 教训: shellprocess 接口的键是 script/dontChroot ——
        # module.desc 风格的 type/name/interface/command/chroot 会让模块
        # 加载即抛异常, calamares 启动直接 SIGABRT(134)。
        self.assertIn("dontChroot: true", conf)
        self.assertIn("    - command: \"-/usr/local/bin/linxira-install-cleanup\"", conf)
        self.assertNotIn("interface: shellprocess", conf)
        self.assertNotIn("chroot:", conf)

    def test_partition_page_defaults_to_alongside(self):
        # 2026-10-26: 134 真因是 pkexec 剥离环境后 wayland socket 名不匹配,
        # 与预选无关(已在 VM 复现)。默认改预选「与 Windows 共存」, 避免小白
        # 闭眼选到第一项「擦除磁盘」把 Windows 抹掉; 无其他系统时 Calamares 回落。
        conf = PARTITION.read_text(encoding="utf-8")
        self.assertIn("initialPartitioningChoice: alongside", conf)
        self.assertIn("allowManualPartitioning: true", conf)
        # MBR machines must keep the alongside/replace/manual paths. A single
        # required gpt makes Calamares hide all of them and leave only erase.
        self.assertIn("requiredPartitionTableType: [ gpt, msdos ]", conf)
        self.assertNotIn("requiredPartitionTableType: gpt", conf)
        self.assertNotIn("defaultPartitionTableType:", conf)
        self.assertIn("drawNestedPartitions: true", conf)
        self.assertIn("alwaysShowPartitionLabels: true", conf)
        # Manual root must stay btrfs; the validator and snapshot stack assume
        # @/@home/... subvolumes. Non-root data partitions may still be ext4.
        self.assertRegex(
            conf,
            r'directoryFilesystemRestrictions:\s*\n\s*-\s*directory:\s*"/"\s*\n\s*allowedFilesystemTypes:\s*\[\s*btrfs\s*\]',
        )

    def test_cleanup_script_is_executable_in_the_iso(self):
        # 2026-09-29 实测: 漏登记 file_permissions → 脚本 644 → pkexec 报
        # Permission denied, 清场静默失效。执行位唯一来源是 profiledef.sh。
        profile = (ROOT / "profiledef.sh").read_text(encoding="utf-8")
        self.assertIn('["/usr/local/bin/linxira-install-cleanup"]="0:0:755"', profile)
        self.assertIn('["/usr/local/bin/linxira-install-log-export"]="0:0:755"', profile)
        launcher = LAUNCHER.read_text(encoding="utf-8")
        self.assertIn("sh /usr/local/bin/linxira-install-cleanup", launcher)


if __name__ == "__main__":
    unittest.main()
