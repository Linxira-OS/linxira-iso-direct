# Linxira OS Nushell environment. Generated once per user; Nushell autoloads
# vendor/autoload/*.nu, so config.nu never has to source a missing file.
$env.STARSHIP_CONFIG = "/etc/linxira/shell/starship.toml"
$env.STARSHIP_CACHE = ($env.HOME | path join ".cache" "starship")
$env.LINXIRA_ZETA_SHELL = "/usr/bin/nu"
mkdir $env.STARSHIP_CACHE

let autoload = ($nu.data-dir | path join "vendor" "autoload")
mkdir $autoload
if (which starship | is-empty) == false {
    starship init nu | save -f ($autoload | path join "starship.nu")
}
if (which zoxide | is-empty) == false {
    zoxide init nu | save -f ($autoload | path join "zoxide.nu")
}
