"""Unit and persistence tests for skewshift.profile_store."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from skewshift.profile_store import (
    DEFAULT_GLOBAL_SETTINGS,
    PROFILES_FILENAME,
    SCHEMA_VERSION,
    ProfileStore,
    ProfileStoreError,
)


def _diag_profile(
    *,
    ac: float | None = 141.52,
    bd: float | None = 141.30,
    ad: float | None = 100.01,
) -> dict:
    return {
        "input_mode": "diagonal",
        "measurements": {
            "xy": {"ac": ac, "bd": bd, "ad": ad},
            "xz": None,
            "yz": None,
        },
    }


def test_missing_file_returns_defaults_without_creating_file(tmp_path: Path) -> None:
    store = ProfileStore(tmp_path)
    data = store.load()

    assert data == {
        "schema_version": SCHEMA_VERSION,
        "global_settings": DEFAULT_GLOBAL_SETTINGS,
        "profiles": {},
    }
    assert store.list_profile_names() == []
    assert store.get_profile("nonexistent") is None
    assert not (tmp_path / PROFILES_FILENAME).exists()


def test_upsert_diagonal_angle_and_tangent_profiles_atomic(tmp_path: Path) -> None:
    store = ProfileStore(tmp_path)

    store.upsert_profile("  X1C-Workshop  ", _diag_profile(ac=141.52, bd=141.30, ad=100.01))
    diag = store.get_profile("X1C-Workshop")
    assert diag is not None
    assert diag["input_mode"] == "diagonal"
    assert math.isclose(diag["factors"]["s_xy"], 0.001556, abs_tol=1e-5)
    assert diag["factors"]["s_xz"] == 0.0
    assert diag["factors"]["s_yz"] == 0.0
    assert diag["updated_at"].endswith("Z")

    store.upsert_profile(
        "Voron-Angle",
        {
            "input_mode": "angle",
            "angles_deg": {"xy": 0.25, "xz": -0.1, "yz": None},
        },
    )
    angle_prof = store.get_profile("Voron-Angle")
    assert angle_prof is not None
    assert math.isclose(angle_prof["factors"]["s_xy"], math.tan(math.radians(0.25)), rel_tol=1e-12)
    assert math.isclose(angle_prof["factors"]["s_xz"], math.tan(math.radians(-0.1)), rel_tol=1e-12)
    assert angle_prof["factors"]["s_yz"] == 0.0

    store.upsert_profile(
        "CoreXY-Tangent",
        {
            "input_mode": "tangent",
            "factors": {"s_xy": 0.002, "s_xz": -0.0015, "s_yz": 0.001},
        },
    )
    assert store.list_profile_names() == ["CoreXY-Tangent", "Voron-Angle", "X1C-Workshop"]

    # Ensure atomic writes leave no leftover temp files.
    leftovers = [p.name for p in tmp_path.iterdir() if p.name != PROFILES_FILENAME]
    assert leftovers == []


def test_rename_and_delete_profiles(tmp_path: Path) -> None:
    store = ProfileStore(tmp_path)
    store.upsert_profile("OldName", _diag_profile(ad=None))
    store.upsert_profile("OtherName", _diag_profile(ac=141.42, bd=141.42, ad=None))

    with pytest.raises(ProfileStoreError, match="already exists"):
        store.upsert_profile("OtherName", _diag_profile(), previous_name="OldName")

    with pytest.raises(ProfileStoreError, match="already exists"):
        store.upsert_profile("OtherName", _diag_profile(), allow_overwrite=False)

    store.upsert_profile(
        "RenamedName", _diag_profile(ac=141.6, bd=141.2, ad=None), previous_name="OldName"
    )
    assert store.get_profile("OldName") is None
    assert store.get_profile("RenamedName") is not None

    with pytest.raises(ProfileStoreError, match="does not exist"):
        store.delete_profile("MissingName")

    store.delete_profile("RenamedName")
    assert store.list_profile_names() == ["OtherName"]


def test_save_global_settings_and_validation_rejections(tmp_path: Path) -> None:
    store = ProfileStore(tmp_path)
    updated = store.save_global_settings(
        {
            "arc_tolerance_mm": 0.02,
            "arc_min_segment_mm": 0.1,
            "out_of_bounds_policy": "log",
            "allow_firmware_skew_coexistence": True,
        }
    )
    assert updated["global_settings"]["out_of_bounds_policy"] == "log"
    assert updated["global_settings"]["allow_firmware_skew_coexistence"] is True

    # "clamp" was removed from spec and must be rejected.
    with pytest.raises(ProfileStoreError, match="out_of_bounds_policy"):
        store.save_global_settings({"out_of_bounds_policy": "clamp"})

    with pytest.raises(ProfileStoreError, match="arc_tolerance_mm"):
        store.save_global_settings({"arc_tolerance_mm": 0.0005})

    with pytest.raises(ProfileStoreError, match="arc_min_segment_mm"):
        store.save_global_settings({"arc_min_segment_mm": 2.0})

    with pytest.raises(ProfileStoreError, match="boolean"):
        store.save_global_settings({"allow_firmware_skew_coexistence": "yes"})  # type: ignore[dict-item]

    # Partial diagonal measurements or invalid >5 deg angles must raise ProfileStoreError.
    with pytest.raises(ProfileStoreError, match="requires both 'ac' and 'bd'"):
        store.upsert_profile("BadDiag", _diag_profile(ac=141.5, bd=None, ad=100.0))

    with pytest.raises(ProfileStoreError, match="exceeds maximum"):
        store.upsert_profile("BadAngle", {"input_mode": "angle", "angles_deg": {"xy": 5.5}})

    with pytest.raises(ProfileStoreError, match="between 1 and 80"):
        store.upsert_profile("   ", _diag_profile())


@pytest.mark.parametrize(
    "raw_payload",
    [
        "{broken json...",
        json.dumps(
            {"schema_version": 2, "global_settings": DEFAULT_GLOBAL_SETTINGS, "profiles": {}}
        ),
        json.dumps(
            {"schema_version": "1", "global_settings": DEFAULT_GLOBAL_SETTINGS, "profiles": {}}
        ),
        json.dumps(
            {"schema_version": True, "global_settings": DEFAULT_GLOBAL_SETTINGS, "profiles": {}}
        ),
        json.dumps(
            {
                "schema_version": 1,
                "global_settings": {"out_of_bounds_policy": "clamp"},
                "profiles": {},
            }
        ),
    ],
)
def test_corrupt_or_unsupported_schema_is_preserved_without_overwrite(
    tmp_path: Path, raw_payload: str
) -> None:
    target = tmp_path / PROFILES_FILENAME
    target.write_text(raw_payload, encoding="utf-8")
    store = ProfileStore(tmp_path)

    with pytest.raises(ProfileStoreError):
        store.load()
    with pytest.raises(ProfileStoreError):
        store.upsert_profile("NewProfile", _diag_profile())
    with pytest.raises(ProfileStoreError):
        store.save_global_settings({"out_of_bounds_policy": "log"})

    # Exact bytes on disk must remain untouched.
    assert target.read_text(encoding="utf-8") == raw_payload


@pytest.mark.parametrize(
    "bad_name",
    [
        "printer-a\nM117 INERT_GCODE_MARKER",
        "printer-a\rM117 INERT_GCODE_MARKER",
        "printer-a\r\nM117 INERT_GCODE_MARKER",
        "printer-a\x00suffix",
        "printer-a\tsuffix",
        "printer-a\x1fsuffix",
        "printer-a\x7fsuffix",
        "printer-a\u0085M117 INERT",
        "printer-a\u2028M117 INERT",
        "printer-a\u2029M117 INERT",
        "\nleading-newline",
        "trailing-newline\n",
    ],
)
def test_profile_name_rejects_control_chars_and_preserves_file_on_load(
    tmp_path: Path, bad_name: str
) -> None:
    store = ProfileStore(tmp_path)
    tangent_profile = {
        "input_mode": "tangent",
        "factors": {"s_xy": 0.001, "s_xz": 0.0, "s_yz": 0.0},
    }

    with pytest.raises(ProfileStoreError, match="control characters"):
        store.upsert_profile(name=bad_name, profile=tangent_profile)

    # Also ensure load() rejects crafted profiles.json without modifying bytes on disk.
    raw_payload = json.dumps(
        {
            "schema_version": SCHEMA_VERSION,
            "global_settings": DEFAULT_GLOBAL_SETTINGS,
            "profiles": {bad_name: tangent_profile},
        }
    )
    target = tmp_path / PROFILES_FILENAME
    target.write_text(raw_payload, encoding="utf-8")

    with pytest.raises(ProfileStoreError, match="control characters"):
        store.load()

    assert target.read_text(encoding="utf-8") == raw_payload


def test_profile_name_preserves_printable_unicode_and_punctuation(tmp_path: Path) -> None:
    store = ProfileStore(tmp_path)
    name = "Voron 2.4 (PLA) — Café #1"
    store.upsert_profile(f"  {name}  ", _diag_profile())
    assert store.list_profile_names() == [name]
    assert store.get_profile(name) is not None


def test_save_global_settings_merges_partial_updates_and_rejects_non_dict(tmp_path: Path) -> None:
    store = ProfileStore(tmp_path)
    store.save_global_settings(
        {
            "arc_tolerance_mm": 0.02,
            "arc_min_segment_mm": 0.1,
            "out_of_bounds_policy": "log",
            "allow_firmware_skew_coexistence": False,
        }
    )
    updated = store.save_global_settings({"allow_firmware_skew_coexistence": True})
    assert updated["global_settings"] == {
        "arc_tolerance_mm": 0.02,
        "arc_min_segment_mm": 0.1,
        "out_of_bounds_policy": "log",
        "allow_firmware_skew_coexistence": True,
    }

    with pytest.raises(ProfileStoreError, match="JSON object"):
        store.save_global_settings("invalid")  # type: ignore[arg-type]


def test_load_accepts_utf8_bom_profiles_json(tmp_path: Path) -> None:
    payload = json.dumps(
        {
            "schema_version": SCHEMA_VERSION,
            "global_settings": DEFAULT_GLOBAL_SETTINGS,
            "profiles": {},
        }
    )
    (tmp_path / PROFILES_FILENAME).write_bytes(b"\xef\xbb\xbf" + payload.encode("utf-8"))
    store = ProfileStore(tmp_path)
    loaded = store.load()
    assert loaded["schema_version"] == SCHEMA_VERSION
    assert loaded["profiles"] == {}


def test_inactive_mode_inputs_retained_when_valid_and_dropped_when_invalid(tmp_path: Path) -> None:
    store = ProfileStore(tmp_path)

    # Saving in angle mode retains valid diagonal measurements while computing from angles_deg.
    store.upsert_profile(
        "DualMode",
        {
            "input_mode": "angle",
            "measurements": {
                "xy": {"ac": 141.52, "bd": 141.30, "ad": 100.01},
                "xz": {"ac": 141.5, "bd": None, "ad": 100.0},  # incomplete -> cleared
                "yz": None,
            },
            "angles_deg": {"xy": 0.25, "xz": None, "yz": None},
        },
    )
    prof = store.get_profile("DualMode")
    assert prof is not None
    assert math.isclose(prof["factors"]["s_xy"], math.tan(math.radians(0.25)), rel_tol=1e-12)
    assert prof["measurements"]["xy"] == {"ac": 141.52, "bd": 141.30, "ad": 100.01}
    assert prof["measurements"]["xz"] == {"ac": None, "bd": None, "ad": None}

    # Saving in diagonal mode retains valid angles_deg while computing from measurements.
    store.upsert_profile(
        "DualMode",
        {
            "input_mode": "diagonal",
            "measurements": {"xy": {"ac": 141.52, "bd": 141.30, "ad": 100.01}},
            "angles_deg": {"xy": 0.25, "xz": 9.0, "yz": None},  # out of range -> cleared
        },
    )
    diag_prof = store.load()["profiles"]["DualMode"]
    assert math.isclose(diag_prof["factors"]["s_xy"], 0.001556, abs_tol=1e-5)
    assert diag_prof["angles_deg"] == {"xy": 0.25, "xz": None, "yz": None}

    # Saving in tangent mode retains both valid blocks; non-dict inactive blocks become empty.
    store.upsert_profile(
        "DualMode",
        {
            "input_mode": "tangent",
            "measurements": {"xy": {"ac": 141.52, "bd": 141.30, "ad": 100.01}},
            "angles_deg": "not-a-dict",  # type: ignore[dict-item]
            "factors": {"s_xy": 0.003, "s_xz": 0.0, "s_yz": 0.0},
        },
    )
    tang_prof = store.get_profile("DualMode")
    assert tang_prof is not None
    assert tang_prof["factors"]["s_xy"] == 0.003
    assert tang_prof["measurements"]["xy"] == {"ac": 141.52, "bd": 141.30, "ad": 100.01}
    assert tang_prof["angles_deg"] == {"xy": None, "xz": None, "yz": None}

    # Non-dict inactive measurements in angle mode falls back to empty without failing save.
    store.upsert_profile(
        "NonDictMeas",
        {
            "input_mode": "angle",
            "measurements": "not-a-dict",  # type: ignore[dict-item]
            "angles_deg": {"xy": 0.1},
        },
    )
    nd_prof = store.get_profile("NonDictMeas")
    assert nd_prof is not None
    assert nd_prof["measurements"]["xy"] == {"ac": None, "bd": None, "ad": None}


def test_case_insensitive_uniqueness_matrix_and_casefold_lookup(tmp_path: Path) -> None:
    from skewshift.profile_store import find_profile_key_casefold

    store = ProfileStore(tmp_path)
    store.upsert_profile("X1C-Demo", _diag_profile(ac=141.52, bd=141.30, ad=100.01))
    store.upsert_profile("Voron-2.4", _diag_profile(ac=141.42, bd=141.42, ad=None))

    # Casefold lookup helper prefers exact match, then falls back to .casefold().
    profiles = store.load()["profiles"]
    assert find_profile_key_casefold(profiles, "X1C-Demo") == "X1C-Demo"
    assert find_profile_key_casefold(profiles, "x1c-demo") == "X1C-Demo"
    assert find_profile_key_casefold(profiles, "missing") is None

    # Create with case collision and allow_overwrite=False is rejected.
    with pytest.raises(ProfileStoreError, match="already exists"):
        store.upsert_profile("x1c-demo", _diag_profile(), allow_overwrite=False)

    # Create with case collision and allow_overwrite=True replaces the existing key cleanly.
    store.upsert_profile(
        "x1c-DEMO",
        _diag_profile(ac=141.60, bd=141.20, ad=100.0),
        allow_overwrite=True,
    )
    assert store.list_profile_names() == ["Voron-2.4", "x1c-DEMO"]
    assert "X1C-Demo" not in store.load()["profiles"]

    # Rename onto a different profile's case variant is rejected; original stays intact.
    with pytest.raises(ProfileStoreError, match="already exists"):
        store.upsert_profile("voron-2.4", _diag_profile(), previous_name="x1c-DEMO")
    assert "x1c-DEMO" in store.load()["profiles"]

    # Case-only self-rename succeeds and removes the old casing key.
    store.upsert_profile(
        "X1C-Demo",
        _diag_profile(ac=141.55, bd=141.25, ad=100.0),
        previous_name="x1c-DEMO",
    )
    assert store.list_profile_names() == ["Voron-2.4", "X1C-Demo"]
    assert "x1c-DEMO" not in store.load()["profiles"]

    # Grandfathered pre-existing case-colliding v1 file loads without crashing,
    # while new writes colliding with other keys are rejected.
    legacy = store.load()
    legacy["profiles"]["x1c-demo"] = _diag_profile(ac=141.42, bd=141.42, ad=None)
    legacy["profiles"]["x1c-demo"]["factors"] = {"s_xy": 0.0, "s_xz": 0.0, "s_yz": 0.0}
    (tmp_path / PROFILES_FILENAME).write_text(json.dumps(legacy), encoding="utf-8")
    loaded = store.load()
    assert "X1C-Demo" in loaded["profiles"] and "x1c-demo" in loaded["profiles"]

    with pytest.raises(ProfileStoreError, match="already exists"):
        store.upsert_profile("VORON-2.4", _diag_profile(), previous_name="X1C-Demo")

    # Missing previous_name raises ProfileStoreError.
    with pytest.raises(ProfileStoreError, match="Cannot rename missing profile"):
        store.upsert_profile("NewName", _diag_profile(), previous_name="DoesNotExist")

    # In-place update (previous_name == name) succeeds without deleting or self-colliding.
    store.upsert_profile(
        "Voron-2.4",
        _diag_profile(ac=141.62, bd=141.22, ad=100.0),
        previous_name="Voron-2.4",
    )
    updated_voron = store.get_profile("Voron-2.4")
    assert updated_voron is not None
    assert updated_voron["measurements"]["xy"] == {"ac": 141.62, "bd": 141.22, "ad": 100.0}

    # Exact-case overwrite (previous_name=None, allow_overwrite=True) updates in place.
    store.upsert_profile(
        "Voron-2.4",
        _diag_profile(ac=141.48, bd=141.36, ad=None),
        allow_overwrite=True,
    )
    overwritten_voron = store.get_profile("Voron-2.4")
    assert overwritten_voron is not None
    assert overwritten_voron["measurements"]["xy"] == {"ac": 141.48, "bd": 141.36, "ad": None}
