# Direct-Arch ISO Profile

This profile builds a development installer ISO from Arch packages plus pinned
local artifacts for Calamares, Shelly, artwork, and Linxira system software. Discover is deliberately
excluded. Linxira Package Center is the catalog application installer; Shelly
remains available for reviewed recommendations and package browsing. Package
Center creates application plans and confirmations. Component Manager provides
the nested capability tree. Both authorize the root-only `linxira-components`
backend to execute one pacman transaction and persist its receipt. KDE Plasma is
the default desktop in both environments.

Fresh Shelly profiles leave AUR, Flatpak, AppImage, and background tray checks
disabled. Enabling background checks does not enable or query another source.

Build with a verified local package artifact (or fetch them reproducibly from the
official [linxira] repository first — see below):

```bash
./scripts/fetch-linxira-packages.sh --output ./.linxira-packages
./build-direct-iso.sh \
  --shelly-package ./.linxira-packages/shelly-*.pkg.tar.zst \
  --calamares-package ./.linxira-packages/calamares-*.pkg.tar.zst \
  --artwork-package ./.linxira-packages/linxira-artwork-*.pkg.tar.zst \
  --catalog-package ./.linxira-packages/linxira-catalog-*.pkg.tar.zst \
  --components-package ./.linxira-packages/linxira-components-*.pkg.tar.zst \
  --component-manager-package ./.linxira-packages/linxira-component-manager-*.pkg.tar.zst \
  --completion-agent-package ./.linxira-packages/linxira-completion-agent-*.pkg.tar.zst \
  --gaming-manager-package ./.linxira-packages/linxira-gaming-manager-*.pkg.tar.zst \
  --hwd-detector-package ./.linxira-packages/linxira-hwd-detector-*.pkg.tar.zst \
  --hardware-driver-manager-package ./.linxira-packages/linxira-hardware-driver-manager-*.pkg.tar.zst \
  --recovery-diagnostics-package ./.linxira-packages/linxira-recovery-diagnostics-*.pkg.tar.zst \
  --crash-watch-package ./.linxira-packages/linxira-crash-watch-*.pkg.tar.zst \
  --update-package ./.linxira-packages/linxira-update-*.pkg.tar.zst \
  --config-hub-package ./.linxira-packages/linxira-config-hub-*.pkg.tar.zst \
  --package-center-package ./.linxira-packages/linxira-package-center-*.pkg.tar.zst \
  --welcome-package ./.linxira-packages/linxira-welcome-*.pkg.tar.zst \
  --keyring-package ./.linxira-packages/linxira-keyring-*.pkg.tar.zst \
  --zeta-package-dir ./.linxira-packages \
  --plymouth-theme-directory ./linxira-plymouth-theme \
  --output ./out \
  --sign --signing-key D477286C296F1E1C35735E52B22DF3E636274191
```

`scripts/fetch-linxira-packages.sh` downloads the full self-built package closure,
including the desktop-only Zeta suite and its two payloads, from the official
`https://linxira-os.github.io/linxira-packages/x86_64` repository (and the
`linxira-zeta` repository for Zeta), so the official build is reproducible from
released artifacts. Local `.pkg.tar.zst` paths remain supported for third-party
packages that were cached locally; Linxira self-built packages should normally
come from the official repo.

The Zeta bundle is mandatory: use `--zeta-package-dir` with the fetch output, or
pass three explicit `--zeta-package` paths for the suite meta package,
`linxira-zeta-c-bin`, and `linxira-zeta-ide`. The build verifies the suite's
dependencies and both payload commands before packing anything.

## Release signing

`--sign` requires `--signing-key FINGERPRINT`; the build fails with the usage
text instead of guessing which secret key should represent a release.
`--gnupg-home DIR` points `gpg` at the keyring holding the secret key (or export
`GNUPGHOME`). The private key is never stored in this repository. Omit `--sign`
for a local development build; anything published, test build or release, must be
signed.

After `mkarchiso` succeeds, the wrapper signs every `*.iso` produced by this run
as `<iso>.sig`, writes `SHA256SUMS` over those images, and signs it as
`SHA256SUMS.sig` with the same key. Any signing or verification failure fails the
whole build. Without `--sign`, the build behaves exactly as before.

Verify a published image, checking the signer fingerprint and not only the exit
status:

```bash
./scripts/verify-release.sh \
  --key E1A4155F457D1481CA85EE6BF9D157739534BC29 \
  --input ./out/linxira-<version>-x86_64.iso \
  --signature ./out/linxira-<version>-x86_64.iso.sig
(cd ./out && sha256sum -c SHA256SUMS)
```

Or directly with `gpg`:

```bash
gpg --verify <iso>.sig <iso>
gpg --verify SHA256SUMS.sig SHA256SUMS
gpg --fingerprint E1A4155F457D1481CA85EE6BF9D157739534BC29
```

