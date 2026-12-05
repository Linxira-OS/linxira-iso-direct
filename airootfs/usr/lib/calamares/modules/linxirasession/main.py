#!/usr/bin/env python3

import json
import os
import subprocess
from pathlib import Path

import libcalamares


DESKTOP_SESSIONS = {
    # 2026-09-21 修复: Arch cosmic-session 包的会话文件是 cosmic.desktop
    # (wayland-sessions 下无 cosmic-session.desktop, 安装曾因此失败)
    "desktop-cosmic": "cosmic.desktop",
    "desktop-plasma": "plasma.desktop",
}

# Each desktop owns its login screen.  Mixing SDDM with cosmic-greeter makes
# two different login UIs race for tty1; keep the pairing explicit.
DESKTOP_DISPLAY_MANAGERS = {
    "desktop-plasma": "plasmalogin.service",
    "desktop-cosmic": "cosmic-greeter.service",
}

# 2026-09-21: 服务器两种模式无桌面/显示管理器 —— 跳过登录管理器配置
SERVER_DESKTOPS = {"desktop-server", "desktop-server-minimal"}


def pretty_name():
    return "Configure the desktop login and session"


def _reject_duplicate_keys(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate JSON key: " + key)
        value[key] = item
    return value


def _selected_desktop(root):
    receipt_path = Path(root) / "var/lib/linxira/installer-selection.json"
    receipt = json.loads(
        receipt_path.read_text(encoding="utf-8"),
        object_pairs_hook=_reject_duplicate_keys,
    )
    selection = receipt.get("selectionDocument")
    if (
        receipt.get("schemaVersion") != "org.linxira.installer.selection-receipt.v1"
        or receipt.get("status") != "installed"
        or not isinstance(selection, dict)
        or selection.get("schemaVersion") != "org.linxira.component-selection.v1"
        or selection.get("catalogSha256") != receipt.get("catalogSha256")
        or selection.get("catalogRelease") != receipt.get("catalogRelease")
        or selection.get("selectedLeafIds") != receipt.get("selectedLeafIds")
        or selection.get("selectedBundleIds") != receipt.get("selectedBundleIds")
    ):
        raise ValueError("installer receipt provenance is missing or inconsistent")
    selected = set(selection["selectedLeafIds"]) & (
        set(DESKTOP_SESSIONS) | SERVER_DESKTOPS
    )
    if len(selected) != 1:
        raise ValueError("installer receipt must select exactly one desktop")
    return selected.pop()


def _selected_session(root):
    return DESKTOP_SESSIONS.get(_selected_desktop(root))


def _unit_path(root, unit):
    return Path(root) / "usr/lib/systemd/system" / unit


def _systemctl(root, action, unit):
    """Run systemctl in the target when the unit is present."""
    if not _unit_path(root, unit).is_file():
        return False
    try:
        libcalamares.utils.target_env_call(["systemctl", action, unit])
    except (OSError, subprocess.CalledProcessError) as error:
        raise ValueError(f"systemctl {action} {unit} failed: {error}") from error
    return True


def _link_display_manager(root, unit):
    if not _unit_path(root, unit).is_file():
        raise ValueError("display manager unit is missing: " + unit)
    link = Path(root) / "etc/systemd/system/display-manager.service"
    link.parent.mkdir(parents=True, exist_ok=True)
    if link.is_symlink() or link.exists():
        link.unlink()
    os.symlink("/usr/lib/systemd/system/" + unit, link)


def _remove_display_manager(root):
    link = Path(root) / "etc/systemd/system/display-manager.service"
    if link.is_symlink() or link.exists():
        link.unlink()


def _require_session_file(root, session):
    if session not in set(DESKTOP_SESSIONS.values()):
        raise ValueError("unsupported desktop session")
    session_path = Path(root) / "usr/share/wayland-sessions" / session
    if not session_path.is_file():
        raise ValueError("selected session file is missing: " + session)


def _autologin_user():
    """Return the Calamares autologin user, or None when the checkbox is off."""
    value = libcalamares.globalstorage.value("autoLoginUser")
    return value if isinstance(value, str) and value else None


def _configure_plasma_autologin(root, username):
    # Plasma Login Manager reads drop-ins from /etc/plasmalogin.conf.d/.
    config = Path(root) / "etc/plasmalogin.conf.d/10-linxira-autologin.conf"
    if not username:
        config.unlink(missing_ok=True)
        return
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(
        "[Autologin]\n"
        f"User={username}\n"
        "Session=plasma.desktop\n",
        encoding="utf-8",
    )


def _strip_toml_section(text, section):
    lines = []
    skipping = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            skipping = stripped == section
            if skipping:
                continue
        if not skipping:
            lines.append(line)
    return "\n".join(lines).rstrip()


def _configure_cosmic_autologin(root, username):
    # greetd runs the initial session before starting the greeter; this is the
    # supported autologin path for cosmic-greeter.
    config = Path(root) / "etc/greetd/cosmic-greeter.toml"
    if not config.is_file():
        if username:
            raise ValueError("cosmic-greeter configuration is missing")
        return
    text = _strip_toml_section(config.read_text(encoding="utf-8"), "[initial_session]")
    if username:
        if not (Path(root) / "usr/bin/start-cosmic").is_file():
            raise ValueError("cosmic session launcher is missing")
        text += (
            "\n\n[initial_session]\n"
            'command = "/usr/bin/start-cosmic"\n'
            f"user = {json.dumps(username)}\n"
        )
    config.write_text(text + "\n", encoding="utf-8")


def _configure_plasma(root, session, autologin_user=None):
    _require_session_file(root, session)
    _systemctl(root, "unmask", "plasmalogin.service")
    _systemctl(root, "enable", "plasmalogin.service")
    _systemctl(root, "mask", "sddm.service")
    _systemctl(root, "mask", "greetd.service")
    _systemctl(root, "mask", "cosmic-greeter.service")
    _link_display_manager(root, "plasmalogin.service")
    _configure_plasma_autologin(root, autologin_user)


def _configure_cosmic(root, session, autologin_user=None):
    _require_session_file(root, session)
    if not _unit_path(root, "cosmic-greeter.service").is_file():
        raise ValueError("cosmic-greeter.service is missing")
    if not _unit_path(root, "cosmic-greeter-daemon.service").is_file():
        raise ValueError("cosmic-greeter-daemon.service is missing")
    _systemctl(root, "mask", "sddm.service")
    _systemctl(root, "mask", "greetd.service")
    _systemctl(root, "enable", "cosmic-greeter-daemon.service")
    _link_display_manager(root, "cosmic-greeter.service")
    _configure_cosmic_autologin(root, autologin_user)


def _configure_server(root):
    _systemctl(root, "mask", "sddm.service")
    _systemctl(root, "mask", "greetd.service")
    _systemctl(root, "mask", "cosmic-greeter.service")
    _remove_display_manager(root)


def run():
    root = libcalamares.globalstorage.value("rootMountPoint")
    if not root or not os.path.ismount(root):
        return "Target is not mounted", "The target root mount is unavailable."
    try:
        desktop = _selected_desktop(root)
        session = DESKTOP_SESSIONS.get(desktop)
        autologin_user = _autologin_user()
        if desktop == "desktop-plasma":
            _configure_plasma(root, session, autologin_user)
        elif desktop == "desktop-cosmic":
            _configure_cosmic(root, session, autologin_user)
        else:
            _configure_server(root)
    except (
        OSError,
        TypeError,
        ValueError,
        json.JSONDecodeError,
        subprocess.CalledProcessError,
    ) as error:
        return "Desktop login and session could not be configured", str(error)
    libcalamares.job.setprogress(1.0)
    return None
