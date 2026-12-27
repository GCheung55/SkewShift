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