Expected signer: primary `E1A4 155F 457D 1481 CA85 EE6B F9D1 5773 9534 BC29`,
signing subkey `D477 286C 296F 1E1C 3573 5E52 B22D F3E6 3627 4191` (expires
2027-08-04). The signature proves origin and integrity only; it does not promote
a test build to a release — all seven gates and a manifest are still required.

The wrapper validates each package identity and critical archive path, then
copies the profile to a temporary directory and creates two repositories.
`linxira-local` is a build-only repository for all supplied artifacts and is
removed afterward. Live and target environments install the same Linxira-owned
files through pacman; the build never copies sibling working-tree source.
`linxira-offline`
contains the exact target package closure from a fresh build-scoped cache and is embedded under
`/opt/linxira/offline-repo`; Calamares uses it without copying that repository
configuration into the target.

Both repositories accept unsigned development packages. Release images must
replace this with packages and repository metadata signed by the Linxira key.
The build-only `linxira-local` stanza is removed from the live pacman
configuration before the SquashFS image is created.

`profile-symlinks.list` records the Linux symlinks that cannot be represented
reliably when this profile is stored on Windows. The build wrapper recreates
them in its temporary Linux profile before invoking `mkarchiso`.

## Catalog contract CI

The `catalog-contract` job downloads the released `linxira-catalog` package,
extracts its packaged `catalog-v3.json`, and runs
`scripts/check-catalog-manifests.py` against `target-packages.x86_64`,
`target-packages-minimal.x86_64`, and `offline-candidate-packages.x86_64`.
It fails when an `offlinePolicy: included` leaf names a package absent from
those manifests, which is the failure class that previously let `sddm` reach a
local install. The check uses the packaged artifact, not this repository's
source catalog.

## Product inclusion policy

- **Bio SDK is never preinstalled.** `linxira-bio-sdk*` is forbidden in the
  target and candidate manifests and is not part of the build artifact set.
- **Zeta is desktop-only.** `desktop-packages.x86_64` contains
  `linxira-zeta`, `linxira-zeta-c-bin`, and `linxira-zeta-ide`. The installer
  appends that manifest only when the selected Catalog desktop is
  `desktop-plasma` or `desktop-cosmic`; server and minimal installs do not
  receive it. The packaged suite's own dependency metadata is checked at build
  time, and the installed system registers `[linxira-zeta]` only when the
  bundle was installed.
- **WSL excludes both families.** `linxira-wsl` rejects `linxira-zeta*` and
  `linxira-bio-sdk*` before and after package installation.
- The full suite ships in the ISO's offline repository so desktop installs do
  not require network access. This costs roughly 213 MiB compressed
  (`c-bin` ~194 MiB + IDE ~19 MiB) even before Zeta Terminal; that is why it
  is not part of the server, minimal, or WSL scopes.

The current Calamares slice supports an unencrypted, GPT, Btrfs installation
with the documented subvolumes, GRUB, `linux` plus `linux-lts`, Plasma, and
Shelly. It validates required packages, kernels, GRUB configuration, Btrfs
mounts, and absence of live-installer content before reporting success.

The installer uses a fixed offline Plasma baseline, a separate reviewed
offline candidate manifest, and the desktop-only Zeta manifest. The repository
contains their dependency union; pacstrap adds eligible included artifacts
selected through Catalog v3 plus the Zeta bundle only for Plasma/COSMIC.
Reviewed official Arch selections marked online-only are installed into the
Calamares target before reboot. After the offline baseline initializes the
target's official pacman configuration, mirrors, and keyring, Calamares runs a
retried `pacman -Syyu` target-root transaction (sync + full upgrade, avoiding
partial-upgrade inconsistency) followed by a `pacman -S --needed` transaction
for the online selections. The install-time online transaction runs against
core/extra/multilib only; the official `[linxira]` repository is appended to the
target only after the online transaction, so installation never depends on
linxira-os.github.io availability. Unsupported providers and review or
license-deferred selections are recorded as explicitly deferred for Completion
instead.
Legacy
flat desktop, component, and application chooser pages were removed because
they used Catalog v2 and could start an unfrozen online package transaction.
The installer selection is supplied by the packaged native Calamares Catalog
v3 viewmodule. After first boot, Package Center and Component Manager remain the
canonical application and component selection surfaces.

GNOME wallpaper gsettings are intentionally deferred in this profile: canonical
wallpaper files are supplied by the packaged artwork rather than an ISO overlay,
so this repository cannot validate their installed path without building the
package or ISO. Plasma's existing package-owned wallpaper configuration remains
unchanged.

COSMIC uses the packaged `linxira-artwork` background at
`/usr/share/backgrounds/linxira/origin-deep.png`; the installer copies the
`com.system76.CosmicBackground/v1/all` config only when COSMIC is selected.
`cosmic-bg` reads a PNG there because its image loader does not decode SVG.
COSMIC also gets `is_dark=true` and panel/dock opacity 0.78/0.82; the panel
requests the compositor blur when its theme enables frosted panels.

