#!/usr/bin/env python3
"""Check a packaged Catalog v3 against the fixed offline manifests.

The installer reads ``catalog-v3.json`` from the packaged ``linxira-catalog``
artifact, while the fixed package lists live in this repository.  Checking the
source catalog tree is not enough: the source and the released package can drift
(the sddm incident).  This script therefore accepts the actual ``.pkg.tar.zst``
and fails when any ``offlinePolicy: included`` leaf names a package that is not
present in target-packages, target-packages-minimal, or the offline candidates.
It also verifies that the desktop leaves install the login manager their
Calamares session module expects.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Iterable, Sequence


CATALOG_MEMBER = "usr/share/linxira/catalog/catalog-v3.json"
SECTIONS = ("desktops", "applications", "components")
DISPLAY_MANAGER_PACKAGES = {
    "desktop-plasma": "plasma-login-manager",
    "desktop-cosmic": "cosmic-greeter",
}


class ContractError(Exception):
    """The catalog or its package lists cannot be checked."""


def _reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    value: dict[str, object] = {}
    for key, item in pairs:
        if key in value:
            raise ContractError("duplicate JSON key: " + key)
        value[key] = item
    return value


def _load_json(raw: bytes, source: str) -> dict[str, object]:
    try:
        value = json.loads(raw, object_pairs_hook=_reject_duplicate_keys)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ContractError(f"{source} is not valid JSON: {error}") from error
    if not isinstance(value, dict):
        raise ContractError(f"{source} must contain a JSON object")
    if value.get("catalogVersion") != 3:
        raise ContractError(f"{source} is not a Catalog v3 document")
    return value


def read_catalog(catalog_package: Path | None, catalog_json: Path | None) -> dict[str, object]:
    if catalog_json is not None:
        try:
            raw = catalog_json.read_bytes()
        except OSError as error:
            raise ContractError(f"cannot read {catalog_json}: {error}") from error
        return _load_json(raw, str(catalog_json))

    if catalog_package is None:
        raise ContractError("one of --catalog-package or --catalog-json is required")
    try:
        result = subprocess.run(
            ["bsdtar", "-xOf", str(catalog_package), CATALOG_MEMBER],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except OSError as error:
        raise ContractError(f"cannot run bsdtar: {error}") from error
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise ContractError(
            f"{catalog_package} does not contain {CATALOG_MEMBER}"
            + (f": {detail}" if detail else "")
        )
    return _load_json(result.stdout, str(catalog_package))


def read_manifest(path: Path) -> set[str]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise ContractError(f"cannot read {path}: {error}") from error
    packages: set[str] = set()
    for line in text.splitlines():
        package = line.split("#", 1)[0].strip()
        if package:
            packages.add(package)
    return packages


def included_artifacts(catalog: dict[str, object]) -> list[tuple[str, tuple[str, ...]]]:
    """Return (catalog leaf ID, artifact IDs) for installer-eligible leaves."""
    found: list[tuple[str, tuple[str, ...]]] = []
    for section in SECTIONS:
        items = catalog.get(section, [])
        if not isinstance(items, list):
            raise ContractError(f"Catalog section {section} must be a list")
        for item in items:
            if not isinstance(item, dict):
                raise ContractError(f"Catalog section {section} contains a non-object")
            availability = item.get("availability")
            artifact = item.get("artifact")
            if not isinstance(availability, dict) or not isinstance(artifact, dict):
                continue
            if availability.get("offlinePolicy") != "included":
                continue
            leaf_id = item.get("id")
            ids = artifact.get("ids")
            if not isinstance(leaf_id, str) or not leaf_id:
                raise ContractError(f"included artifact in {section} has no id")
            if not isinstance(ids, list) or not all(
                isinstance(package, str) and package for package in ids
            ):
                raise ContractError(
                    f"{leaf_id}: included artifact.ids is not a string list"
                )
            found.append((leaf_id, tuple(ids)))
    return found


def missing_display_managers(catalog: dict[str, object]) -> list[tuple[str, str]]:
    """Check that each desktop installs the login manager its session module expects."""
    desktops = catalog.get("desktops", [])
    if not isinstance(desktops, list):
        raise ContractError("Catalog section desktops must be a list")
    missing: list[tuple[str, str]] = []
    for item in desktops:
        if not isinstance(item, dict):
            raise ContractError("Catalog section desktops contains a non-object")
        leaf_id = item.get("id")
        expected = DISPLAY_MANAGER_PACKAGES.get(leaf_id)
        if expected is None:
            continue
        artifact = item.get("artifact")
        ids = artifact.get("ids") if isinstance(artifact, dict) else None
        if not isinstance(ids, list) or not all(
            isinstance(package, str) and package for package in ids
        ):
            raise ContractError(f"{leaf_id}: artifact.ids is not a string list")
        if expected not in ids:
            missing.append((leaf_id, expected))
    return missing


def missing_artifacts(
    catalog: dict[str, object], manifests: Iterable[set[str]]
) -> list[tuple[str, str]]:
    available: set[str] = set()
    for manifest in manifests:
        available.update(manifest)
    missing: list[tuple[str, str]] = []
    for leaf_id, packages in included_artifacts(catalog):
        for package in packages:
            if package not in available:
                missing.append((leaf_id, package))
    return missing


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--catalog-package", type=Path, help="packaged linxira-catalog .pkg.tar.zst")
    source.add_argument("--catalog-json", type=Path, help="already extracted catalog-v3.json")
    parser.add_argument("--target", type=Path, required=True)
    parser.add_argument("--minimal", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    args = parser.parse_args(argv)

    try:
        catalog = read_catalog(args.catalog_package, args.catalog_json)
        manifests = (
            read_manifest(args.target),
            read_manifest(args.minimal),
            read_manifest(args.candidate),
        )
        missing = missing_artifacts(catalog, manifests)
        missing_managers = missing_display_managers(catalog)
    except ContractError as error:
        print(f"catalog contract error: {error}", file=sys.stderr)
        return 2

    included = included_artifacts(catalog)
    print(
        f"checked {len(included)} included Catalog leaves "
        f"({sum(len(packages) for _, packages in included)} package references)"
    )
    if missing_managers:
        print("desktop Catalog artifacts missing their display manager:", file=sys.stderr)
        for leaf_id, package in missing_managers:
            print(f"  {leaf_id}: {package}", file=sys.stderr)
    if not missing:
        print("included artifacts missing from fixed manifests: none")
    else:
        print("included artifacts missing from fixed manifests:", file=sys.stderr)
        for leaf_id, package in missing:
            print(f"  {leaf_id}: {package}", file=sys.stderr)
        print(f"missing package references: {len(missing)}", file=sys.stderr)
    if missing or missing_managers:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
