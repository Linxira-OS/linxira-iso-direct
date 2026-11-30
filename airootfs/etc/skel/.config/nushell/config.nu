# Linxira OS Nushell profile. Bash stays the system/login default. Zeta's
# forked terminal launches Nushell by default for cross-platform visual parity.
if (which eza | is-empty) == false {
    alias ls = eza --icons=auto --group-directories-first
    alias ll = eza -l --icons=auto --group-directories-first
    alias la = eza -la --icons=auto --group-directories-first
}
if (which fastfetch | is-empty) == false and ("FASTFETCH_DISABLED" not-in $env) {
    fastfetch --config /etc/fastfetch/config.d/linxira.jsonc
}