Plasma installs the package-owned Breeze Dark colors, `kwinrc` blur
(`blurEnabled=true`, strength 8, noise 2), and a translucent panel
(`panelOpacity=2`). Application content and terminals stay opaque by default;
blur is limited to the shell. This still needs a real Plasma session check for
GPU cost and text contrast before it can be called visually accepted.

This slice still requires disposable-VM installation and boot acceptance. BIOS,
encryption, the responsive kernel profile, signed offline metadata, and initial
Timeshift snapshot creation remain release blockers.

Calamares configuration can be loaded without modifying the host system by
using a rootless Arch root:

```bash
bash scripts/validate-calamares-config.sh \
  /path/to/calamares-3.3.14-9-x86_64.pkg.tar.zst \
  /path/to/linxira-artwork-1.0.3-4-any.pkg.tar.zst \
  /path/to/rootless-arch-root
```

---

## Build philosophy (构建思路)

1. **Fully offline installable.** The ISO embeds the exact target package
   closure (808 packages, ~2.2 GB) under `/opt/linxira/offline-repo`. Pacstrap
   installs the complete system from this local file:// repository, so a user
   with no network can install a full, standard, usable system. This is the
   core differentiator vs. CachyOS (which fetches desktop packages online).
2. **Dual-kernel fallback.** `linux` (rolling) + `linux-lts` (fallback) + both
   headers are always installed (same strategy as CachyOS). GRUB shows both
   flat (`GRUB_DISABLE_SUBMENU=false`), so a broken rolling kernel can be
   escaped at boot.
3. **Size policy.** Under 5 GB is acceptable (Windows ISOs are ~4.7 GB). The
   installed-system payload itself is ~2.1 GB (xz-compressed SquashFS) —
   smaller than Linux Mint. The remaining ~2.2 GB is the offline package
   source: a feature (offline install), not waste. Do not shrink by dropping
   offline capability.
4. **Keep what keeps the system usable.** Firmware (amdgpu/intel/realtek/...),
   CJK fonts, and runtime libraries stay in the image. GNOME candidates were
   moved online-only to save ~1 GB.

## Build pipeline (构建逻辑)

```
1. Download target closure (804-808 packages) from CN mirror (aliyun)
   → build-scoped cache  .linxira-package-cache
2. Link only the resolved target closure (pacman `--print`) into the offline-repo
   → airootfs/opt/linxira/offline-repo  (repo-add: linxira-offline.db)
3. pacstrap (at install time, from Live ISO):
   linxira-pacman.conf ([linxira-offline] file:///opt/linxira/offline-repo)
   → installs baseline + selected packages fully offline
4. mkarchiso → SquashFS (xz, high compression) → xorriso -s 5G → ISO
5. Post-install: target is validated to drop the offline repository reference
   (pacman.conf) and the /opt/linxira/offline-repo directory is removed from the
   installed system (~2.2 GB reclaimed) for every install, pure offline included
```

Build-machine requirements (documented so rebuilds don't regress):
- `/etc/pacman.d/mirrorlist` → `https://mirrors.aliyun.com/archlinux/$repo/os/$arch`
  (geo.pkgbuild.com times out for large packages from CN networks)
- `/usr/bin/mkarchiso`: xorriso invocation needs `-s 5G` in the *native*
  argument zone (`xorriso "${xorriso_options[@]}" -s 5G -as mkisofs`); the
  mkisofs-compat zone rejects `-s`
- `pacman.conf` in this repo pins `SigLevel = Never` for the build
  environment (committed; no manual patching needed)

## Image requirements (镜像要求)

- **Size**: target 2.5-4.3 GB. Current 4.3 GB = 2.1 GB system + 2.2 GB
  offline source. Under 5 GB is fine; never trade away offline install.
- **Offline closure completeness**: every dependency of the target closure
  must be in offline-repo, otherwise offline install fails (the offline
  pacman.conf has no network fallback).
- **Kernels**: `linux` + `linux-lts` + both `-headers` (dual-kernel fallback).
- **Retained** (product decisions): firmware family, CJK fonts, runtime libs,
  language packs.
- **Online-only**: GNOME candidates (`offline-candidate-packages.x86_64`),
  143 of 191 catalog items (`offlinePolicy: online-only`). Only 3 items are
  `included` (firefox, vpn-baseline, desktop-plasma) and install offline.
- **Signature**: release images must carry packages signed by the Linxira key
  (currently `release@linxira.org`); the build-only repos accept unsigned
  development packages.
- **Catalog pairing**: catalog package version must match what the installer
  reads (`catalog-v3.json`); bump `pkgrel` when catalog content changes.

