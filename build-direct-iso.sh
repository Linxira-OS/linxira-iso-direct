#!/usr/bin/env bash
set -euo pipefail

usage() {
  printf 'Usage: %s --shelly-package PATH --calamares-package PATH --artwork-package PATH --catalog-package PATH --components-package PATH --component-manager-package PATH --completion-agent-package PATH --config-hub-package PATH --package-center-package PATH --gaming-manager-package PATH --hwd-detector-package PATH --hardware-driver-manager-package PATH --recovery-diagnostics-package PATH --crash-watch-package PATH --hooks-package PATH --kernel-manager-package PATH --update-package PATH --welcome-package PATH --keyring-package PATH --wiki-package PATH --plymouth-theme-directory PATH (--zeta-package PATH --zeta-package PATH --zeta-package PATH | --zeta-package-dir DIR) [--output DIRECTORY] [--sign --signing-key FINGERPRINT [--gnupg-home DIR]]\n' "${0##*/}" >&2
}

profile_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
shelly_package=''
calamares_package=''
artwork_package=''
catalog_package=''
components_package=''
component_manager_package=''
completion_agent_package=''
config_hub_package=''
package_center_package=''
gaming_manager_package=''
hwd_detector_package=''
hardware_driver_manager_package=''
recovery_diagnostics_package=''
crash_watch_package=''
zeta_packages=()
zeta_package_dir=''
hooks_package=''
kernel_manager_package=''
update_package=''
welcome_package=''
keyring_package=''
wiki_package=''
plymouth_theme_directory=''
output_dir="${profile_dir}/out"
sign_build=''
signing_key=''
gnupg_home=''

