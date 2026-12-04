import importlib.util
from pathlib import Path
import unittest


PROFILE_ROOT = Path(__file__).parents[1]
SCRIPT_PATH = PROFILE_ROOT / "scripts/check-catalog-manifests.py"
_spec = importlib.util.spec_from_file_location("check_catalog_manifests", SCRIPT_PATH)
contract = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(contract)


def _catalog(*, plasma_ids=(), cosmic_ids=()):
    return {
        "catalogVersion": 3,
        "release": "test",
        "desktops": [
            {
                "id": "desktop-plasma",
                "artifact": {"ids": list(plasma_ids)},
                "availability": {"offlinePolicy": "included"},
            },
            {
                "id": "desktop-cosmic",
                "artifact": {"ids": list(cosmic_ids)},
                "availability": {"offlinePolicy": "included"},
            },
        ],
        "applications": [],
        "components": [],
    }


class CatalogManifestContractTests(unittest.TestCase):
    def test_missing_sddm_is_reported(self):
        catalog = _catalog(plasma_ids=["plasma-desktop", "sddm"])
        missing = contract.missing_artifacts(
            catalog,
            (
                {"plasma-desktop"},
                set(),
                {"plasma-desktop"},
            ),
        )
        self.assertEqual(missing, [("desktop-plasma", "sddm")])

    def test_packaged_catalog_passes_when_all_manifests_cover_included_ids(self):
        catalog = _catalog(
            plasma_ids=["plasma-desktop", "sddm"],
            cosmic_ids=["cosmic-session"],
        )
        missing = contract.missing_artifacts(
            catalog,
            (
                {"plasma-desktop", "sddm"},
                {"plasma-desktop"},
                {"plasma-desktop", "sddm", "cosmic-session"},
            ),
        )
        self.assertEqual(missing, [])

    def test_stale_desktop_catalog_login_manager_is_reported(self):
        catalog = _catalog(
            plasma_ids=["plasma-desktop", "sddm"],
            cosmic_ids=["cosmic-session", "sddm"],
        )
        self.assertEqual(
            contract.missing_display_managers(catalog),
            [
                ("desktop-plasma", "plasma-login-manager"),
                ("desktop-cosmic", "cosmic-greeter"),
            ],
        )

    def test_current_desktop_catalog_has_expected_login_managers(self):
        catalog = _catalog(
            plasma_ids=["plasma-desktop", "plasma-login-manager"],
            cosmic_ids=["cosmic-session", "cosmic-greeter"],
        )
        self.assertEqual(contract.missing_display_managers(catalog), [])

    def test_online_only_artifacts_are_not_required_offline(self):
        catalog = _catalog(plasma_ids=["plasma-desktop"])
        catalog["applications"] = [
            {
                "id": "linxira-bio-sdk",
                "artifact": {"ids": ["linxira-bio-sdk"]},
                "availability": {"offlinePolicy": "online-only"},
            }
        ]
        missing = contract.missing_artifacts(
            catalog,
            ({"plasma-desktop"}, set(), {"plasma-desktop"}),
        )
        self.assertEqual(missing, [])

    def test_manifest_parser_ignores_comments_and_blank_lines(self):
        with self.subTest("parser"):
            import tempfile

            with tempfile.TemporaryDirectory() as directory:
                manifest = Path(directory) / "packages"
                manifest.write_text(
                    "# package list\n\nplasma-desktop\nsddm  # desktop login\n",
                    encoding="utf-8",
                )
                self.assertEqual(
                    contract.read_manifest(manifest),
                    {"plasma-desktop", "sddm"},
                )

    def test_duplicate_json_keys_are_rejected(self):
        with self.assertRaisesRegex(contract.ContractError, "duplicate JSON key"):
            contract._load_json(
                b'{"catalogVersion":3,"desktops":[],"desktops":[]}', "fixture"
            )

    def test_non_v3_catalog_is_rejected(self):
        with self.assertRaisesRegex(contract.ContractError, "Catalog v3"):
            contract._load_json(b'{"catalogVersion":2}', "fixture")

    def test_headless_included_leaf_may_have_no_artifact_ids(self):
        catalog = _catalog(plasma_ids=[])
        self.assertEqual(
            contract.included_artifacts(catalog),
            [("desktop-plasma", ()), ("desktop-cosmic", ())],
        )

    def test_included_artifact_ids_must_be_strings(self):
        catalog = _catalog(plasma_ids=[])
        catalog["desktops"][0]["artifact"]["ids"] = ["sddm", 3]
        with self.assertRaisesRegex(contract.ContractError, "string list"):
            contract.included_artifacts(catalog)


if __name__ == "__main__":
    unittest.main()
