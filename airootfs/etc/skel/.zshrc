# Linxira OS Zsh profile. Bash stays the system/login default; this file is
# used only when the user selects Zsh in Welcome.
if [ -r /etc/profile.d/linxira-shell.sh ]; then
    . /etc/profile.d/linxira-shell.sh
fi

if [ -d /usr/share/zsh/plugins/zsh-completions/src ]; then
    fpath=(/usr/share/zsh/plugins/zsh-completions/src $fpath)
fi
autoload -Uz compinit && compinit

if [ -r /usr/share/zsh/plugins/zsh-autosuggestions/zsh-autosuggestions.zsh ]; then
    . /usr/share/zsh/plugins/zsh-autosuggestions/zsh-autosuggestions.zsh
fi
if [ -r /usr/share/zsh/plugins/zsh-syntax-highlighting/zsh-syntax-highlighting.zsh ]; then
    . /usr/share/zsh/plugins/zsh-syntax-highlighting/zsh-syntax-highlighting.zsh
fi

if command -v starship >/dev/null 2>&1; then
    eval "$(starship init zsh)"
fi
if command -v zoxide >/dev/null 2>&1; then
    eval "$(zoxide init zsh)"
fi
if command -v eza >/dev/null 2>&1; then
    alias ls='eza --icons=auto --group-directories-first'
    alias ll='eza -l --icons=auto --group-directories-first'
    alias la='eza -la --icons=auto --group-directories-first'
fi
if command -v bat >/dev/null 2>&1; then
    alias cat='bat --paging=never'
fi
if command -v fastfetch >/dev/null 2>&1 && [ -z "${FASTFETCH_DISABLED:-}" ]; then
    fastfetch --config /etc/fastfetch/config.d/linxira.jsonc
fi
