# Linxira shared shell environment. Sourced by login shells and by the
# per-shell rc files; keep it POSIX-sh compatible.
export STARSHIP_CONFIG=/etc/linxira/shell/starship.toml
export STARSHIP_CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/starship"
# Nushell configuration is owned by Zeta; this system file does not select or
# configure Nushell, and Bash remains the login shell.
mkdir -p "$STARSHIP_CACHE" 2>/dev/null || true
