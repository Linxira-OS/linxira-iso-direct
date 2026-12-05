#!/usr/bin/env python3

import hashlib
import json
import os
from pathlib import Path
import queue
import re
import shutil
import socket
import subprocess
import threading
import time
from urllib.parse import urlsplit

import libcalamares


INPUT_SCHEMA = "org.linxira.installer-selection.v1"
INPUT_FIELDS = {
    "schemaVersion",
    "catalogVersion",
    "catalogSha256",
    "catalogRelease",
    "selectedLeafIds",
    "selectedBundleIds",
}
SELECTION_SCHEMA = "org.linxira.component-selection.v1"
PENDING_INSTALL_SCHEMA = "org.linxira.pending-install.v1"

# 2026-09-27: 引导器选择驱动装包。refind 不在基线里, 选了才装(否则
# bootloader 模块跑 refind-install 时报 127)。grub 常驻两种基线;
# systemd-boot 由 systemd 包提供(基线必含), 无需追加。
BOOTLOADER_PACKAGES = {"grub": "grub", "refind": "refind"}
PENDING_INSTALL_SCHEMA = "org.linxira.pending-install.v1"

# 2026-08-13: 官方镜像池对国内网络可能全部超时, 在线安装前追加的中国镜像 fallback
# (与 airootfs 的 reflector 排名互补; 仅当官方池全部不可达时启用)
FALLBACK_MIRRORS = [
    "https://mirrors.tuna.tsinghua.edu.cn/archlinux/$repo/os/$arch",
    "https://mirrors.ustc.edu.cn/archlinux/$repo/os/$arch",
    "https://mirrors.aliyun.com/archlinux/$repo/os/$arch",
    "https://mirror.nju.edu.cn/archlinux/$repo/os/$arch",
    "https://mirrors.hit.edu.cn/archlinux/$repo/os/$arch",
]
STABLE_ID = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
PROVENANCE = {"required", "recommended", "optional", "user"}


def pretty_name():
    return "Install Linxira OS packages"


def _run(command, timeout_seconds=None):
    libcalamares.utils.debug("linxirapacstrap: " + " ".join(command))
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    lines = queue.Queue()

    def read_output():
        for line in process.stdout:
            lines.put(line)

    reader = threading.Thread(target=read_output, daemon=True)
    reader.start()
    output = []
    deadline = time.monotonic() + timeout_seconds if timeout_seconds is not None else None
    timed_out = False
    while process.poll() is None:
        try:
            line = lines.get(timeout=1)
        except queue.Empty:
            line = ""
        line = line.rstrip()
        if line:
            output.append(line)
            libcalamares.utils.debug("linxirapacstrap: " + line)
        if deadline is not None and time.monotonic() >= deadline:
            process.kill()
            timed_out = True
    reader.join()
    while not lines.empty():
        line = lines.get().rstrip()
        if line:
            output.append(line)
            libcalamares.utils.debug("linxirapacstrap: " + line)
    _run.last_output = "\n".join(output)
    if timed_out:
        _run.last_output = (
            "command timed out after " + str(timeout_seconds) + " seconds"
            + ("\n" + _run.last_output if _run.last_output else "")
        )
        libcalamares.utils.debug("linxirapacstrap: " + _run.last_output)
        return 124
    return process.returncode


_run.last_output = ""


def _run_with_retries(command, description, attempts=3, timeout_seconds=None):
    failures = []
    for attempt in range(1, attempts + 1):
        returncode = _run(command, timeout_seconds=timeout_seconds)
        if returncode == 0:
            return None
        detail = _run.last_output.strip() or "no command output"
        failures.append(f"attempt {attempt}/{attempts} exited {returncode}: {detail}")
        if attempt < attempts:
            time.sleep(attempt * 2)
    return (
        description
        + " failed after retries\ncommand: "
        + " ".join(command)
        + "\n"
        + "\n".join(failures)
    )


def _microcode_package():
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as cpuinfo:
            contents = cpuinfo.read()
    except OSError:
        return None
    if "GenuineIntel" in contents:
        return "intel-ucode"
    if "AuthenticAMD" in contents:
        return "amd-ucode"
    return None


