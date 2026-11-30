# Linxira OS Fish profile. Bash stays the system/login default; this file is
# used only when the user selects Fish in Welcome.
set -gx STARSHIP_CONFIG /etc/linxira/shell/starship.toml
set -gx STARSHIP_CACHE $HOME/.cache/starship
mkdir -p $STARSHIP_CACHE

if type -q starship
    starship init fish | source
end
if type -q zoxide
    zoxide init fish | source
end
if type -q eza
    alias ls='eza --icons=auto --group-directories-first'
    alias ll='eza -l --icons=auto --group-directories-first'
    alias la='eza -la --icons=auto --group-directories-first'
end
if type -q bat
    alias cat='bat --paging=never'
end
if type -q fastfetch; and not set -q FASTFETCH_DISABLED
    fastfetch --config /etc/fastfetch/config.d/linxira.jsonc
end