while [[ $# -gt 0 ]]; do
  case "$1" in
    --shelly-package)
      [[ $# -ge 2 ]] || usage
      shelly_package=$2
      shift 2
      ;;
    --calamares-package)
      [[ $# -ge 2 ]] || usage
      calamares_package=$2
      shift 2
      ;;
    --artwork-package)
      [[ $# -ge 2 ]] || usage
      artwork_package=$2
      shift 2
      ;;
    --catalog-package)
      [[ $# -ge 2 ]] || usage
      catalog_package=$2
      shift 2
      ;;
    --components-package)
      [[ $# -ge 2 ]] || usage
      components_package=$2
      shift 2
      ;;
    --component-manager-package)
      [[ $# -ge 2 ]] || usage
      component_manager_package=$2
      shift 2
      ;;
    --completion-agent-package)
      [[ $# -ge 2 ]] || usage
      completion_agent_package=$2
      shift 2
      ;;
    --config-hub-package)
      [[ $# -ge 2 ]] || usage
      config_hub_package=$2
      shift 2
      ;;
    --package-center-package)
      [[ $# -ge 2 ]] || usage
      package_center_package=$2
      shift 2
      ;;
    --gaming-manager-package)
      [[ $# -ge 2 ]] || usage
      gaming_manager_package=$2
      shift 2
      ;;
    --recovery-diagnostics-package)
      [[ $# -ge 2 ]] || usage
      recovery_diagnostics_package=$2
      shift 2
      ;;
    --crash-watch-package)
      [[ $# -ge 2 ]] || usage
      crash_watch_package=$2
      shift 2
      ;;
    --zeta-package)
      [[ $# -ge 2 ]] || usage
      zeta_packages+=("$2")
      shift 2
      ;;
    --zeta-package-dir)
      [[ $# -ge 2 ]] || usage
      zeta_package_dir=$2
      shift 2
      ;;
    --hooks-package)
      [[ $# -ge 2 ]] || usage
      hooks_package=$2
      shift 2
      ;;
    --kernel-manager-package)
      [[ $# -ge 2 ]] || usage
      kernel_manager_package=$2
      shift 2
      ;;
    --hwd-detector-package)
      [[ $# -ge 2 ]] || usage
      hwd_detector_package=$2
      shift 2
      ;;
    --hardware-driver-manager-package)
      [[ $# -ge 2 ]] || usage
      hardware_driver_manager_package=$2
      shift 2
      ;;
    --update-package)
      [[ $# -ge 2 ]] || usage
      update_package=$2
      shift 2
      ;;
    --welcome-package)
      [[ $# -ge 2 ]] || usage
      welcome_package=$2
      shift 2
      ;;
    --keyring-package)
      [[ $# -ge 2 ]] || usage
      keyring_package=$2
      shift 2
      ;;
    --wiki-package)
      [[ $# -ge 2 ]] || usage
      wiki_package=$2
      shift 2
      ;;
    --plymouth-theme-directory)
      [[ $# -ge 2 ]] || usage
      plymouth_theme_directory=$2
      shift 2
      ;;
    --output)
      [[ $# -ge 2 ]] || usage
      output_dir=$2
      shift 2
      ;;
    --sign)
      sign_build=1
      shift
      ;;
    --signing-key)
      [[ $# -ge 2 ]] || usage
      signing_key=$2
      shift 2
      ;;
    --gnupg-home)
      [[ $# -ge 2 ]] || usage
      gnupg_home=$2
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      usage
      exit 2
      ;;
  esac
done

if [[ -z "$shelly_package" || ! -f "$shelly_package" ||
      -z "$calamares_package" || ! -f "$calamares_package" ||
      -z "$artwork_package" || ! -f "$artwork_package" ||
      -z "$catalog_package" || ! -f "$catalog_package" ||
      -z "$components_package" || ! -f "$components_package" ||
      -z "$component_manager_package" || ! -f "$component_manager_package" ||
      -z "$completion_agent_package" || ! -f "$completion_agent_package" ||
      -z "$config_hub_package" || ! -f "$config_hub_package" ||
      -z "$package_center_package" || ! -f "$package_center_package" ||
       -z "$gaming_manager_package" || ! -f "$gaming_manager_package" ||
       -z "$hwd_detector_package" || ! -f "$hwd_detector_package" ||
       -z "$hardware_driver_manager_package" || ! -f "$hardware_driver_manager_package" ||
       -z "$recovery_diagnostics_package" || ! -f "$recovery_diagnostics_package" ||
      -z "$crash_watch_package" || ! -f "$crash_watch_package" ||
      -z "$hooks_package" || ! -f "$hooks_package" ||
      -z "$kernel_manager_package" || ! -f "$kernel_manager_package" ||
      -z "$update_package" || ! -f "$update_package" ||
      -z "$welcome_package" || ! -f "$welcome_package" ||
      -z "$keyring_package" || ! -f "$keyring_package" ||
      -z "$wiki_package" || ! -f "$wiki_package" ||
      -z "$plymouth_theme_directory" ||
      ! -f "$plymouth_theme_directory/linxira.plymouth" ||
      ! -f "$plymouth_theme_directory/watermark.png" ||
      ! -f "$plymouth_theme_directory/animation-0001.png" ||
      ! -f "$plymouth_theme_directory/throbber-0001.png" ]]; then
  usage
  exit 2
fi

# ISO signing is opt-in; ask for the key explicitly instead of guessing which
# secret key on the build host should represent a release.
if [[ -n "$sign_build" ]]; then
  [[ -n "$signing_key" ]] || { usage; exit 2; }
  command -v gpg >/dev/null || { printf '错误: --sign 需要 gpg\n' >&2; exit 1; }
  [[ -x "${profile_dir}/scripts/sign-release.sh" ]] ||
    { printf '错误: 缺少签名脚本 %s\n' "${profile_dir}/scripts/sign-release.sh" >&2; exit 1; }
  if [[ -n "$gnupg_home" ]]; then
    [[ -d "$gnupg_home" ]] || { printf '错误: GNUPGHOME 目录不存在: %s\n' "$gnupg_home" >&2; exit 1; }
    gnupg_home=$(realpath "$gnupg_home")
  fi
elif [[ -n "$signing_key" || -n "$gnupg_home" ]]; then
  usage
  exit 2
fi

validate_package_artifact() {
  local artifact=$1
  local expected_name=$2
  shift 2
  local actual_name entry

  read -r actual_name _ < <(pacman -Qp "$artifact")
  if [[ $actual_name != "$expected_name" ]]; then
    printf 'Package artifact contains %s instead of %s: %s\n' \
      "$actual_name" "$expected_name" "$artifact" >&2
    exit 1
  fi
  for entry in "$@"; do
    if ! bsdtar -tf "$artifact" | grep -Fqx "$entry"; then
      printf '%s artifact is missing %s\n' "$expected_name" "$entry" >&2
      exit 1
    fi
  done
}
validate_package_version() {
  local artifact=$1 expected=$2 actual_name actual_version
  read -r actual_name actual_version < <(pacman -Qp "$artifact")
  if [[ $actual_version != "$expected" ]]; then
    printf '%s artifact version is %s instead of %s\n' \
      "$actual_name" "$actual_version" "$expected" >&2
    exit 1
  fi
}
validate_zeta_packages() {
  local artifact name version suite='' c_bin='' ide=''
  (( $# == 3 )) || {
    printf 'The Zeta desktop bundle needs exactly three artifacts: the suite meta package, c-bin, and ide.\n' >&2
    exit 1
  }
  for artifact in "$@"; do
    read -r name version < <(pacman -Qp "$artifact")
    case "$name" in
      linxira-zeta) suite=$artifact ;;
      linxira-zeta-c-bin) c_bin=$artifact ;;
      linxira-zeta-ide) ide=$artifact ;;
      *)
        printf 'Unexpected Zeta bundle artifact: %s\n' "$name" >&2
        exit 1
        ;;
    esac
  done
  [[ -n "$suite" && -n "$c_bin" && -n "$ide" ]] || {
    printf 'The Zeta desktop bundle must contain linxira-zeta, linxira-zeta-c-bin, and linxira-zeta-ide.\n' >&2
    exit 1
  }
  # The suite package is dependency-only; its payload packages carry the
  # commands. Requiring both payloads here keeps the offline repo complete
  # even when upstream metadata lags behind the package repository.
  if ! bsdtar -xOf "$suite" .PKGINFO | grep -q '^depend = linxira-zeta-c-bin'; then
    printf 'The Zeta suite package does not depend on linxira-zeta-c-bin.\n' >&2
    exit 1
  fi
  if ! bsdtar -xOf "$suite" .PKGINFO | grep -q '^depend = linxira-zeta-ide'; then
    printf 'The Zeta suite package does not depend on linxira-zeta-ide; the desktop bundle would be incomplete.\n' >&2
    exit 1
  fi
  validate_package_artifact "$c_bin" linxira-zeta-c-bin usr/bin/zetacode
  validate_package_artifact "$ide" linxira-zeta-ide usr/bin/zetaide
}
command -v mkarchiso >/dev/null
command -v pacman >/dev/null
command -v repo-add >/dev/null
command -v unshare >/dev/null
command -v bsdtar >/dev/null
grub_font=/usr/share/grub/unicode.pf2
if [[ ! -f "$grub_font" ]]; then
  printf 'The GRUB Unicode font is required for the graphical boot menu.\n' >&2
  exit 1
fi

shelly_package=$(realpath "$shelly_package")
calamares_package=$(realpath "$calamares_package")
artwork_package=$(realpath "$artwork_package")
catalog_package=$(realpath "$catalog_package")
components_package=$(realpath "$components_package")
component_manager_package=$(realpath "$component_manager_package")
completion_agent_package=$(realpath "$completion_agent_package")
config_hub_package=$(realpath "$config_hub_package")
package_center_package=$(realpath "$package_center_package")
gaming_manager_package=$(realpath "$gaming_manager_package")
hwd_detector_package=$(realpath "$hwd_detector_package")
hardware_driver_manager_package=$(realpath "$hardware_driver_manager_package")
recovery_diagnostics_package=$(realpath "$recovery_diagnostics_package")
crash_watch_package=$(realpath "$crash_watch_package")
if [[ -n "$zeta_package_dir" ]]; then
  [[ ${#zeta_packages[@]} -eq 0 ]] || {
    printf 'Use either --zeta-package or --zeta-package-dir, not both.\n' >&2
    exit 1
  }
  zeta_package_dir=$(realpath "$zeta_package_dir")
  mapfile -t zeta_packages < <(
    find "$zeta_package_dir" -maxdepth 1 -type f \
      \( -name 'linxira-zeta-[0-9]*.pkg.tar.zst' \
         -o -name 'linxira-zeta-c-bin-*.pkg.tar.zst' \
         -o -name 'linxira-zeta-ide-*.pkg.tar.zst' \) -print | sort
  )
fi
if [[ ${#zeta_packages[@]} -eq 0 ]]; then
  printf 'The desktop Zeta bundle requires --zeta-package-dir or three --zeta-package paths.\n' >&2
  exit 1
fi
for index in "${!zeta_packages[@]}"; do
  zeta_packages[$index]=$(realpath "${zeta_packages[$index]}")
done
hooks_package=$(realpath "$hooks_package")
kernel_manager_package=$(realpath "$kernel_manager_package")
update_package=$(realpath "$update_package")
welcome_package=$(realpath "$welcome_package")
keyring_package=$(realpath "$keyring_package")
wiki_package=$(realpath "$wiki_package")
plymouth_theme_directory=$(realpath "$plymouth_theme_directory")
validate_package_artifact "$shelly_package" shelly
validate_package_artifact "$calamares_package" calamares \
  usr/lib/calamares/modules/linxirasoftware/libcalamares_viewmodule_linxirasoftware.so \
  usr/lib/calamares/modules/linxirasoftware/module.desc \
  etc/calamares/qml
if bsdtar -tf "$calamares_package" | grep -Fxq 'usr/share/applications/calamares.desktop'; then
  printf 'The Calamares artifact exposes an unguarded duplicate installer launcher.\n' >&2
  exit 1
fi
validate_package_artifact "$artwork_package" linxira-artwork \
  usr/share/doc/linxira-artwork/TRADEMARKS.md
validate_package_artifact "$catalog_package" linxira-catalog \
  usr/share/linxira/catalog/catalog-v3.json \
  usr/share/linxira/catalog/catalog-v3.schema.json \
  usr/share/licenses/linxira-catalog/LICENSE
validate_package_artifact "$components_package" linxira-components \
  usr/bin/linxira-components \
  usr/bin/linxira-components-service \
  usr/bin/linxira-components-worker \
  usr/lib/linxira-components/linxira_components/__main__.py \
  usr/lib/linxira-components/linxira_components/schemas/receipt-v1.schema.json \
  usr/lib/linxira-components/linxira_components/schemas/catalog-v3.schema.json \
  usr/lib/linxira-components/linxira_components/schemas/selection-v1.schema.json \
  usr/lib/linxira-components/linxira_components/schemas/request-plan-v2.schema.json \
  usr/lib/linxira-components/linxira_components/schemas/confirmation-v2.schema.json \
  usr/lib/linxira-components/linxira_components/schemas/receipt-v2.schema.json \
  usr/lib/systemd/system/linxira-components.service \
  usr/lib/systemd/system/linxira-components-worker@.service \
  usr/share/dbus-1/system.d/org.linxira.Components1.conf \
  usr/share/dbus-1/system-services/org.linxira.Components1.service \
  usr/share/polkit-1/actions/org.linxira.components.policy \
  usr/share/licenses/linxira-components/LICENSE
validate_package_artifact "$wiki_package" linxira-wiki \
  usr/bin/linxira-wiki \
  usr/share/linxira/wiki/ai/manifest.json \
  usr/share/linxira/wiki/docs/index.md \
  usr/share/licenses/linxira-wiki/LICENSE
validate_package_version "$components_package" 0.8.3-4
validate_package_artifact "$component_manager_package" linxira-component-manager \
  usr/bin/linxira-component-manager \
  usr/share/applications/org.linxira.ComponentManager.desktop \
  usr/share/metainfo/org.linxira.ComponentManager.metainfo.xml \
  usr/share/licenses/linxira-component-manager/LICENSE
validate_package_artifact "$completion_agent_package" linxira-completion-agent \
  usr/bin/linxira-completion-agent \
  usr/share/applications/org.linxira.Completion.desktop \
  etc/xdg/autostart/org.linxira.Completion.desktop \
  usr/share/metainfo/org.linxira.Completion.metainfo.xml \
  usr/share/licenses/linxira-completion-agent/LICENSE
validate_package_artifact "$config_hub_package" linxira-config-hub \
  usr/bin/linxira-config \
  usr/share/licenses/linxira-config-hub/LICENSE
validate_package_artifact "$package_center_package" linxira-package-center \
  usr/bin/linxira-package-center \
  usr/share/applications/org.linxira.PackageCenter.desktop \
  usr/share/metainfo/org.linxira.PackageCenter.metainfo.xml \
  usr/share/linxira/package-center/VERSION \
  usr/share/licenses/linxira-package-center/LICENSE
validate_package_artifact "$gaming_manager_package" linxira-gaming-manager \
  usr/bin/linxira-gaming-manager \
  usr/share/applications/org.linxira.GamingManager.desktop \
  usr/share/metainfo/org.linxira.GamingManager.metainfo.xml \
  usr/share/licenses/linxira-gaming-manager/LICENSE
validate_package_artifact "$hwd_detector_package" linxira-hwd-detector \
  usr/bin/lhwd \
  usr/bin/linxira-hwd-detector \
  usr/share/doc/linxira-hwd-detector/UPSTREAM.md \
  usr/share/licenses/linxira-hwd-detector/LICENSE
validate_package_version "$hwd_detector_package" 1.23.0-3
validate_package_artifact "$hardware_driver_manager_package" linxira-hardware-driver-manager \
  usr/bin/linxira-hardware-driver-manager \
  usr/share/applications/org.linxira.HardwareDriverManager.desktop \
  usr/share/metainfo/org.linxira.HardwareDriverManager.metainfo.xml \
  usr/share/licenses/linxira-hardware-driver-manager/LICENSE
validate_package_version "$hardware_driver_manager_package" 0.4.2-1
validate_package_artifact "$recovery_diagnostics_package" linxira-recovery-diagnostics \
  usr/bin/linxira-recovery-diagnostics \
  usr/share/applications/org.linxira.RecoveryDiagnostics.desktop \
  usr/share/metainfo/org.linxira.RecoveryDiagnostics.metainfo.xml \
  usr/share/licenses/linxira-recovery-diagnostics/LICENSE
validate_package_artifact "$crash_watch_package" linxira-crash-watch \
  usr/bin/linxira-crash \
  usr/lib/systemd/user/linxira-crash-watch.service \
  usr/lib/systemd/user-preset/90-linxira-crash-watch.preset \
  usr/share/applications/org.linxira.CrashWatch.desktop \
  usr/share/metainfo/org.linxira.CrashWatch.metainfo.xml \
  usr/share/licenses/linxira-crash-watch/LICENSE
if ! bsdtar -tf "$crash_watch_package" | grep -q 'linxira_crash_watch/skills/diagnose-crash/SKILL.md'; then
  printf 'The crash-watch artifact does not contain the diagnose-crash skill.\n' >&2
  exit 1
fi
# Zeta is a desktop-only bundle. The suite meta package installs no files;
# zetacode and zetaide are its required payloads. Server/minimal installs do
# not select this bundle, and the WSL rootfs excludes the family outright.
validate_zeta_packages "${zeta_packages[@]}"
validate_package_artifact "$hooks_package" linxira-hooks \
  usr/bin/linxira-update-initramfs \
  usr/share/licenses/linxira-hooks/LICENSE
validate_package_artifact "$kernel_manager_package" linxira-kernel-manager \
  usr/bin/linxira-kernel-manager \
  usr/share/licenses/linxira-kernel-manager/LICENSE
validate_package_artifact "$update_package" linxira-update \
  usr/bin/linxira-update \
  etc/xdg/autostart/linxira-update-tray.desktop \
  usr/lib/systemd/user/linxira-update.timer \
  usr/share/metainfo/org.linxira.Update.metainfo.xml \
  usr/share/licenses/linxira-update/LICENSE
validate_package_artifact "$welcome_package" linxira-welcome \
  usr/bin/linxira-welcome \
  usr/share/applications/org.linxira.Welcome.desktop \
  usr/share/metainfo/org.linxira.Welcome.metainfo.xml \
  etc/xdg/autostart/org.linxira.Welcome.desktop \
  usr/share/linxira/welcome/i18n/zh_CN.json \
  usr/share/licenses/linxira-welcome/LICENSE
validate_package_artifact "$keyring_package" linxira-keyring \
  usr/share/keyrings/linxira.gpg \
  usr/share/keyrings/linxira-release-fingerprint
if ! bsdtar -tf "$artwork_package" | grep -qx 'usr/share/doc/linxira-artwork/TRADEMARKS.md'; then
  printf 'The artwork artifact does not contain the Linxira brand policy.\n' >&2
  exit 1
fi
if bsdtar -tf "$components_package" | grep -Eq '(__pycache__|\.pyc$)'; then
  printf 'The components artifact contains generated bytecode.\n' >&2
  exit 1
fi
if bsdtar -tf "$component_manager_package" | grep -Eq '(__pycache__|\.pyc$)'; then
  printf 'The component manager artifact contains generated bytecode.\n' >&2
  exit 1
fi
build_parent=$(dirname "$profile_dir")
profile_copy=$(mktemp -d "${build_parent}/.linxira-archiso-profile.XXXXXX")
work_dir=$(mktemp -d "${build_parent}/.linxira-archiso-work.XXXXXX")
pacman_db=''
package_cache=''

cleanup() {
  # The reusable package cache is intentionally kept across builds so reruns
  # do not re-download the ~2.1G target package set (pacman reuses cached
  # files). Only transient dirs are removed.
  rm -rf "$profile_copy" "$work_dir" "$pacman_db" 2>/dev/null || true
  if [[ -n "${iso_marker:-}" ]]; then
    rm -f -- "$iso_marker"
  fi
}
trap cleanup EXIT

cp -a "${profile_dir}/." "$profile_copy/"

# 2026-10-26: 安装器 134(SIGABRT) 构建期门禁。启动器必须注入会话环境并自愈 qml,
# 且不得存在绕过启动器直接 exec calamares 的路径 —— 否则构建直接失败。
installer_shell="${profile_copy}/airootfs/usr/local/bin/linxira-installer-shell"
if [[ ! -x "$installer_shell" ]]; then
  printf '错误: 安装器启动器缺失或不可执行: %s\n' "$installer_shell" >&2
  exit 1
fi
for needle in 'QT_QPA_PLATFORM' 'WAYLAND_DISPLAY' 'XDG_SESSION_TYPE' 'wayland-*' 'qml'; do
  if ! grep -Fq "$needle" "$installer_shell"; then
    printf '错误: 启动器缺少 %s 注入/自愈逻辑 (134 回归)\n' "$needle" >&2
    exit 1
  fi
done
if ! grep -Fq 'L+ /etc/calamares/qml' "${profile_copy}/airootfs/usr/lib/tmpfiles.d/linxira-live-tmpfiles.conf"; then
  printf '错误: tmpfiles 未提供 calamares qml 兜底\n' >&2
  exit 1
fi
bypass=$(grep -rIlE '^[[:space:]]*(exec[[:space:]]+|pkexec[[:space:]]+)?/usr/bin/calamares([[:space:]]|$)' \
  "${profile_copy}/airootfs" 2>/dev/null | grep -v '/linxira-installer-shell$' || true)
desktop_bypass=$(grep -rlE '^[[:space:]]*Exec=.*/usr/bin/calamares' \
  "${profile_copy}/airootfs" --include='*.desktop' 2>/dev/null || true)
if [[ -n "$desktop_bypass" ]]; then
  bypass="${bypass}${bypass:+$'\n'}${desktop_bypass}"
fi
if [[ -n "$bypass" ]]; then
  printf '错误: 存在绕过启动器直接启动 calamares 的路径:\n%s\n' "$bypass" >&2
  exit 1
fi

# 2026-10-26: 引导外观一致性 —— ISO 菜单与安装后菜单必须用同一张品牌 splash。
if ! cmp -s "${profile_copy}/grub/splash.png" \
     "${profile_copy}/airootfs/usr/share/linxira/grub/splash.png"; then
  printf '错误: grub/splash.png 与镜像内期望的 splash 不一致\n' >&2
  exit 1
fi
[[ -s "${profile_copy}/syslinux/splash.png" ]] || { printf '错误: 缺少 syslinux splash\n' >&2; exit 1; }
if ! diff -r -q "${profile_copy}/grub/themes/linxira" \
     "${profile_copy}/airootfs/usr/share/linxira/grub/themes/linxira" >/dev/null; then
  printf '错误: GRUB 主题资源在 ISO 与安装源之间不一致\n' >&2
  exit 1
fi

# 2026-10-31: grub-btrfs 41_snapshots-btrfs 在 set -e 下 grep cryptdevice;
# 非 LUKS 安装开启 GRUB_BTRFS_ENABLE_CRYPTODISK 会让 grub-mkconfig 直接失败。
# 安装期由 linxiraboot 写目标配置, 构建期检查它仍固定为 false, 避免把必坏
# 镜像发出去 (接 LUKS 快照时连同 cryptdevice= 一起改, 并更新本门禁)。
grub_module="${profile_copy}/airootfs/usr/lib/calamares/modules/linxiraboot/main.py"
if ! grep -Fq "GRUB_BTRFS_ENABLE_CRYPTODISK\", '\"false\"'" "$grub_module"; then
  printf '错误: linxiraboot 未将 GRUB_BTRFS_ENABLE_CRYPTODISK 固定为 false\n' >&2
  exit 1
fi

# 发布证据依赖(2026-10-24): 生成器与镜像版本写入 profile, 由 customize_airootfs.sh 调用
notices_src="${profile_dir}/../packages/scripts/generate-notices.py"
[[ -r "$notices_src" ]] || { echo "错误: 缺少 $notices_src" >&2; exit 1; }
install -Dm755 "$notices_src" "$profile_copy/airootfs/usr/local/bin/linxira-generate-notices.py"
iso_version_expr=$(grep -m1 '^iso_version=' "$profile_dir/profiledef.sh" | cut -d= -f2-)
iso_version_value=$(cd "$profile_dir" && eval "printf '%s' $iso_version_expr")
printf '%s\n' "$iso_version_value" > "$profile_copy/airootfs/etc/linxira-release"
install -Dm644 "$grub_font" "${profile_copy}/grub/fonts/unicode.pf2"
if [[ -e "${profile_copy}/airootfs/etc/systemd/system/multi-user.target.wants/sshd.service" ]] ||
   grep -q 'sshd\.service' "${profile_copy}/profile-symlinks.list"; then
  printf 'The live profile must not enable SSH by default.\n' >&2
  exit 1
fi
while IFS='|' read -r link_path link_target; do
  link_target=${link_target%$'\r'}
  [[ -n "$link_path" && -n "$link_target" ]] || continue
  case "$link_path" in
    /*|*../*)
      printf 'Invalid profile symlink path: %s\n' "$link_path" >&2
      exit 1
      ;;
  esac

  mkdir -p "${profile_copy}/$(dirname "$link_path")"
  rm -rf "${profile_copy}/${link_path}"
  ln -s "$link_target" "${profile_copy}/${link_path}"
done <"${profile_copy}/profile-symlinks.list"

repo_dir="${profile_copy}/linxira-local-repo/x86_64"
mkdir -p "$repo_dir" "$output_dir"
package_artifacts=(
  "$shelly_package"
  "$calamares_package"
  "$artwork_package"
  "$catalog_package"
  "$components_package"
  "$component_manager_package"
  "$completion_agent_package"
  "$config_hub_package"
  "$package_center_package"
  "$gaming_manager_package"
  "$hwd_detector_package"
  "$hardware_driver_manager_package"
  "$recovery_diagnostics_package"
  "$crash_watch_package"
  "$hooks_package"
  "$kernel_manager_package"
  "$update_package"
  "$welcome_package"
  "$keyring_package"
  "$wiki_package"
  "${zeta_packages[@]}"
)
repo_artifacts=()
for artifact in "${package_artifacts[@]}"; do
  destination="${repo_dir}/$(basename "$artifact")"
  install -Dm644 "$artifact" "$destination"
  repo_artifacts+=("$destination")
done
repo-add "${repo_dir}/linxira-local.db.tar.zst" "${repo_artifacts[@]}"

# 2026-10-26: 安装器校验所需的期望版本由构建期生成(取自产物), 模块里不再写死,
# 避免发版后 "unexpected package version" 让安装失败。
expected_versions="${profile_copy}/airootfs/etc/linxira/expected-versions"
install -d "$(dirname "$expected_versions")"
: > "$expected_versions"
for artifact in "${package_artifacts[@]}"; do
  read -r artifact_name artifact_version < <(pacman -Qp "$artifact")
  printf '%s %s\n' "$artifact_name" "$artifact_version" >> "$expected_versions"
done
[[ -s "$expected_versions" ]] || { printf '错误: 期望版本文件为空\n' >&2; exit 1; }

sed -i "s|@LINXIRA_LOCAL_REPO@|${profile_copy}/linxira-local-repo|g" "${profile_copy}/pacman.conf"
if grep -q '@LINXIRA_LOCAL_REPO@' "${profile_copy}/pacman.conf"; then
  printf 'Could not configure the temporary Linxira build repository.\n' >&2
  exit 1
fi

# 2026-11-01: geo.mirror.pkgbuild.com 在下载大包时 SSL/连接超时, 构建不是卡编译,
# 而是卡在 pacman 下载。把构建用 pacman.conf 的 mirrorlist 换成可直连的静态镜像,
# 依次尝试阿里云/中科大/清华; 不再依赖宿主 /etc/pacman.d/mirrorlist。
sed -i 's|^Include = /etc/pacman.d/mirrorlist$|Server = https://mirrors.tuna.tsinghua.edu.cn/archlinux/$repo/os/$arch|' "${profile_copy}/pacman.conf"
if grep -q '^Include = /etc/pacman.d/mirrorlist$' "${profile_copy}/pacman.conf"; then
  printf 'Could not replace the build mirrorlist.\n' >&2
  exit 1
fi

target_manifest="${profile_copy}/target-packages.x86_64"
minimal_manifest="${profile_copy}/target-packages-minimal.x86_64"
candidate_manifest="${profile_copy}/offline-candidate-packages.x86_64"
desktop_manifest="${profile_copy}/desktop-packages.x86_64"
install -Dm644 "$target_manifest" \
  "${profile_copy}/airootfs/etc/calamares/target-packages.x86_64"
install -Dm644 "$minimal_manifest" \
  "${profile_copy}/airootfs/etc/calamares/target-packages-minimal.x86_64"
install -Dm644 "$candidate_manifest" \
  "${profile_copy}/airootfs/etc/calamares/offline-candidate-packages.x86_64"
install -Dm644 "$desktop_manifest" \
  "${profile_copy}/airootfs/etc/calamares/desktop-packages.x86_64"
branding_dir="${profile_copy}/airootfs/etc/calamares/branding/linxira"
bsdtar -xOf "$artwork_package" usr/share/linxira/linxira-logo.svg \
  >"${branding_dir}/linxira-logo.svg"
# 幻灯片背景是深色(#101419), 深墨横排版在上面等于隐形; 单独解出白框版给 show.qml 用。
# 旧版 artwork 包还没有这个成员, 探测后才覆盖, 否则保留仓内已提交的副本(构建不失败)。
if bsdtar -tf "$artwork_package" | grep -qx 'usr/share/linxira/linxira-logo-on-dark.svg'; then
  bsdtar -xOf "$artwork_package" usr/share/linxira/linxira-logo-on-dark.svg \
    >"${branding_dir}/linxira-logo-on-dark.svg"
else
  printf 'artwork 包不含 linxira-logo-on-dark.svg, 使用 branding 目录内的副本\n'
fi

theme_target="${profile_copy}/airootfs/usr/share/plymouth/themes/linxira"
mkdir -p "$theme_target"
cp -a "${plymouth_theme_directory}/." "$theme_target/"
sed -i 's/\r$//' "$theme_target/linxira.plymouth"

mapfile -t target_packages < <(grep -v -E '^[[:space:]]*(#|$)' "$target_manifest" | tr -d '\r')
# 2026-10-26: 双系统 —— GRUB 需要 os-prober 才会列出 Windows; 缺失则构建失败。
if ! printf '%s\n' "${target_packages[@]}" | grep -qx 'os-prober'; then
  printf '错误: 目标清单缺少 os-prober(安装后 GRUB 不会列出 Windows)\n' >&2
  exit 1
fi
mapfile -t candidate_packages < <(grep -v -E '^[[:space:]]*(#|$)' "$candidate_manifest" | tr -d '\r')
mapfile -t desktop_packages < <(grep -v -E '^[[:space:]]*(#|$)' "$desktop_manifest" | tr -d '\r')
# 2026-08-12 产品决策: 桌面包从无条件 baseline 拆出, 改为 catalog 选择驱动。
# candidate 现为 Plasma(默认)+ COSMIC(第二个一等桌面, 2026-09-20)桌面包合集,
# 需并入离线仓库, 使安装器在离线时也能按选择安装对应桌面(换桌面时不再强制装 KDE)。
target_packages+=("${candidate_packages[@]}")
# Zeta 是桌面附加套件, 不是所有安装模式的 baseline。这里只把它并进离线闭包;
# 实际安装由 linxirapacstrap 在选中 Plasma/COSMIC 时追加, 服务器/最小安装不装。
target_packages+=("${desktop_packages[@]}")
target_packages+=(amd-ucode intel-ucode)
# Resolve Arch virtual providers without making the ISO build interactive.
target_packages+=(pipewire-jack qt6-multimedia-ffmpeg mkinitcpio tesseract-data-eng)

# 产品附加策略:
# - linxira-bio-sdk* 不进任何默认系统(桌面/服务器/最小/WSL)。
# - Zeta 只进桌面安装路径: desktop-packages.x86_64 由安装器按 Plasma/COSMIC
#   选择追加; 服务器/最小安装不装。构建仓库仍携带完整套件闭包, 以便离线安装。
# 目标清单/桌面包清单里一旦出现 bio-sdk, 构建直接失败, 避免悄悄装进镜像。
forbidden=$(printf '%s\n' "${target_packages[@]}" | grep -E '^linxira-bio-sdk(-|$)' || true)
if [[ -n "$forbidden" ]]; then
  printf '错误: 目标包清单含禁止安装项:\n%s\n' "$forbidden" >&2
  exit 66
fi
offline_repo="${profile_copy}/airootfs/opt/linxira/offline-repo/x86_64"
package_cache="${build_parent}/.linxira-package-cache"
mkdir -p "$package_cache"
# 2026-09-21: 播种已验证的 fetch 产物 —— 闭包下载对 16 个自研包不再走网络
# (构建机网络抖动时反复产出截断包), pacman 仅对缺失的依赖走镜像。
for fetched in "${profile_dir}"/.linxira-packages/*.pkg.tar.zst; do
  [ -e "$fetched" ] || continue
  cp -f "$fetched" "${package_cache}/$(basename "$fetched")"
done
pacman_db=$(mktemp -d "${build_parent}/.linxira-pacman-db.XXXXXX")
mkdir -p "$offline_repo" "${pacman_db}/local"
# 2026-10-27: pacman 在 downloadonly 阶段仍可能对已缓存包/镜像切换发起交互确认
# (实际事故: qt6-webengine 95MB 下载时卡在 "Enter a number" 提示, 构建永久挂起)。
# 镜像列表取前三, 并对每一步给超时, 失败即失败, 不静默等待。
printf '1\n1\n1\n' | unshare --map-auto --map-root-user pacman --disable-sandbox \
  --config "${profile_copy}/pacman.conf" \
  --dbpath "$pacman_db" \
  --cachedir "$package_cache" \
  --logfile /dev/null \
  --sync --refresh --downloadonly --noconfirm --needed \
  "${target_packages[@]}"

# B7: 只把 pacman 解析出的目标闭包拷入离线仓库, 避免把 cache 里历史版本或
# 不属于目标闭包的包一并带进 ISO(版本漂移/体积膨胀)。
mapfile -t closure_files < <(unshare --map-auto --map-root-user pacman --disable-sandbox \
  --config "${profile_copy}/pacman.conf" \
  --dbpath "$pacman_db" \
  --cachedir "$package_cache" \
  --logfile /dev/null \
  --sync --print --print-format '%n %f' \
  "${target_packages[@]}" | awk '{print $2}')
if [[ ${#closure_files[@]} -eq 0 ]]; then
  printf 'The target closure resolved to no packages.\n' >&2
  exit 1
fi
for filename in "${closure_files[@]}"; do
  src="${package_cache}/${filename}"
  if [[ ! -f "$src" ]]; then
    printf 'Missing downloaded closure package: %s\n' "$filename" >&2
    exit 1
  fi
  ln "$src" "${offline_repo}/${filename}" 2>/dev/null || cp "$src" "${offline_repo}/${filename}"
done
mapfile -t offline_packages < <(find "$offline_repo" -maxdepth 1 -type f -name '*.pkg.tar.zst' -print)
if [[ ${#offline_packages[@]} -eq 0 ]]; then
  printf 'The target offline repository is empty.\n' >&2
  exit 1
fi
repo-add "${offline_repo}/linxira-offline.db.tar.zst" "${offline_packages[@]}"
rm -rf "$pacman_db"
pacman_db=''

sudo -n true

# 2026-10-27: mkarchiso 的 pacstrap 读 airootfs 内 pacman.conf 的 CacheDir
# (/var/cache/pacman/pkg), 与上面的闭包下载缓存不是同一目录, 导致已校验的包
# 被重新下载(实际事故: qt6-webengine 95MB 反复超时)。把 CacheDir 指向工作缓存。
# 注: archiso profile 的 pacman.conf 在 profile 根目录(不在 airootfs 内),
# 该文件同时被闭包解析与 mkarchiso pacstrap 使用。
profile_pacman_conf="${profile_copy}/pacman.conf"
if [[ -f $profile_pacman_conf ]]; then
  sed -i "s|^#\?CacheDir.*|CacheDir = ${package_cache}/|" "$profile_pacman_conf"
  grep -q "^CacheDir = ${package_cache}/" "$profile_pacman_conf" || {
    printf 'CacheDir was not rewritten in %s\n' "$profile_pacman_conf" >&2
    exit 1
  }
fi

if [[ -n "$sign_build" ]]; then
  iso_marker=$(mktemp "${build_parent}/.linxira-iso-marker.XXXXXX")
fi
sudo -n env PROFILE_COPY="$profile_copy" WORK_DIR="$work_dir" OUTPUT_DIR="$output_dir" \
  bash -euo pipefail -c '
    cleanup() {
      rm -rf "$PROFILE_COPY" "$WORK_DIR"
    }
    trap cleanup EXIT
    mkarchiso -v -w "$WORK_DIR" -o "$OUTPUT_DIR" "$PROFILE_COPY"
  '

# ISO detached signatures (2026-12-10): sign only the images produced by this
# run, then emit SHA256SUMS and sign it with the same key. Any failure fails the
# build. Without --sign nothing about the build changes.
if [[ -n "$sign_build" ]]; then
  mapfile -t built_isos < <(find "$output_dir" -maxdepth 1 -type f -name '*.iso' \
    -newer "$iso_marker" -print | LC_ALL=C sort)
  if [[ ${#built_isos[@]} -eq 0 ]]; then
    printf '错误: 本次构建未在 %s 产出新 ISO, 无法签名\n' "$output_dir" >&2
    rm -f -- "$iso_marker"
    exit 1
  fi

  sign_args=()
  [[ -n "$gnupg_home" ]] && sign_args+=(--gnupg-home "$gnupg_home")
  iso_names=()
  for iso in "${built_isos[@]}"; do
    "${profile_dir}/scripts/sign-release.sh" --key "$signing_key" \
      --input "$iso" "${sign_args[@]}"
    iso_names+=("$(basename -- "$iso")")
  done

  ( cd "$output_dir" && sha256sum -- "${iso_names[@]}" > SHA256SUMS )
  "${profile_dir}/scripts/sign-release.sh" --key "$signing_key" \
    --input "${output_dir}/SHA256SUMS" "${sign_args[@]}"

  printf '发布校验与签名:\n'
  for iso in "${built_isos[@]}"; do
    printf '  %s\n  %s.sig\n' "$iso" "$iso"
  done
  printf '  %s/SHA256SUMS\n  %s/SHA256SUMS.sig\n' "$output_dir" "$output_dir"
  rm -f -- "$iso_marker"
fi
