#!/usr/bin/env bash
# Fetch the Linxira self-built package closure from the official [linxira]
# repository so build-direct-iso.sh can be run reproducibly from released
# artifacts instead of locally built .pkg.tar.zst files.
#
# The local-path interface of build-direct-iso.sh is retained: this script is
# the "pull from the official repo" path. Local artifacts remain acceptable
# only for third-party packages that were cached locally; self-built Linxira
# packages should come from this official repository.
set -euo pipefail

usage() {
  printf 'Usage: %s [--repo URL] [--arch x86_64] [--output DIR] [--help] [PKG...]\n' "${0##*/}" >&2
  printf 'Fetches the Linxira self-built packages needed by build-direct-iso.sh.\n' >&2
  printf 'Default packages cover the full build-direct-iso.sh artifact set.\n' >&2
}

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
profile_dir=$(cd -- "$script_dir/.." && pwd)
repo_url=${LINXIRA_REPO_URL:-https://linxira-os.github.io/linxira-packages}
arch=${LINXIRA_ARCH:-x86_64}
# 附加仓: Zeta 套件(体量超过主仓单文件上限, 独立索引; 段名 linxira-zeta)
# 首选与主仓同域的 Pages(国内可达), Release 作为回退。
zeta_repo_url=${LINXIRA_ZETA_REPO_URL:-https://linxira-os.github.io/packages/zeta/$arch}
zeta_repo_fallback=${LINXIRA_ZETA_REPO_FALLBACK:-https://github.com/Linxira-OS/packages/releases/download/zeta-repo}
output_dir="${profile_dir}/.linxira-packages"

default_packages=(
  shelly
  calamares
  linxira-artwork
  linxira-catalog
  linxira-components
  linxira-component-manager
  linxira-completion-agent
  linxira-config-hub
  linxira-package-center
  linxira-gaming-manager
  linxira-hwd-detector
  linxira-hardware-driver-manager
  linxira-recovery-diagnostics
  linxira-crash-watch
  linxira-hooks
  linxira-kernel-manager
  linxira-update
  linxira-welcome
  linxira-wiki
  linxira-keyring
  # Desktop-only Zeta bundle. Server/minimal installs do not select it, and
  # the WSL rootfs forbids the whole linxira-zeta* family.
  linxira-zeta
  linxira-zeta-c-bin
  linxira-zeta-ide
)

packages=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --repo)
      [[ $# -ge 2 ]] || { usage; exit 2; }
      repo_url=$2
      shift 2
      ;;
    --arch)
      [[ $# -ge 2 ]] || { usage; exit 2; }
      arch=$2
      shift 2
      ;;
    --output)
      [[ $# -ge 2 ]] || { usage; exit 2; }
      output_dir=$2
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      packages+=("$1")
      shift
      ;;
  esac
done
if [[ ${#packages[@]} -eq 0 ]]; then
  packages=("${default_packages[@]}")
fi

command -v bsdtar >/dev/null || { printf 'bsdtar is required.\n' >&2; exit 1; }

repo=${repo_url%/}
db_url="${repo}/${arch}/linxira.db.tar.zst"
mkdir -p "$output_dir"

tmpdir=$(mktemp -d "${profile_dir}/.linxira-fetch.XXXXXX")
cleanup() {
  rm -rf "$tmpdir" 2>/dev/null || true
}
trap cleanup EXIT

printf 'Downloading %s ...\n' "$db_url" >&2
curl -fsSL "$db_url" -o "$tmpdir/linxira.db.tar.zst"
bsdtar -xf "$tmpdir/linxira.db.tar.zst" -C "$tmpdir"

declare -A available available_csize available_sha256 available_base

parse_db() { # <解包目录> <下载基地址>
  local dir=$1 base=$2 desc pkgname filename csize sha256
  for desc in "$dir"/*/desc; do
    [[ -f "$desc" ]] || continue
    pkgname=$(awk '/^%NAME%$/{getline; print; exit}' "$desc")
    filename=$(awk '/^%FILENAME%$/{getline; print; exit}' "$desc")
    csize=$(awk '/^%CSIZE%$/{getline; print; exit}' "$desc")
    sha256=$(awk '/^%SHA256SUM%$/{getline; print; exit}' "$desc")
    [[ -n "$pkgname" && -n "$filename" ]] || continue
    available[$pkgname]=$filename
    available_csize[$pkgname]=$csize
    available_sha256[$pkgname]=$sha256
    available_base[$pkgname]=$base
  done
}

parse_db "$tmpdir" "${repo}/${arch}"

# 附加仓索引(缺省不致命): 只有显式请求 Zeta 包时才拉取。
needs_zeta=0
for pkg in "${packages[@]}"; do
  [[ "$pkg" == linxira-zeta* ]] && needs_zeta=1
done
if (( needs_zeta )); then
  zeta_db_ok=0
  for base in "$zeta_repo_url" "$zeta_repo_fallback"; do
    printf 'Downloading %s ...\n' "${base%/}/linxira-zeta.db.tar.zst" >&2
    if curl -fsSL "${base%/}/linxira-zeta.db.tar.zst" -o "$tmpdir/zeta.db.tar.zst" 2>/dev/null; then
      zeta_repo_url=$base
      zeta_db_ok=1
      break
    fi
  done
  if (( zeta_db_ok )); then
    mkdir -p "$tmpdir/zeta-db"
    if bsdtar -xf "$tmpdir/zeta.db.tar.zst" -C "$tmpdir/zeta-db" 2>/dev/null; then
      parse_db "$tmpdir/zeta-db" "${zeta_repo_url%/}"
    fi
  fi
fi

missing=()
for pkg in "${packages[@]}"; do
  filename=${available[$pkg]:-}
  if [[ -z "$filename" ]]; then
    missing+=("$pkg")
    continue
  fi
  url="${available_base[$pkg]}/${filename}"
  expected_size=${available_csize[$pkg]:-0}
  expected_sha=${available_sha256[$pkg]:-}
  # 2026-09-21: 镜像网络抖动会产出静默截断包, 逐包校验大小与 sha256, 重试三次。
  ok=0
  for attempt in 1 2 3; do
    printf 'Fetching %s -> %s (attempt %d)\n' "$pkg" "$filename" "$attempt" >&2
    curl -fsSL --retry 2 --retry-delay 2 "$url" -o "${output_dir}/${filename}.part" && \
      [[ "$(stat -c %s "${output_dir}/${filename}.part" 2>/dev/null)" == "$expected_size" ]] && \
      [[ "$(sha256sum "${output_dir}/${filename}.part" 2>/dev/null | awk '{print $1}')" == "$expected_sha" ]] && {
        mv -f "${output_dir}/${filename}.part" "${output_dir}/${filename}"
        ok=1
        break
      }
    rm -f "${output_dir}/${filename}.part"
    sleep 2
  done
  if [[ $ok -ne 1 ]]; then
    missing+=("$pkg (download failed checksum verification)")
  fi
done

if [[ ${#missing[@]} -gt 0 ]]; then
  printf 'The official [linxira] repository does not provide: %s\n' "${missing[*]}" >&2
  printf 'These packages are not yet released; build them locally and pass the paths to build-direct-iso.sh.\n' >&2
  exit 1
fi

printf 'Fetched %d package(s) into %s\n' "${#packages[@]}" "$output_dir" >&2