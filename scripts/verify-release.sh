#!/usr/bin/env bash
# Verify a detached PGP signature and require it to belong to the expected key.
# A good signature from a different key, an expired key, or a bad signature all
# fail: exit status alone is not evidence.
#
# See linxira-os/docs/RELEASE_STANDARD.md §5 and ADR 0003.
set -euo pipefail

usage() {
  printf 'Usage: %s --key FINGERPRINT --input FILE --signature FILE.sig [--gnupg-home DIR]\n' "${0##*/}" >&2
  printf 'Verifies FILE against FILE.sig and checks the signer fingerprint.\n' >&2
}

key=''
input=''
signature=''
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
    --signature)
      [[ $# -ge 2 ]] || { usage; exit 2; }
      signature=$2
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

if [[ -z "$key" || -z "$input" || -z "$signature" ]]; then
  usage
  exit 2
fi

command -v gpg >/dev/null || { printf '错误: 未找到 gpg\n' >&2; exit 1; }
[[ -f "$input" ]] || { printf '错误: 待验签文件不存在: %s\n' "$input" >&2; exit 1; }
[[ -f "$signature" ]] || { printf '错误: 签名文件不存在: %s\n' "$signature" >&2; exit 1; }

gpg_args=(--batch --no-tty)
if [[ -n "$gnupg_home" ]]; then
  [[ -d "$gnupg_home" ]] || { printf '错误: GNUPGHOME 目录不存在: %s\n' "$gnupg_home" >&2; exit 1; }
  gpg_args+=(--homedir "$gnupg_home")
fi

# Canonicalize --key (primary fingerprint, subkey fingerprint, or key ID) to the
# primary fingerprint recorded in the local keyring.
expected_listing=$(gpg "${gpg_args[@]}" --with-colons --fingerprint -- "$key" 2>/dev/null || true)
expected_primary=$(printf '%s\n' "$expected_listing" |
  awk -F: '$1 == "pub" { found = 1; next } $1 == "fpr" && found { print $10; exit }')
if [[ -z "$expected_primary" ]]; then
  printf '错误: keyring 中没有匹配 %s 的公钥，无法核对签名者指纹\n' "$key" >&2
  exit 1
fi

set +e
# gpg writes machine-readable status to the chosen fd; capture it through a
# pipe. A regular /tmp file is unreliable with the MSYS gpg build on Windows.
verify_output=$(gpg "${gpg_args[@]}" --status-fd 2 --verify "$signature" "$input" \
  2>&1 >/dev/null | tr -d '\r')
verify_rc=$?
set -e

signing_fpr=$(printf '%s\n' "$verify_output" |
  awk '/^\[GNUPG:\] VALIDSIG / { print $3; exit }')
signature_primary=$(printf '%s\n' "$verify_output" |
  awk '/^\[GNUPG:\] VALIDSIG / { print $NF; exit }')

if (( verify_rc != 0 )) || [[ -z "$signing_fpr" ]]; then
  printf '错误: 签名无效: %s\n' "$signature" >&2
  printf '%s\n' "$verify_output" | sed -n 's/^\[GNUPG:\] //p' | grep -E \
    '^(BADSIG|ERRSIG|EXPSIG|EXPKEYSIG|REVKEYSIG|NO_PUBKEY|MISSING_PASSPHRASE)' >&2 || true
  exit 1
fi

# gpg reports a good signature from an expired/revoked key with exit status 0;
# the status lines are the only reliable signal.
if printf '%s\n' "$verify_output" | grep -Eq '^\[GNUPG:\] (EXPSIG|EXPKEYSIG|REVKEYSIG) '; then
  printf '错误: 签名密钥已过期或被吊销: %s\n' "$signature" >&2
  printf '%s\n' "$verify_output" | sed -n 's/^\[GNUPG:\] //p' | grep -E \
    '^(EXPSIG|EXPKEYSIG|REVKEYSIG) ' >&2 || true
  exit 1
fi
if ! printf '%s\n' "$verify_output" | grep -q '^\[GNUPG:\] GOODSIG '; then
  printf '错误: 未获得 GOODSIG 状态: %s\n' "$signature" >&2
  exit 1
fi

# VALIDSIG carries the signing (sub)key fingerprint, plus the primary key
# fingerprint when a subkey produced the signature.
if [[ -n "$signature_primary" && "$signature_primary" != "$signing_fpr" ]]; then
  signer_primary=$signature_primary
else
  signer_primary=$signing_fpr
fi
if [[ "$signer_primary" != "$expected_primary" && "$signing_fpr" != "$expected_primary" ]]; then
  printf '错误: 签名者指纹不符\n' >&2
  printf '  期望主钥: %s\n' "$expected_primary" >&2
  printf '  实际签名: %s\n' "$signing_fpr" >&2
  [[ -n "$signature_primary" ]] && printf '  实际主钥: %s\n' "$signature_primary" >&2
  exit 1
fi

printf '验签通过: %s\n' "$input"
printf '  签名文件: %s\n' "$signature"
printf '  签名密钥: %s\n' "$signing_fpr"
printf '  主钥指纹: %s\n' "$expected_primary"