def _reject_duplicate_keys(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate JSON key: " + key)
        value[key] = item
    return value


def _strict_json(value):
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    return json.loads(value, object_pairs_hook=_reject_duplicate_keys)


def _string_array(value, field, *, nonempty=False):
    if not isinstance(value, list) or not all(
        isinstance(item, str) and STABLE_ID.fullmatch(item) for item in value
    ):
        raise ValueError(field + " must be an array of stable IDs")
    if value != sorted(set(value)):
        raise ValueError(field + " must be de-duplicated and stably sorted")
    if nonempty and not value:
        raise ValueError(field + " must not be empty")
    return value


def _manifest(path):
    packages = [
        line.strip()
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if not packages:
        raise ValueError("package manifest is empty: " + str(path))
    if len(packages) != len(set(packages)):
        raise ValueError("package manifest contains duplicate targets: " + str(path))
    return packages


def _bundle_graph(catalog):
    bundles = {item["id"]: item for item in catalog.get("bundles", [])}
    categories = {item["id"]: item for item in catalog.get("categories", [])}
    roles = {}
    for bundle_id, bundle in bundles.items():
        children = {}
        for role in ("required", "recommended", "optional"):
            for child in bundle["children"][role]:
                children[child] = role
        roles[bundle_id] = children
    return bundles, categories, roles


def _descendant_leaves(node_id, bundles, roles, leaves, visiting=None):
    if node_id in leaves:
        return {node_id}
    if node_id not in bundles:
        return set()
    visiting = set() if visiting is None else visiting
    if node_id in visiting:
        raise ValueError("Catalog bundle cycle detected at " + node_id)
    visiting.add(node_id)
    descendants = set()
    for child in roles[node_id]:
        descendants.update(_descendant_leaves(child, bundles, roles, leaves, visiting))
    visiting.remove(node_id)
    return descendants


def _expected_constraints(catalog, selected, bundles, categories, roles, leaves):
    results = []
    for bundle_id, bundle in bundles.items():
        policy = bundle["selection"]["mode"]
        maximum = None
        if bundle_id in categories:
            policy = categories[bundle_id]["selection"]["mode"]
            maximum = categories[bundle_id]["selection"].get("maxSelected")
        if policy == "exclusive":
            maximum = 1
        count = sum(
            bool(selected & _descendant_leaves(child, bundles, roles, leaves))
            for child in roles[bundle_id]
        )
        results.append(
            {
                "bundleId": bundle_id,
                "policy": policy,
                "selectedCount": count,
                "maxSelected": maximum,
                "valid": maximum is None or count <= maximum,
            }
        )
    return sorted(results, key=lambda item: item["bundleId"])


def _paths_to_leaf(node_id, target, bundles, roles, leaves, visiting=None):
    if node_id in leaves:
        return [[node_id]] if node_id == target else []
    if node_id not in bundles:
        return []
    visiting = set() if visiting is None else visiting
    if node_id in visiting:
        raise ValueError("Catalog bundle cycle detected at " + node_id)
    visiting.add(node_id)
    paths = []
    for child in roles[node_id]:
        for suffix in _paths_to_leaf(child, target, bundles, roles, leaves, visiting):
            paths.append([node_id, *suffix])
    visiting.remove(node_id)
    return paths


def _derive_selection(
    catalog,
    selected_ids,
    submitted_bundle_ids,
    digest,
    leaves,
    *,
    user_selected_ids=None,
):
    bundles, categories, roles = _bundle_graph(catalog)
    roots = sorted(set(categories) & set(bundles))
    leaf_entries = []
    derived_bundles = set()
    user_selected = set(selected_ids) if user_selected_ids is None else set(user_selected_ids)
    for leaf_id in selected_ids:
        paths = sorted({
            "/".join(path)
            for root in roots
            for path in _paths_to_leaf(root, leaf_id, bundles, roles, leaves)
        })
        if not paths:
            raise ValueError("selected Catalog leaf has no category-root provenance: " + leaf_id)
        provenance = set()
        if leaf_id in user_selected:
            provenance.add("user")
        for path in paths:
            parts = path.split("/")
            derived_bundles.update(parts[:-1])
            provenance.add(roles[parts[-2]][leaf_id])
        leaf_entries.append({
            "id": leaf_id,
            "requestedBy": paths,
            "provenance": sorted(provenance),
        })
    if submitted_bundle_ids is not None and submitted_bundle_ids != sorted(derived_bundles):
        raise ValueError("selectedBundleIds do not match Catalog-derived selection provenance")
    selected = set(selected_ids)
    return {
        "schemaVersion": SELECTION_SCHEMA,
        "catalogSha256": digest,
        "catalogRelease": catalog["release"],
        "selectedLeafIds": selected_ids,
        "selectedBundleIds": sorted(derived_bundles),
        "leaves": leaf_entries,
        "userOverrides": [
            {"id": leaf_id, "selected": True}
            for leaf_id in selected_ids
            if leaf_id in user_selected
        ],
        "constraintResults": _expected_constraints(
            catalog, selected, bundles, categories, roles, leaves
        ),
        "providerRequirements": sorted({leaves[item]["provider"] for item in selected_ids}),
        "sourceRequirements": sorted({leaves[item]["source"] for item in selected_ids}),
    }


def _validate_provenance(selection, leaves, bundles, roles):
    submitted = selection["leaves"]
    if not isinstance(submitted, list):
        raise ValueError("leaves must be an array")
    submitted_ids = []
    active_bundles = set()
    for index, item in enumerate(submitted):
        if not isinstance(item, dict) or set(item) != {"id", "requestedBy", "provenance"}:
            raise ValueError(f"leaves[{index}] has missing or unknown fields")
        leaf_id = item["id"]
        if leaf_id not in leaves or leaf_id in submitted_ids:
            raise ValueError(f"leaves[{index}] has an unknown or duplicate leaf ID")
        requested_by = item["requestedBy"]
        provenance = item["provenance"]
        if not isinstance(requested_by, list) or requested_by != sorted(set(requested_by)) or not requested_by:
            raise ValueError(f"leaves[{index}].requestedBy must be a sorted unique string array")
        if (
            not isinstance(provenance, list)
            or provenance != sorted(set(provenance))
            or not provenance
            or set(provenance) - PROVENANCE
        ):
            raise ValueError(f"leaves[{index}].provenance is invalid")
        path_roles = set()
        for path in requested_by:
            if not isinstance(path, str):
                raise ValueError(f"leaves[{index}] has a non-string provenance path")
            parts = path.split("/")
            if len(parts) < 2 or parts[-1] != leaf_id or any(not STABLE_ID.fullmatch(part) for part in parts):
                raise ValueError("invalid selection provenance path: " + path)
            for parent, child in zip(parts, parts[1:]):
                if parent not in roles or child not in roles[parent]:
                    raise ValueError("selection provenance path is not in the Catalog: " + path)
                active_bundles.add(parent)
                if child == leaf_id:
                    path_roles.add(roles[parent][child])
        if not path_roles.issubset(set(provenance)):
            raise ValueError("selection provenance roles do not match Catalog paths for " + leaf_id)
        submitted_ids.append(leaf_id)
    if submitted_ids != selection["selectedLeafIds"]:
        raise ValueError("leaves must exactly match selectedLeafIds in stable order")
    if active_bundles != set(selection["selectedBundleIds"]):
        raise ValueError("selectedBundleIds do not match selection provenance paths")


def _validate_overrides(selection, leaves):
    overrides = selection["userOverrides"]
    if not isinstance(overrides, list):
        raise ValueError("userOverrides must be an array")
    ids = []
    for index, item in enumerate(overrides):
        if not isinstance(item, dict) or set(item) != {"id", "selected"}:
            raise ValueError(f"userOverrides[{index}] must contain exactly id and selected")
        if item["id"] not in leaves or not isinstance(item["selected"], bool):
            raise ValueError(f"userOverrides[{index}] is invalid")
        ids.append(item["id"])
    if ids != sorted(set(ids)):
        raise ValueError("userOverrides must be unique and stably sorted")


def _validate_constraint_types(value):
    fields = {"bundleId", "policy", "selectedCount", "maxSelected", "valid"}
    if not isinstance(value, list):
        raise ValueError("constraintResults must be an array")
    for index, item in enumerate(value):
        if not isinstance(item, dict) or set(item) != fields:
            raise ValueError(f"constraintResults[{index}] has missing or unknown fields")
        maximum = item["maxSelected"]
        if (
            not isinstance(item["bundleId"], str)
            or not STABLE_ID.fullmatch(item["bundleId"])
            or not isinstance(item["policy"], str)
            or type(item["selectedCount"]) is not int
            or item["selectedCount"] < 0
            or (maximum is not None and (type(maximum) is not int or maximum < 1))
            or not isinstance(item["valid"], bool)
        ):
            raise ValueError(f"constraintResults[{index}] has invalid field types")


def _installer_eligible(leaf):
    availability = leaf.get("availability", {})
    artifact = leaf.get("artifact", {})
    license_info = leaf.get("license", {})
    return (
        leaf.get("provider") == "pacman"
        and leaf.get("source") == "arch"
        and availability.get("status") == "available"
        and availability.get("channel") == "default"
        and "x86_64" in availability.get("architectures", [])
        and leaf.get("review", {}).get("status") == "reviewed"
        and artifact.get("type") in {"package", "package-group"}
        and license_info.get("requiresAcceptance") is not True
    )


def _required_bundle_leaf_ids(bundle_id, leaves, bundles, roles, visiting=None):
    visiting = set() if visiting is None else visiting
    if bundle_id in visiting:
        raise ValueError("Catalog bundle cycle detected at " + bundle_id)
    visiting.add(bundle_id)
    required = set()
    for child_id, role in roles.get(bundle_id, {}).items():
        if role != "required":
            continue
        if child_id in leaves:
            required.add(child_id)
        elif child_id in bundles:
            required.update(
                _required_bundle_leaf_ids(child_id, leaves, bundles, roles, visiting)
            )
    visiting.remove(bundle_id)
    return required


def _direct_required_leaf_ids(leaf_id, leaves, bundles, roles, nodes):
    required = set()
    for dependency_id in leaves[leaf_id].get("requires", []):
        if dependency_id in leaves:
            required.add(dependency_id)
        elif dependency_id in bundles:
            required.update(
                _required_bundle_leaf_ids(dependency_id, leaves, bundles, roles)
            )
        elif dependency_id not in nodes:
            raise ValueError(
                "Catalog leaf references an unknown required dependency: "
                + leaf_id
                + " -> "
                + dependency_id
            )
    return required


def _expand_required_leaf_ids(selected_ids, leaves, bundles, roles, nodes):
    ordered = []
    expanded = set()
    visiting = []

    def visit(leaf_id):
        if leaf_id in expanded:
            return
        if leaf_id in visiting:
            cycle = " -> ".join([*visiting[visiting.index(leaf_id):], leaf_id])
            raise ValueError("Catalog requires cycle detected: " + cycle)
        visiting.append(leaf_id)
        for dependency_id in sorted(
            _direct_required_leaf_ids(leaf_id, leaves, bundles, roles, nodes)
        ):
            visit(dependency_id)
        visiting.pop()
        expanded.add(leaf_id)
        ordered.append(leaf_id)

    for leaf_id in selected_ids:
        visit(leaf_id)
    return sorted(expanded), ordered


def _validate_selection_document(selection, leaves, bundles, roles):
    _validate_provenance(selection, leaves, bundles, roles)
    _validate_overrides(selection, leaves)
    _validate_constraint_types(selection["constraintResults"])
    if not all(result["valid"] for result in selection["constraintResults"]):
        raise ValueError("selection violates a Catalog category constraint")


def _catalog_selection(
    config,
    baseline_packages,
    candidate_packages,
    minimal_baseline=None,
    desktop_extras=None,
    desktop_extras_desktops=None,
):
    desktop_extras = list(desktop_extras or [])
    desktop_extras_desktops = set(desktop_extras_desktops or [])
    submitted = libcalamares.globalstorage.value(
        config.get("selectionKey", "linxiraSoftwareSelection")
    )
    if isinstance(submitted, str):
        submitted = _strict_json(submitted)
    if not isinstance(submitted, dict) or set(submitted) != INPUT_FIELDS:
        raise ValueError("selection document has missing or unknown fields")
    if submitted["schemaVersion"] != INPUT_SCHEMA:
        raise ValueError("unsupported selection document schemaVersion")
    if submitted["catalogVersion"] != 3 or isinstance(submitted["catalogVersion"], bool):
        raise ValueError("unsupported selection catalogVersion")
    if (
        not isinstance(submitted["catalogSha256"], str)
        or not re.fullmatch(r"[0-9a-f]{64}", submitted["catalogSha256"])
        or not isinstance(submitted["catalogRelease"], str)
    ):
        raise ValueError("selection catalog identity has invalid field types")

    catalog_path = Path(config.get("catalogPath", "/usr/share/linxira/catalog/catalog-v3.json"))
    raw = catalog_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    catalog = _strict_json(raw)
    if catalog.get("catalogVersion") != 3:
        raise ValueError("invalid Catalog v3 document")
    if submitted["catalogSha256"] != digest:
        raise ValueError("Catalog v3 selection is stale")
    if submitted["catalogRelease"] != catalog.get("release"):
        raise ValueError("selection catalog release is stale")

    leaves = {
        item["id"]: item
        for section in ("desktops", "applications", "components")
        for item in catalog.get(section, [])
    }
    nodes = {
        item["id"]: item
        for section in ("desktops", "applications", "components", "bundles", "operations")
        for item in catalog.get(section, [])
    }
    selected_ids = _string_array(submitted["selectedLeafIds"], "selectedLeafIds", nonempty=True)
    selected_bundles = _string_array(submitted["selectedBundleIds"], "selectedBundleIds", nonempty=True)
    # 2026-09-20: 服务器模式可选「纯 Arch 最小安装」—— 选择 desktop-server-minimal
    # 时基线整体切换为最小清单(不含 Linxira 工具链/桌面管线/固件工具),
    # 供纯原生服务器; [linxira] 源与 keyring 亦不启用(run() 内按标记跳过)。
    minimal_selected = (
        minimal_baseline is not None
        and "desktop-server-minimal" in set(selected_ids)
    )
    if minimal_selected:
        baseline_packages = list(minimal_baseline)
    bundles, categories, roles = _bundle_graph(catalog)

    hidden_required_ids = set()
    hidden_required_bundles = set()
    for bundle_id, bundle in bundles.items():
        # 2026-08-13 方案 A: timeshift/btop 移入 target-packages 离线必装, catalog 已无 hidden bundle,
        # 本逻辑保留以防未来引入"用户不可见但必须安装"的隐藏预设。
        # 仅 hidden bundle 触发: criticalSystemCapability 对可见 bundle(如 bundle-printing-scanning)
        # 仅表达"系统能力"语义, 不得强制安装其 required 组件。
        if bundle.get("hidden") and (
            bundle.get("criticalSystemCapability") or bundle.get("presentation", {}).get("defaultSelected")
        ):
            for child_id in _required_bundle_leaf_ids(bundle_id, leaves, bundles, roles):
                hidden_required_ids.add(child_id)
            if bundle_id in bundles:
                hidden_required_bundles.add(bundle_id)
    if hidden_required_ids:
        merged = sorted(set(selected_ids) | hidden_required_ids)
        merged_bundles = sorted(set(selected_bundles) | hidden_required_bundles)
        libcalamares.utils.debug(
            "linxirapacstrap: force-including critical-system items: "
            + ", ".join(sorted(hidden_required_ids))
        )
        selected_ids = merged
        selected_bundles = merged_bundles

    unknown_leaves = sorted(set(selected_ids) - set(leaves))
    unknown_bundles = sorted(set(selected_bundles) - set(bundles))
    if unknown_leaves:
        raise ValueError("unknown selected Catalog IDs: " + ", ".join(unknown_leaves))
    if unknown_bundles:
        raise ValueError("unknown selected Catalog bundles: " + ", ".join(unknown_bundles))

    submitted_selection = _derive_selection(
        catalog, selected_ids, selected_bundles, digest, leaves
    )
    _validate_selection_document(submitted_selection, leaves, bundles, roles)

    expanded_ids, ordered_ids = _expand_required_leaf_ids(
        selected_ids, leaves, bundles, roles, nodes
    )
    selection = _derive_selection(
        catalog,
        expanded_ids,
        None,
        digest,
        leaves,
        user_selected_ids=selected_ids,
    )
    _validate_selection_document(selection, leaves, bundles, roles)
    desktop_ids = set(categories.get("desktop-environments", {}).get("children", []))
    unknown_extras_desktops = desktop_extras_desktops - desktop_ids
    if unknown_extras_desktops:
        raise ValueError(
            "desktop extras reference unknown Catalog desktops: "
            + ", ".join(sorted(unknown_extras_desktops))
        )
    selected_desktop_ids = set(expanded_ids) & desktop_ids
    if len(selected_desktop_ids) != 1:
        raise ValueError("selection must contain exactly one desktop")

    # Zeta is a desktop-only product bundle. It is not baseline and not a
    # Catalog leaf: the manifest is installed only when one of the configured
    # desktop IDs is selected. Server and minimal selections get nothing.
    desktop_extras_packages = []
    if selected_desktop_ids & desktop_extras_desktops:
        desktop_extras_packages = list(desktop_extras)

    available_packages = (
        set(baseline_packages)
        | set(candidate_packages)
        | set(desktop_extras_packages)
    )
    baseline_package_set = set(baseline_packages)
    offline_package_set = set()
    offline_packages = []
    online_package_set = set()
    online_packages = []
    online_satisfied = []
    satisfied = []
    pending = []
    pending_set = set()
    for leaf_id in ordered_ids:
        leaf = leaves[leaf_id]
        availability = leaf.get("availability", {})
        artifact = leaf.get("artifact", {})
        dependencies = _direct_required_leaf_ids(leaf_id, leaves, bundles, roles, nodes)
        operation_dependencies = {
            dependency_id
            for dependency_id in leaf.get("requires", [])
            if isinstance(nodes.get(dependency_id), dict)
            and nodes[dependency_id].get("kind") == "operation"
        }
        if dependencies & pending_set:
            pending.append(leaf_id)
            pending_set.add(leaf_id)
            continue
        if operation_dependencies:
            pending.append(leaf_id)
            pending_set.add(leaf_id)
            continue
        if not _installer_eligible(leaf):
            if leaf.get("kind") == "desktop":
                raise ValueError("selected desktop is not installer-eligible: " + leaf_id)
            pending.append(leaf_id)
            pending_set.add(leaf_id)
            continue
        offline_policy = availability.get("offlinePolicy")
        if offline_policy == "included":
            targets = artifact.get("ids", [])
            missing = sorted(set(targets) - available_packages)
            if missing:
                raise ValueError(
                    "included Catalog artifact is absent from fixed manifests: "
                    + ", ".join(missing)
                )
            for target in targets:
                if target not in baseline_package_set and target not in offline_package_set:
                    offline_package_set.add(target)
                    offline_packages.append(target)
            satisfied.append(leaf_id)
        elif offline_policy in {"online-only", "defer-with-consent"}:
            for target in artifact.get("ids", []):
                if target not in online_package_set:
                    online_package_set.add(target)
                    online_packages.append(target)
            satisfied.append(leaf_id)
            online_satisfied.append(leaf_id)
        else:
            pending.append(leaf_id)
            pending_set.add(leaf_id)

    return {
        "selectionDocument": selection,
        "selectedPackages": offline_packages,
        "onlinePackages": online_packages,
        "onlineSatisfiedLeafIds": online_satisfied,
        "satisfiedItems": satisfied,
        "pendingItems": pending,
        "catalogSha256": digest,
        "catalogRelease": catalog["release"],
        "minimalBaseline": minimal_selected,
        "baselinePackages": baseline_packages,
        "desktopExtrasPackages": desktop_extras_packages,
    }


def _write_receipt(root, result, baseline_packages, selected_packages):
    receipt_path = Path(root) / "var/lib/linxira/installer-selection.json"
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    selection = result["selectionDocument"]
    satisfied = set(result["satisfiedItems"])
    receipt = {
        "schemaVersion": "org.linxira.installer.selection-receipt.v1",
        "catalogVersion": 3,
        "catalogSha256": result["catalogSha256"],
        "catalogRelease": result["catalogRelease"],
        "selectedLeafIds": selection["selectedLeafIds"],
        "selectedBundleIds": selection["selectedBundleIds"],
        "satisfiedItems": result["satisfiedItems"],
        "pendingItems": result["pendingItems"],
        "installedItems": result["satisfiedItems"],
        "deferredItems": result["pendingItems"],
        "itemStatuses": [
            {
                "id": leaf_id,
                "status": (
                    "installed"
                    if leaf_id in satisfied
                    else "explicitly-deferred"
                ),
            }
            for leaf_id in selection["selectedLeafIds"]
        ],
        "selectionDocument": selection,
        "installedBaselinePackages": baseline_packages,
        "installedSelectedPackages": selected_packages,
        "status": "installed",
    }
    temporary = receipt_path.with_suffix(".tmp")
    temporary.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(receipt_path)


def _write_pending_install(root, result, catalog_path):
    """Publish a first-boot install queue for online packages deferred at
    install time. The queue is removed when no online packages were deferred,
    so welcome can detect a non-empty file and offer to continue the install.

    Only application leaves enter the queue: its sole consumer
    (linxira-package-center) installs the applications surface and clears the
    file once every queued application is installed. Component/desktop
    deferrals stay visible in installer-selection.json (pendingItems /
    explicitly-deferred) and are handled through their own managers — queuing
    them here made the clear condition unsatisfiable and the welcome banner
    permanent."""
    pending = []
    if not result.get("onlinePackages"):
        pending = sorted(result.get("onlineSatisfiedLeafIds", []))
    queue_path = Path(root) / "var/lib/linxira/pending-install.json"
    if not pending:
        queue_path.unlink(missing_ok=True)
        return
    queue_path.parent.mkdir(parents=True, exist_ok=True)
    catalog = _strict_json(Path(catalog_path).read_bytes())
    section_of = {}
    leaves = {}
    for section in ("desktops", "applications", "components"):
        for item in catalog.get(section, []):
            if isinstance(item, dict) and "id" in item:
                section_of[item["id"]] = section
                leaves[item["id"]] = item
    pending = [leaf_id for leaf_id in pending if section_of.get(leaf_id) == "applications"]
    if not pending:
        queue_path.unlink(missing_ok=True)
        return
    entries = []
    for leaf_id in pending:
        leaf = leaves.get(leaf_id)
        if not isinstance(leaf, dict):
            continue
        availability = leaf.get("availability", {})
        artifact = leaf.get("artifact", {})
        entries.append(
            {
                "leafId": leaf_id,
                "name": leaf.get("name", {}),
                "offlinePolicy": availability.get("offlinePolicy"),
                "packages": artifact.get("ids", []),
            }
        )
    payload = {
        "schemaVersion": PENDING_INSTALL_SCHEMA,
        "pending": entries,
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    temporary = queue_path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(queue_path)


def _enable_target_multilib(root):
    config_path = Path(root) / "etc/pacman.conf"
    contents = config_path.read_text(encoding="utf-8")
    disabled = "#[multilib]\n#Include = /etc/pacman.d/mirrorlist"
    enabled = "[multilib]\nInclude = /etc/pacman.d/mirrorlist"
    if disabled in contents:
        if contents.count(disabled) != 1:
            raise ValueError("target pacman configuration has ambiguous multilib sections")
        config_path.write_text(contents.replace(disabled, enabled), encoding="utf-8")
    elif enabled not in contents:
        raise ValueError("target pacman configuration has no recognized multilib section")


_TARGET_REPOS = (
    # 主仓: 自研系统包
    (
        "[linxira]\n"
        "SigLevel = Required DatabaseOptional\n"
        "Server = https://linxira-os.github.io/linxira-packages/$arch"
    ),
    # Zeta 只随桌面安装; 服务器/最小安装不登记这个仓库。
    (
        "[linxira-zeta]\n"
        "SigLevel = Required DatabaseOptional\n"
        "Server = https://linxira-os.github.io/packages/zeta/$arch"
    ),
)


def _enable_target_linxira_repo(root, include_zeta=False):
    """Append the signed Linxira repositories so installed Linxira packages
    remain tracked by linxira-update after first boot. Idempotent, per repo."""
    config_path = Path(root) / "etc/pacman.conf"
    contents = config_path.read_text(encoding="utf-8")
    for section in _TARGET_REPOS:
        name = section.split("\n", 1)[0]
        if name == "[linxira-zeta]" and not include_zeta:
            continue
        if re.search(rf"(?m)^{re.escape(name)}\s*$", contents):
            continue
        if not contents.endswith("\n"):
            contents += "\n"
        contents = contents + "\n" + section + "\n"
    config_path.write_text(contents, encoding="utf-8")


def _enable_pacman_fetch(root):
    """Route target downloads through linxira-pacman-fetch when the update
    package shipped it.  The adapter probes GitHub accelerators and resumes
    partial files; leaving XferCommand unset would make the first boot fall
    back to the same stalled direct connection."""
    if not (Path(root) / "usr/bin/linxira-pacman-fetch").is_file():
        return
    config_path = Path(root) / "etc/pacman.conf"
    contents = config_path.read_text(encoding="utf-8")
    if re.search(r"(?m)^\s*XferCommand\s*=", contents):
        return
    if "[options]" not in contents:
        return
    contents = contents.replace(
        "[options]",
        "[options]\nXferCommand = /usr/bin/linxira-pacman-fetch %u %o",
        1,
    )
    config_path.write_text(contents, encoding="utf-8")


def _normalize_os_release(root):
    """Make /etc/os-release a symlink to /usr/lib/os-release.

    pacstrap 的目标里 /etc/os-release 可能缺失; 品牌脚本写 /etc/os-release,
    于是 /usr/lib/os-release 保持 Arch 原文, 安装器断言失败(实际事故:
    2026.10.27 ISO 在最后一步报 "os-release branding did not apply")。
    """
    etc_release = Path(root) / "etc/os-release"
    lib_release = Path(root) / "usr/lib/os-release"
    if etc_release.is_symlink():
        return
    if etc_release.is_file() and not lib_release.is_file():
        lib_release.parent.mkdir(parents=True, exist_ok=True)
        lib_release.write_bytes(etc_release.read_bytes())
    if etc_release.exists() or etc_release.is_symlink():
        etc_release.unlink()
    if lib_release.is_file():
        etc_release.parent.mkdir(parents=True, exist_ok=True)
        etc_release.symlink_to("../usr/lib/os-release")


def _repair_branded_os_release(root):
    """sed -i 会把 /etc/os-release 符号链接替换成普通文件, 真实文件仍是 Arch。

    品牌脚本成功后, 若 /usr/lib/os-release 未变而 /etc/os-release 已品牌化,
    把内容回写真实文件并恢复符号链接。
    """
    marker = 'PRETTY_NAME="Linxira OS"'
    etc_release = Path(root) / "etc/os-release"
    lib_release = Path(root) / "usr/lib/os-release"
    if lib_release.is_file() and marker in lib_release.read_text(encoding="utf-8"):
        branded = lib_release
    elif etc_release.is_file() and marker in etc_release.read_text(encoding="utf-8"):
        lib_release.parent.mkdir(parents=True, exist_ok=True)
        lib_release.write_bytes(etc_release.read_bytes())
        branded = lib_release
    else:
        return
    if not etc_release.is_symlink():
        if etc_release.exists():
            etc_release.unlink()
        etc_release.parent.mkdir(parents=True, exist_ok=True)
        etc_release.symlink_to("../usr/lib/os-release")


def _apply_branding(root, minimal_baseline):
    """Apply Linxira OS branding in the target.

    linxira-hooks 与 filesystem 同批 pacstrap 安装, pacman 不会执行同一事务里
    新装包带来的 hook; 不显式调用, 装完的系统仍显示 "Arch Linux"。
    """
    if minimal_baseline:
        return None
    script = Path(root) / "usr/share/libalpm/scripts/linxira-branding"
    if not script.is_file():
        return None
    _normalize_os_release(root)
    error = _run_with_retries(
        ["arch-chroot", root, "/usr/share/libalpm/scripts/linxira-branding"],
        "Linxira OS branding",
        1,
    )
    if error:
        return error
    _repair_branded_os_release(root)
    os_release = Path(root) / "usr/lib/os-release"
    if os_release.is_file() and 'PRETTY_NAME="Linxira OS"' not in os_release.read_text(
        encoding="utf-8"
    ):
        return "os-release branding did not apply"
    return None


def _pacstrap_command(pacman_config, root, packages):
    return [
        "pacstrap",
        "-C",
        pacman_config,
        "-K",
        root,
        *packages,
    ]


def _pacstrap_commands(pacman_config, root, baseline_packages, selected_packages):
    commands = [_pacstrap_command(pacman_config, root, baseline_packages)]
    if selected_packages:
        commands.append(_pacstrap_command(pacman_config, root, selected_packages))
    return commands


def _online_sync_command(root, timeout_seconds):
    return [
        "arch-chroot",
        root,
        "/usr/bin/timeout",
        "--foreground",
        str(timeout_seconds),
        "/usr/bin/pacman",
        "-Syyu",
        "--noconfirm",
    ]


def _online_install_command(root, packages, timeout_seconds):
    return [
        "arch-chroot",
        root,
        "/usr/bin/timeout",
        "--foreground",
        str(timeout_seconds),
        "/usr/bin/pacman",
        "-S",
        "--needed",
        "--noconfirm",
        *packages,
    ]


def _remove_offline_repo(root):
    # Offline package source is only needed during installation. Remove it from
    # the installed system so users do not carry ~2.2G of redundant .zst files.
    offline_dir = Path(root) / "opt/linxira/offline-repo"
    if offline_dir.is_dir():
        shutil.rmtree(offline_dir, ignore_errors=True)


def _validate_online_target(root):
    root_path = Path(root)
    config_path = root_path / "etc/pacman.conf"
    mirrorlist_path = root_path / "etc/pacman.d/mirrorlist"
    keyring_path = root_path / "etc/pacman.d/gnupg/pubring.gpg"
    config = config_path.read_text(encoding="utf-8")
    mirrorlist = mirrorlist_path.read_text(encoding="utf-8")
    if "linxira-offline" in config:
        raise ValueError("target pacman configuration retains the offline repository")
    _remove_offline_repo(root)
    for repository in ("core", "extra"):
        if not re.search(rf"(?m)^\[{re.escape(repository)}\]\s*$", config):
            raise ValueError("target pacman configuration is missing official repository: " + repository)
    if not re.search(r"(?m)^\s*Server\s*=\s*\S+", mirrorlist):
        raise ValueError("target pacman mirrorlist has no enabled server")
    if not keyring_path.is_file() or keyring_path.stat().st_size == 0:
        raise ValueError("target pacman keyring is not initialized")


def _rank_target_mirrors(root, timeout_seconds):
    mirrorlist = Path(root) / "etc/pacman.d/mirrorlist"
    ranked = mirrorlist.with_name("mirrorlist.linxira-ranked")
    original = mirrorlist.read_bytes()
    ranked.unlink(missing_ok=True)
    error = _run_with_retries(
        [
            "/usr/bin/reflector",
            "--protocol",
            "https",
            "--latest",
            "20",
            "--sort",
            "rate",
            "--save",
            str(ranked),
        ],
        "official mirror ranking",
        attempts=1,
        timeout_seconds=timeout_seconds,
    )
    try:
        contents = ranked.read_text(encoding="utf-8")
    except OSError:
        contents = ""
    if error or not re.search(r"(?m)^\s*Server\s*=\s*https://\S+", contents):
        ranked.unlink(missing_ok=True)
        mirrorlist.write_bytes(original)
        libcalamares.utils.debug(
            "linxirapacstrap: mirror ranking failed; retaining the original mirrorlist"
        )
        return
    ranked.replace(mirrorlist)
    libcalamares.utils.debug("linxirapacstrap: target mirrorlist ranked with reflector")


def _reachable_mirror_servers(mirrorlist_text, connect_timeout=8, maximum=8):
    servers = re.findall(r"(?m)^\s*Server\s*=\s*(\S+)", mirrorlist_text)
    reachable = []
    for server in servers:
        parts = urlsplit(server)
        host = parts.hostname
        port = parts.port or (443 if parts.scheme == "https" else 80)
        if not host:
            continue
        try:
            with socket.create_connection((host, port), timeout=connect_timeout):
                pass
            reachable.append(server)
        except OSError:
            libcalamares.utils.debug("linxirapacstrap: mirror unreachable: " + server)
        if len(reachable) >= maximum:
            break
    return reachable


def _filter_reachable_mirrors(root, connect_timeout=12, maximum=8):
    mirrorlist = Path(root) / "etc/pacman.d/mirrorlist"
    original = mirrorlist.read_bytes()
    text = original.decode("utf-8", errors="replace")
    servers = re.findall(r"(?m)^\s*Server\s*=\s*(\S+)", text)
    if not servers:
        return 0
    reachable = _reachable_mirror_servers(text, connect_timeout, maximum)
    if not reachable:
        # 2026-08-13 修复: 官方镜像池对国内网络可能全部超时(connect 8s 内不可达),
        # 导致"明明有网却把在线软件推迟到正式系统后安装"。追加中国镜像 fallback
        # 重测: 任一可达则写回 mirrorlist, 在线软件立即安装。
        fallback_text = "\n".join("Server = " + server for server in FALLBACK_MIRRORS) + "\n"
        reachable = _reachable_mirror_servers(fallback_text, connect_timeout, maximum)
        if reachable:
            mirrorlist.write_text(
                "\n".join("Server = " + server for server in reachable) + "\n",
                encoding="utf-8",
            )
            libcalamares.utils.debug(
                "linxirapacstrap: official mirror pool unreachable; fallback to %d CN mirror(s)"
                % len(reachable)
            )
            return len(reachable)
        libcalamares.utils.debug("linxirapacstrap: no reachable mirror; leaving the list untouched")
        return 0
    if len(reachable) == len(servers):
        return len(reachable)
    mirrorlist.write_text(
        "\n".join("Server = " + server for server in reachable) + "\n",
        encoding="utf-8",
    )
    libcalamares.utils.debug(
        "linxirapacstrap: filtered mirrorlist to %d reachable server(s)" % len(reachable)
    )
    return len(reachable)


def _defer_online_items(result):
    result = dict(result)
    deferred = set(result.get("onlineSatisfiedLeafIds", []))
    if not deferred:
        return result
    result["satisfiedItems"] = [
        item for item in result["satisfiedItems"] if item not in deferred
    ]
    result["pendingItems"] = sorted(set(result["pendingItems"]) | deferred)
    result["onlinePackages"] = []
    return result


def _input_method_packages_for_locale(baseline_packages, installer_locale):
    """2026-11-30: 输入法按安装语言 —— 仅中文(zh_*)保留 Fcitx5 + Rime 组;
    其余语言过滤。Calamares locale 模块将选择写入
    globalStorage["locale"] (如 zh_CN.UTF-8)。"""
    if not isinstance(installer_locale, str) or installer_locale.startswith("zh"):
        return baseline_packages
    filtered = [
        p for p in baseline_packages
        if not p.startswith(("fcitx", "rime-"))
    ]
    if len(filtered) != len(baseline_packages):
        libcalamares.utils.debug(
            "linxirapacstrap: non-Chinese locale; skipping Fcitx5/Rime input method packages"
        )
    return filtered


def _configure_chinese_input_method(root, installer_locale):
    """2026-11-30: 中文 locale 预配置输入法运行环境:
    - /etc/environment: X11 IM 变量 (GTK_IM_MODULE/QT_IM_MODULE/XMODIFIERS)
    - /etc/skel/.config/fcitx5/profile: 只启用 Rime, 不预装/不写入 Pinyin。
      Fcitx5 Pinyin 需要时由用户自行安装。
    - /etc/skel/.config/fcitx5/config: 中文安装默认激活输入法, 避免新用户
      登录后仍停在 keyboard-us / inactive 状态。
    - /etc/skel/.local/share/fcitx5/rime/default.custom.yaml: 简体 Luna
      Pinyin 方案 (luna_pinyin_simp), 首次登录由 Rime 部署。
    仅在 Fcitx5 + Rime 组随 zh locale 安装时生效; 失败仅警告不中断安装。"""
    if not isinstance(installer_locale, str) or not installer_locale.startswith("zh"):
        return
    try:
        environment = os.path.join(root, "etc/environment")
        os.makedirs(os.path.dirname(environment), exist_ok=True)
        additions = [
            "GTK_IM_MODULE=fcitx",
            "QT_IM_MODULE=fcitx",
            "XMODIFIERS=@im=fcitx",
        ]
        existing = set()
        try:
            with open(environment, encoding="utf-8") as handle:
                existing = {line.strip() for line in handle}
        except OSError:
            pass
        with open(environment, "a", encoding="utf-8") as handle:
            for line in additions:
                if line not in existing:
                    handle.write(line + "\n")
        profile = os.path.join(root, "etc/skel/.config/fcitx5/profile")
        os.makedirs(os.path.dirname(profile), exist_ok=True)
        with open(profile, "w", encoding="utf-8") as handle:
            handle.write(
                "[Groups/0]\n"
                "Name=Default\n"
                "Default Layout=us\n"
                "DefaultIM=rime\n"
                "\n"
                "[Groups/0/Items/0]\n"
                "Name=keyboard-us\n"
                "Layout=\n"
                "\n"
                "[Groups/0/Items/1]\n"
                "Name=rime\n"
                "Layout=\n"
            )
        config = os.path.join(root, "etc/skel/.config/fcitx5/config")
        with open(config, "w", encoding="utf-8") as handle:
            handle.write(
                "[Behavior]\n"
                "ActiveByDefault=True\n"
            )
        rime_dir = os.path.join(root, "etc/skel/.local/share/fcitx5/rime")
        os.makedirs(rime_dir, exist_ok=True)
        with open(os.path.join(rime_dir, "default.custom.yaml"), "w", encoding="utf-8") as handle:
            handle.write(
                "patch:\n"
                "  schema_list:\n"
                "    - schema: luna_pinyin_simp\n"
            )
        libcalamares.utils.debug(
            "linxirapacstrap: preconfigured fcitx5 (Rime only) for zh locale"
        )
    except OSError as error:
        libcalamares.utils.warning(
            "linxirapacstrap: fcitx5 preconfiguration failed (will configure manually): " + str(error)
        )


ESP_MOUNTPOINT = "boot/efi"
PARTITION_SUFFIX = re.compile(r"^(?P<disk>nvme\d+n\d+|mmcblk\d+|loop\d+)p\d+$")
SIMPLE_DISK = re.compile(r"^(?P<disk>[a-zA-Z]+)\d+$")


def _findmnt_source(path):
    try:
        result = subprocess.run(
            ["findmnt", "-no", "SOURCE", "--target", str(path)],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    source = result.stdout.strip().splitlines()[0] if result.stdout.strip() else ""
    return source.split("[")[0] or None


def _parent_disk_name(device):
    """sda2 -> sda, nvme0n1p2 -> nvme0n1, mmcblk0p1 -> mmcblk0."""
    name = os.path.basename(device)
    match = PARTITION_SUFFIX.match(name) or SIMPLE_DISK.match(name)
    return match.group("disk") if match else name


def _read_first_line(path):
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _target_disk_error(root, source=None, live_source=None, sysfs_root="/sys"):
    """拒绝把系统装进可移动/U 盘, 或装到当前 live 介质所在的盘。"""
    source = source if source is not None else _findmnt_source(root)
    if not source:
        return None  # 无法判定时不阻断, 避免误伤
    device = os.path.basename(source)
    disk = _parent_disk_name(device)
    sys_block = Path(sysfs_root) / "block" / disk
    removable = _read_first_line(sys_block / "removable")
    model = _read_first_line(sys_block / "device" / "model") or disk
    if removable == "1":
        return (
            "目标磁盘是可移动设备 (target disk is removable)",
            f"{source} 挂在 {model} 上, 系统不能安装到 U 盘/移动硬盘。请选择内置 SSD/HDD。",
        )
    live_source = live_source if live_source is not None else _findmnt_source("/run/archiso/bootmnt")
    if live_source:
        live_disk = _parent_disk_name(live_source)
        if live_disk == disk:
            return (
                "目标磁盘就是启动介质 (target disk is the live medium)",
                f"{source} 与安装介质同在一块盘上。请换一块盘安装, 否则会覆盖安装介质。",
            )
    return None

MIB = 1024 * 1024
ESP_MIN_TOTAL = 64 * MIB
ESP_MIN_FREE_GRUB = 32 * MIB
ESP_MIN_TOTAL_KERNEL_IN_ESP = 900 * MIB
ESP_MIN_FREE_KERNEL_IN_ESP = 512 * MIB


def _efi_capacity_error(root, bootloader):
    """ESP 容量硬门禁。

    Windows 的 ESP 默认只有 100–128 MiB。GRUB 只写几 MB，但 systemd-boot / rEFInd
    会把内核与 initramfs 放进 ESP（数 GB 级需求）。空间不够必须在动磁盘之前拒绝,
    不能赌。
    """
    esp = Path(root) / ESP_MOUNTPOINT
    if not esp.is_dir():
        return (
            "EFI 分区未挂载 (EFI system partition is not mounted)",
            "UEFI 安装需要一个 FAT32 的 ESP 挂载到 /boot/efi。",
        )
    stats = os.statvfs(esp)
    total = stats.f_frsize * stats.f_blocks
    free = stats.f_frsize * stats.f_bavail
    if total < ESP_MIN_TOTAL:
        return (
            "ESP 容量过小 (EFI system partition is too small)",
            f"ESP 共 {total // MIB} MiB，至少需要 {ESP_MIN_TOTAL // MIB} MiB。",
        )
    if bootloader in ("systemd-boot", "refind"):
        if total < ESP_MIN_TOTAL_KERNEL_IN_ESP or free < ESP_MIN_FREE_KERNEL_IN_ESP:
            return (
                "ESP 容量不足 (not enough room for kernels in the ESP)",
                f"{bootloader} 需要 ESP ≥ {ESP_MIN_TOTAL_KERNEL_IN_ESP // MIB} MiB 且剩余 "
                f"≥ {ESP_MIN_FREE_KERNEL_IN_ESP // MIB} MiB；当前共 {total // MIB} MiB、"
                f"剩余 {free // MIB} MiB。请改选 GRUB 或重建更大的 ESP。",
            )
    elif free < ESP_MIN_FREE_GRUB:
        return (
            "ESP 剩余空间不足 (not enough free space on the ESP)",
            f"GRUB 至少需要 {ESP_MIN_FREE_GRUB // MIB} MiB 可用空间；当前剩余 {free // MIB} MiB。",
        )
    return None


def run():
    root = libcalamares.globalstorage.value("rootMountPoint")
    config = libcalamares.job.configuration or {}
    pacman_config = config.get("pacmanConfig")
    repository = config.get("repositoryPath")
    manifest = config.get("packageManifest")
    candidate_manifest = config.get("candidateManifest")
    desktop_extras_manifest = config.get("desktopExtrasManifest")

    if not root or not os.path.ismount(root):
        return "Target is not mounted", "The target root mount is unavailable."
    # 只有 UEFI 安装才有 ESP; BIOS/legacy 跳过容量门禁。
    disk_error = _target_disk_error(root)
    if disk_error:
        return disk_error
    if (libcalamares.globalstorage.value("firmwareType") or "") == "efi":
        bootloader = libcalamares.globalstorage.value("packagechooser_bootloader") or "grub"
        capacity_error = _efi_capacity_error(root, bootloader)
        if capacity_error:
            return capacity_error
    if not pacman_config or not os.path.isfile(pacman_config):
        return "Offline configuration is missing", str(pacman_config)
    if not repository or not os.path.isdir(repository):
        return "Offline repository is missing", str(repository)
    if not manifest or not os.path.isfile(manifest):
        return "Target package list is missing", str(manifest)
    if not candidate_manifest or not os.path.isfile(candidate_manifest):
        return "Offline candidate package list is missing", str(candidate_manifest)
    if not desktop_extras_manifest or not os.path.isfile(desktop_extras_manifest):
        return "Desktop extras package list is missing", str(desktop_extras_manifest)
    desktop_extras_desktops = config.get("desktopExtrasDesktops")
    if (
        not isinstance(desktop_extras_desktops, list)
        or not desktop_extras_desktops
        or not all(isinstance(item, str) and item for item in desktop_extras_desktops)
    ):
        return (
            "Desktop extras selection is invalid",
            "desktopExtrasDesktops must be a non-empty string list.",
        )

    try:
        baseline_packages = _manifest(manifest)
        candidate_packages = _manifest(candidate_manifest)
        desktop_extras_packages = _manifest(desktop_extras_manifest)
        microcode = _microcode_package()
        if microcode:
            baseline_packages.append(microcode)
        # 2026-11-30: 输入法按安装语言安装 —— 仅中文(zh_*)安装
        # Fcitx5 + Rime 组; 非中文 locale 从 baseline 过滤
        # (离线闭包仍含, 体积策略不变)。Fcitx5 Pinyin 保留为备选。
        # Calamares locale 模块将选择写入 globalStorage["locale"] (如 zh_CN.UTF-8)。
        installer_locale = libcalamares.globalstorage.value("locale")
        baseline_packages = _input_method_packages_for_locale(baseline_packages, installer_locale)
        # 2026-09-20: 可选最小基线清单 —— 选择「纯 Arch 最小安装」时替换基线
        minimal_baseline = None
        minimal_manifest = config.get("minimalPackageManifest")
        if minimal_manifest and os.path.isfile(minimal_manifest):
            minimal_baseline = _manifest(minimal_manifest)
        result = _catalog_selection(
            config,
            baseline_packages,
            candidate_packages,
            minimal_baseline,
            desktop_extras_packages,
            desktop_extras_desktops,
        )
        if result.get("minimalBaseline"):
            # 回执与后续流程必须记录"实际安装"的基线
            baseline_packages = result["baselinePackages"]
        else:
            # Zeta 是桌面附加套件, 以实际安装基线记录; 服务器/最小安装保持为空。
            baseline_packages.extend(result.get("desktopExtrasPackages", []))
            # fcitx5 预配置仅对标准基线有意义; 纯 Arch 最小安装无输入法包
            _configure_chinese_input_method(root, installer_locale)
        # 2026-09-27: 按引导器选择补装包 —— 必须在最小基线切换之后追加,
        # 否则纯 Arch 最小安装(基线整体替换)会把这个包丢掉。
        bootloader_choice = str(
            libcalamares.globalstorage.value("packagechooser_bootloader") or "grub"
        )
        bootloader_package = BOOTLOADER_PACKAGES.get(bootloader_choice)
        if bootloader_package and bootloader_package not in baseline_packages:
            baseline_packages.append(bootloader_package)
        retry_count = config.get("retryCount", 3)
        if type(retry_count) is not int or not 1 <= retry_count <= 5:
            raise ValueError("retryCount must be an integer from 1 through 5")
        mirror_rank_timeout = config.get("mirrorRankTimeoutSeconds", 120)
        if type(mirror_rank_timeout) is not int or not 30 <= mirror_rank_timeout <= 300:
            raise ValueError("mirrorRankTimeoutSeconds must be an integer from 30 through 300")
        online_transaction_timeout = config.get("onlineTransactionTimeoutSeconds", 600)
        if type(online_transaction_timeout) is not int or not 300 <= online_transaction_timeout <= 1800:
            raise ValueError(
                "onlineTransactionTimeoutSeconds must be an integer from 300 through 1800"
            )
        online_transaction_attempts = config.get("onlineTransactionAttempts", 1)
        if type(online_transaction_attempts) is not int or not 1 <= online_transaction_attempts <= 2:
            raise ValueError("onlineTransactionAttempts must be an integer from 1 through 2")
        online_sync_timeout = config.get("onlineSyncTimeoutSeconds", 300)
        if type(online_sync_timeout) is not int or not 60 <= online_sync_timeout <= 600:
            raise ValueError("onlineSyncTimeoutSeconds must be an integer from 60 through 600")
        online_sync_attempts = config.get("onlineSyncAttempts", 2)
        if type(online_sync_attempts) is not int or not 1 <= online_sync_attempts <= 3:
            raise ValueError("onlineSyncAttempts must be an integer from 1 through 3")
        online_connect_timeout = config.get("onlineConnectTimeoutSeconds", 8)
        if type(online_connect_timeout) is not int or not 2 <= online_connect_timeout <= 30:
            raise ValueError(
                "onlineConnectTimeoutSeconds must be an integer from 2 through 30"
            )
    except (OSError, TypeError, UnicodeDecodeError, ValueError, json.JSONDecodeError) as error:
        return "Software selection is invalid", str(error)

    selected_packages = result["selectedPackages"]
    for command in _pacstrap_commands(
        pacman_config, root, baseline_packages, selected_packages
    ):
        error = _run_with_retries(command, "offline pacstrap", retry_count)
        if error:
            return "Package installation failed", error

    # Offline package source is only needed during pacstrap. Remove it for every
    # install (pure offline included), independent of whether online packages exist.
    _remove_offline_repo(root)

    # linxira-hooks 与 filesystem 在同一个 pacstrap 事务里安装, pacman 不会在
    # 该事务内执行新装包带来的 hook —— 必须显式跑一次品牌脚本, 否则装完系统
    # /etc/os-release 仍是 "Arch Linux"。纯 Arch 最小安装保持原样。
    branding_error = _apply_branding(root, result.get("minimalBaseline", False))
    if branding_error:
        return "Target configuration could not be finalized", branding_error

    try:
        _enable_target_multilib(root)
        if result["onlinePackages"]:
            _validate_online_target(root)
    except (OSError, ValueError) as error:
        return "Target configuration could not be finalized", str(error)

    # 2026-09-21 产品决策: 中文安装 -> 国内镜像优先 + Flathub 国内源预置;
    # 与在线包是否存在无关(同样影响安装后用户自己的 pacman/flatpak 使用)。
    if (installer_locale or "").startswith("zh"):
        mirrorlist_path = Path(root) / "etc/pacman.d/mirrorlist"
        mirrorlist_path.write_text(
            "\n".join("Server = " + s for s in FALLBACK_MIRRORS) + "\n",
            encoding="utf-8",
        )
        remote_dir = Path(root) / "etc/flatpak/remotes.d"
        remote_dir.mkdir(parents=True, exist_ok=True)
        remote_repo = Path("/etc/calamares/flatpak/flathub.flatpakrepo")
        if remote_repo.is_file():
            shutil.copyfile(remote_repo, remote_dir / "flathub.flatpakrepo")

    if result["onlinePackages"]:
        if not (installer_locale or "").startswith("zh"):
            _rank_target_mirrors(root, mirror_rank_timeout)
        reachable = _filter_reachable_mirrors(root, online_connect_timeout)
        if not reachable:
            libcalamares.utils.warning(
                "linxirapacstrap: no reachable official mirror; skipping online packages (will offer completion after first boot)"
            )
            result = _defer_online_items(result)
        else:
            try:
                _validate_online_target(root)
            except (OSError, ValueError) as error:
                libcalamares.utils.warning(
                    "linxirapacstrap: online target validation failed; skipping online packages: "
                    + str(error)
                )
                result = _defer_online_items(result)
            else:
                sync_error = _run_with_retries(
                    _online_sync_command(root, online_sync_timeout),
                    "official repository database synchronization",
                    online_sync_attempts,
                    timeout_seconds=online_sync_timeout,
                )
                if sync_error:
                    libcalamares.utils.warning(
                        "linxirapacstrap: database synchronization failed; skipping online packages: "
                        + sync_error
                    )
                    result = _defer_online_items(result)
                else:
                    command = _online_install_command(
                        root, result["onlinePackages"], online_transaction_timeout
                    )
                    error = _run_with_retries(
                        command,
                        "target official repository package installation",
                        online_transaction_attempts,
                        timeout_seconds=online_transaction_timeout,
                    )
                    if error:
                        libcalamares.utils.warning(
                            "linxirapacstrap: online package installation failed; skipping online packages: "
                            + error
                        )
                        result = _defer_online_items(result)

    # 在线事务只在官方 core/extra/multilib 上进行, 排除官方 [linxira] 仓库,
    # 避免安装期 sync 依赖 linxira-os.github.io 的可达性. 事务完成后才写入
    # [linxira], 供首启后的 linxira-update 跟踪自建包.
    # 2026-09-20: 「纯 Arch 最小安装」不启用 [linxira] 仓库/预同步 —— 纯原生。
    if not result.get("minimalBaseline"):
        try:
            _enable_target_linxira_repo(
                root,
                include_zeta=bool(result.get("desktopExtrasPackages")),
            )
            _enable_pacman_fetch(root)
        except (OSError, ValueError) as error:
            return "Target configuration could not be finalized", str(error)

        # 2026-08-13: 预同步 [linxira] 仓库 db, 使装完系统后 linxira-update 首次检查
        # 即可识别自建包归属(否则包被判 foreign, 报 "No configured pacman repository")。
        # 失败不致命: 首次 linxira-update 会重试; 仅记 warning 不中断安装。
        linxira_db_error = _run_with_retries(
            [
                "arch-chroot",
                root,
                "/usr/bin/pacman",
                "-Sy",
                "--noconfirm",
            ],
            "linxira repository database synchronization",
            attempts=1,
            timeout_seconds=180,
        )
        if linxira_db_error:
            libcalamares.utils.warning(
                "linxirapacstrap: [linxira] database sync failed (will retry on first update): "
                + linxira_db_error
            )

    try:
        _write_receipt(
            root,
            result,
            baseline_packages,
            selected_packages + result["onlinePackages"],
        )
    except OSError as error:
        return "Target configuration could not be finalized", str(error)

    try:
        _write_pending_install(root, result, config.get("catalogPath"))
    except (OSError, ValueError, json.JSONDecodeError) as error:
        return "Pending install queue could not be finalized", str(error)

    libcalamares.job.setprogress(1.0)
    return None
