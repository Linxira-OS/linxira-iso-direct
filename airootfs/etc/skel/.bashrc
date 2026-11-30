[[ $- != *i* ]] && return

if [ -r /etc/profile.d/linxira-shell.sh ]; then
    . /etc/profile.d/linxira-shell.sh
fi
if command -v starship >/dev/null 2>&1; then
    eval "$(starship init bash)"
fi
if command -v zoxide >/dev/null 2>&1; then
    eval "$(zoxide init bash)"
fi
if command -v eza >/dev/null 2>&1; then
    alias ls='eza --icons=auto --group-directories-first'
    alias ll='eza -l --icons=auto --group-directories-first'
    alias la='eza -la --icons=auto --group-directories-first'
fi
if command -v bat >/dev/null 2>&1; then
    alias cat='bat --paging=never'
fi
if command -v fastfetch >/dev/null 2>&1 && [[ -z ${FASTFETCH_DISABLED:-} ]]; then
    fastfetch --config /etc/fastfetch/config.d/linxira.jsonc
fi
