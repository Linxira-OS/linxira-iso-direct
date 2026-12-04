# Installer methods (current and deferred)

## Current: Calamares GUI only

The ISO installs through Calamares. `airootfs/etc/calamares/settings.conf` is the
single sequence; partitioning is the upstream C++ `partition` module. There is
no preseed or unattended module in the Arch `calamares` package we ship.

Existing disks are supported through the standard Calamares choices:

- **Alongside** resizes one existing partition and creates a new btrfs root. It
  is the preselected choice when Calamares finds a resizable OS partition.
- **Replace** recreates a selected partition. It can reuse the detected
  `/home` from the replaced OS.
- **Manual** is the path for a user-created layout. It can reuse an existing
  ESP and non-root data partitions, including an existing `/home`; the root
  filesystem must remain btrfs because snapshots and the install validator
  require the `@`, `@home`, `@log`, `@cache`, `@tmp`, and `@swap` subvolumes.
- **Erase disk** is explicit and is never preselected.

`partition.conf` accepts both GPT and MBR. It deliberately does not force a
partition-table type: demanding GPT hides alongside/replace/manual on an
existing MBR disk and leaves erase as the only action. `defaultPartitionTableType`
is omitted so Calamares selects GPT on UEFI and MSDOS on BIOS.

A separate `/boot` is supported by the boot configuration. The rescue entry
searches the `/boot` filesystem for the kernel/initramfs; using the root
filesystem there would produce an entry that cannot find the kernel.

Root on ext4 is not supported in this cycle. Existing ext4 data partitions can
still be kept as `/home` or other mountpoints while the root is btrfs.

The live ISO already carries the archiso automation hook
(`airootfs/root/.automated_script.sh`, kernel parameter `script=`), but nothing
currently uses it to install.

## Deferred: unattended / CLI install

Decision (2026-10-27): do not implement in the current release cycle.

When revisited, the intended shape is:

- `linxira.autoinstall=1` kernel parameter, handled by a systemd unit (not the
  tty1-only archiso hook, so serial consoles work).
- Config read from QEMU `fw_cfg`
  (`/sys/firmware/qemu_fw_cfg/by_name/opt/linxira/autoinstall/raw`), a small
  `LINXIRA`-labelled FAT disk, or HTTP only when explicitly allowed.
- `linxira-install --config install.yaml --yes`, with `--dry-run` and `--json`.
- v1 scope: blank disk only (firmware-selected GPT/MSDOS + 1 GiB ESP +
  btrfs subvolumes + GRUB). Alongside, replace, LUKS, and manual layouts stay
  GUI-only.
- Shared core extracted from `linxirapacstrap`, `linxiravalidate`, and
  `linxiraboot` so Calamares and the CLI cannot drift.

## Deferred: server profile package split

`desktop-server` currently installs the full `target-packages.x86_64` baseline,
including desktop-only GUI packages. Splitting it into `base` and
`desktop-common` layers is deferred until at least one year of release
stability. It also requires profile-aware validation in `linxiravalidate`.

## Deferred: VM / cloud images

No qcow2, OCI, or cloud-init variants in the current cycle. If demand appears,
build one image with cloud-init as an optional datasource; do not ship separate
cloud and non-cloud artifacts. The ISO remains the single large download.

## WSL

WSL uses a prebuilt rootfs tarball and skips the installer entirely. Default
root is acceptable; user creation is optional. No cloud-init.
