#!/usr/bin/env bash
# Create a detached PGP signature for a release artifact and immediately verify
# it against the expected key fingerprint. The private key never enters this
# repository: callers supply it through their own keyring (or --gnupg-home).
#
# See linxira-os/docs/RELEASE_STANDARD.md §5 and ADR 0003.
set -euo pipefail

usage() {
  printf 'Usage: %s --key FINGERPRINT --input FILE [--output FILE.sig] [--gnupg-home DIR]\n' "${0##*/}" >&2
  printf 'Signs FILE with the secret key matching FINGERPRINT and verifies the result.\n' >&2
}

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
key=''
input=''
output=''
gnupg_home=''

while [[ $# -gt 0 ]]; do
  case "$1" in
    --key)
      [[ $# -ge 2 ]] || { usage; exit 2; }
      key=$2
      shift 2
      ;;
    --input)
      [[ $# -ge 2 ]] || { usage; exit 2; }
      input=$2
      shift 2
      ;;
    --output)
      [[ $# -ge 2 ]] || { usage; exit 2; }
      output=$2
      shift 2
      ;;
    --gnupg-home)
      [[ $# -ge 2 ]] || { usage; exit 2; }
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

if [[ -z "$key" || -z "$input" ]]; then
  usage
  exit 2
fi

command -v gpg >/dev/null || { printf '错误: 未找到 gpg\n' >&2; exit 1; }
[[ -f "$input" ]] || { printf '错误: 待签名文件不存在: %s\n' "$input" >&2; exit 1; }
if [[ -z "$output" ]]; then
  output="${input}.sig"
fi
[[ "$output" != "$input" ]] || { printf '错误: 签名输出不能覆盖输入文件: %s\n' "$output" >&2; exit 1; }
[[ -d "$(dirname -- "$output")" ]] || { printf '错误: 签名输出目录不存在: %s\n' "$(dirname -- "$output")" >&2; exit 1; }

gpg_args=(--batch --no-tty)
if [[ -n "$gnupg_home" ]]; then
  [[ -d "$gnupg_home" ]] || { printf '错误: GNUPGHOME 目录不存在: %s\n' "$gnupg_home" >&2; exit 1; }
  gpg_args+=(--homedir "$gnupg_home")
fi

# Resolve the key to its primary fingerprint and require a usable secret
# signing capability. This rejects public-only and encryption-only keys before
# gpg has a chance to fail halfway through.
secret_listing=$(gpg "${gpg_args[@]}" --with-colons --list-secret-keys -- "$key" 2>/dev/null || true)
if [[ -z "$secret_listing" ]]; then
  printf '错误: keyring 中没有匹配 %s 的私钥\n' "$key" >&2
  exit 1
fi
primary_fpr=$(printf '%s\n' "$secret_listing" |
  awk -F: '$1 == "sec" { found = 1; next } $1 == "fpr" && found { print $10; exit }')
if [[ -z "$primary_fpr" ]]; then
  printf '错误: 无法解析 %s 的主钥指纹\n' "$key" >&2
  exit 1
fi
if ! printf '%s\n' "$secret_listing" |
  awk -F: '($1 == "sec" || $1 == "ssb") && $12 ~ /s/ { ok = 1 } END { exit !ok }'; then
  printf '错误: %s 没有可用的签名私钥(需要 s 能力)\n' "$key" >&2
  exit 1
fi

gpg "${gpg_args[@]}" --yes --detach-sign --local-user "$key" \
  --output "$output" -- "$input"

# A signature that does not verify against the same key is a hard failure; do
# not leave a broken artifact behind.
verify_args=(--key "$primary_fpr" --input "$input" --signature "$output")
[[ -n "$gnupg_home" ]] && verify_args+=(--gnupg-home "$gnupg_home")
if ! "${script_dir}/verify-release.sh" "${verify_args[@]}" >/dev/null; then
  rm -f -- "$output"
  printf '错误: 生成的签名未通过验签: %s\n' "$output" >&2
  exit 1
fi

printf '已签名: %s -> %s\n' "$input" "$output"
printf '签名者主钥指纹: %s\n' "$primary_fpr"
