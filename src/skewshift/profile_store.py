"""Atomic JSON storage and validation for SkewShift calibration profiles."""

from __future__ import annotations

import contextlib
import json
import math
import os
import re
import tempfile
from collections.abc import Mapping
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from skewshift.math_skew import (
    SkewFactors,
    compute_skew_from_angle,
    compute_skew_from_diagonals,
    validate_skew_factors,
)

SCHEMA_VERSION: int = 1
PROFILES_FILENAME: str = "profiles.json"
_PLANES: tuple[str, ...] = ("xy", "xz", "yz")
_INPUT_MODES: frozenset[str] = frozenset({"diagonal", "angle", "tangent"})
_OOB_POLICIES: frozenset[str] = frozenset({"error", "log"})
_PROFILE_NAME_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f\u0085\u2028\u2029]")

DEFAULT_GLOBAL_SETTINGS: dict[str, Any] = {
    "arc_tolerance_mm": 0.01,
    "arc_min_segment_mm": 0.05,
    "out_of_bounds_policy": "error",
    "allow_firmware_skew_coexistence": False,
}


class ProfileStoreError(Exception):
    """Raised when profile storage cannot be loaded, validated, or persisted."""


def find_profile_key_casefold(profiles: Mapping[str, Any], name: str) -> str | None:
    """Return the exact key in `profiles` if present, else the first `.casefold()` match."""
    if name in profiles:
        return name
    folded = name.casefold()
    for key in profiles:
        if key.casefold() == folded:
            return key
    return None


def _utc_timestamp() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _empty_measurements() -> dict[str, dict[str, float | None]]:
    return {plane: {"ac": None, "bd": None, "ad": None} for plane in _PLANES}


def _empty_angles() -> dict[str, float | None]:
    return {plane: None for plane in _PLANES}


def default_store_data() -> dict[str, Any]:
    """Return a fresh schema_version=1 store payload with default settings."""
    return {
        "schema_version": SCHEMA_VERSION,
        "global_settings": deepcopy(DEFAULT_GLOBAL_SETTINGS),
        "profiles": {},
    }


def _require_finite_number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ProfileStoreError(f"{label} must be a finite number, got {value!r}")
    num = float(value)
    if not math.isfinite(num):
        raise ProfileStoreError(f"{label} must be finite, got {value!r}")
    return num


def validate_profile_name(name: Any) -> str:
    """Validate and trim a SkewShift profile name (1..80 printable single-line chars)."""
    if not isinstance(name, str):
        raise ProfileStoreError("Profile name must be a string")
    if _PROFILE_NAME_CONTROL_RE.search(name):
        raise ProfileStoreError("Profile name must not contain control characters or line breaks")
    trimmed = name.strip()
    if not (1 <= len(trimmed) <= 80):
        raise ProfileStoreError("Profile name must be between 1 and 80 characters after trimming")
    return trimmed


def validate_global_settings(settings: Any) -> dict[str, Any]:
    """Validate and normalize `global_settings` according to spec section 4.1."""
    if not isinstance(settings, dict):
        raise ProfileStoreError("global_settings must be a JSON object")

    raw_tol = settings.get("arc_tolerance_mm", DEFAULT_GLOBAL_SETTINGS["arc_tolerance_mm"])
    tol = _require_finite_number(raw_tol, "arc_tolerance_mm")
    if not (0.001 <= tol <= 0.5):
        raise ProfileStoreError(f"arc_tolerance_mm={tol} must be between 0.001 and 0.5 mm")

    raw_min_seg = settings.get("arc_min_segment_mm", DEFAULT_GLOBAL_SETTINGS["arc_min_segment_mm"])
    min_seg = _require_finite_number(raw_min_seg, "arc_min_segment_mm")
    if not (0.01 <= min_seg <= 1.0):
        raise ProfileStoreError(f"arc_min_segment_mm={min_seg} must be between 0.01 and 1.0 mm")

    policy = settings.get("out_of_bounds_policy", DEFAULT_GLOBAL_SETTINGS["out_of_bounds_policy"])
    if not isinstance(policy, str) or policy not in _OOB_POLICIES:
        raise ProfileStoreError(f"out_of_bounds_policy must be 'error' or 'log', got {policy!r}")

    coexist = settings.get(
        "allow_firmware_skew_coexistence",
        DEFAULT_GLOBAL_SETTINGS["allow_firmware_skew_coexistence"],
    )
    if not isinstance(coexist, bool):
        raise ProfileStoreError(
            f"allow_firmware_skew_coexistence must be a boolean, got {coexist!r}"
        )

    return {
        "arc_tolerance_mm": tol,
        "arc_min_segment_mm": min_seg,
        "out_of_bounds_policy": policy,
        "allow_firmware_skew_coexistence": coexist,
    }


def _normalize_diagonal_plane(plane: str, raw_plane: Any) -> tuple[dict[str, float | None], float]:
    if raw_plane is None:
        return {"ac": None, "bd": None, "ad": None}, 0.0
    if not isinstance(raw_plane, dict):
        raise ProfileStoreError(f"measurements.{plane} must be an object or null")

    ac_raw = raw_plane.get("ac")
    bd_raw = raw_plane.get("bd")
    ad_raw = raw_plane.get("ad")

    if ac_raw is None and bd_raw is None and ad_raw is None:
        return {"ac": None, "bd": None, "ad": None}, 0.0

    if ac_raw is None or bd_raw is None:
        raise ProfileStoreError(
            f"measurements.{plane} requires both 'ac' and 'bd' when plane is active"
        )

    ac = _require_finite_number(ac_raw, f"measurements.{plane}.ac")
    bd = _require_finite_number(bd_raw, f"measurements.{plane}.bd")
    ad = _require_finite_number(ad_raw, f"measurements.{plane}.ad") if ad_raw is not None else None

    try:
        factor = compute_skew_from_diagonals(ac, bd, ad)
    except ValueError as exc:
        raise ProfileStoreError(f"Invalid {plane.upper()} measurements: {exc}") from exc

    return {"ac": ac, "bd": bd, "ad": ad}, factor


def _normalize_angle_plane(plane: str, raw_angle: Any) -> tuple[float | None, float]:
    if raw_angle is None:
        return None, 0.0
    angle = _require_finite_number(raw_angle, f"angles_deg.{plane}")
    try:
        factor = compute_skew_from_angle(angle)
    except ValueError as exc:
        raise ProfileStoreError(f"Invalid angles_deg.{plane}: {exc}") from exc
    return angle, factor


def _retain_valid_measurements(raw_measurements: Any) -> dict[str, dict[str, float | None]]:
    measurements = _empty_measurements()
    if not isinstance(raw_measurements, dict):
        return measurements
    for plane in _PLANES:
        with contextlib.suppress(ProfileStoreError):
            norm_plane, _ = _normalize_diagonal_plane(plane, raw_measurements.get(plane))
            measurements[plane] = norm_plane
    return measurements


def _retain_valid_angles(raw_angles: Any) -> dict[str, float | None]:
    angles_deg = _empty_angles()
    if not isinstance(raw_angles, dict):
        return angles_deg
    for plane in _PLANES:
        with contextlib.suppress(ProfileStoreError):
            angle, _ = _normalize_angle_plane(plane, raw_angles.get(plane))
            angles_deg[plane] = angle
    return angles_deg


def validate_and_normalize_profile(
    profile: Any,
    *,
    preserve_updated_at: bool = False,
) -> dict[str, Any]:
    """Validate a profile payload and recompute authoritative tangent skew factors."""
    if not isinstance(profile, dict):
        raise ProfileStoreError("Profile entry must be a JSON object")

    input_mode = profile.get("input_mode", "diagonal")
    if not isinstance(input_mode, str) or input_mode not in _INPUT_MODES:
        raise ProfileStoreError(
            f"input_mode must be one of {sorted(_INPUT_MODES)}, got {input_mode!r}"
        )

    measurements = _empty_measurements()
    angles_deg = _empty_angles()
    factors_map: dict[str, float] = {f"s_{plane}": 0.0 for plane in _PLANES}

    if input_mode == "diagonal":
        raw_measurements = profile.get("measurements") or {}
        if not isinstance(raw_measurements, dict):
            raise ProfileStoreError("measurements must be a JSON object")
        for plane in _PLANES:
            norm_plane, factor = _normalize_diagonal_plane(plane, raw_measurements.get(plane))
            measurements[plane] = norm_plane
            factors_map[f"s_{plane}"] = factor
        angles_deg = _retain_valid_angles(profile.get("angles_deg"))

    elif input_mode == "angle":
        raw_angles = profile.get("angles_deg") or {}
        if not isinstance(raw_angles, dict):
            raise ProfileStoreError("angles_deg must be a JSON object")
        for plane in _PLANES:
            angle, factor = _normalize_angle_plane(plane, raw_angles.get(plane))
            angles_deg[plane] = angle
            factors_map[f"s_{plane}"] = factor
        measurements = _retain_valid_measurements(profile.get("measurements"))

    else:  # input_mode == "tangent"
        raw_factors = profile.get("factors") or {}
        if not isinstance(raw_factors, dict):
            raise ProfileStoreError("factors must be a JSON object")
        for plane in _PLANES:
            key = f"s_{plane}"
            raw_val = raw_factors.get(key, 0.0)
            factors_map[key] = _require_finite_number(
                0.0 if raw_val is None else raw_val, f"factors.{key}"
            )
        measurements = _retain_valid_measurements(profile.get("measurements"))
        angles_deg = _retain_valid_angles(profile.get("angles_deg"))

    try:
        validate_skew_factors(
            SkewFactors(
                s_xy=factors_map["s_xy"],
                s_xz=factors_map["s_xz"],
                s_yz=factors_map["s_yz"],
            )
        )
    except ValueError as exc:
        raise ProfileStoreError(str(exc)) from exc

    existing_ts = profile.get("updated_at")
    if preserve_updated_at and isinstance(existing_ts, str) and existing_ts.strip():
        updated_at = existing_ts.strip()
    else:
        updated_at = _utc_timestamp()

    return {
        "input_mode": input_mode,
        "measurements": measurements,
        "angles_deg": angles_deg,
        "factors": factors_map,
        "updated_at": updated_at,
    }


def _validate_store_payload(raw_data: Any) -> dict[str, Any]:
    if not isinstance(raw_data, dict):
        raise ProfileStoreError("profiles.json root must be a JSON object")

    schema_version = raw_data.get("schema_version")
    if isinstance(schema_version, bool) or schema_version != SCHEMA_VERSION:
        raise ProfileStoreError(
            f"Unsupported profiles.json schema_version {schema_version!r}; "
            f"expected {SCHEMA_VERSION}"
        )

    global_settings = validate_global_settings(raw_data.get("global_settings"))
    raw_profiles = raw_data.get("profiles")
    if not isinstance(raw_profiles, dict):
        raise ProfileStoreError("profiles.json 'profiles' field must be a JSON object")

    normalized_profiles: dict[str, dict[str, Any]] = {}
    for raw_name, raw_profile in raw_profiles.items():
        name = validate_profile_name(raw_name)
        if name in normalized_profiles:
            raise ProfileStoreError(f"Duplicate profile name after trimming: {name!r}")
        normalized_profiles[name] = validate_and_normalize_profile(
            raw_profile, preserve_updated_at=True
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "global_settings": global_settings,
        "profiles": normalized_profiles,
    }


class ProfileStore:
    """Atomic JSON store for named skew profiles and global settings."""

    def __init__(self, storage_dir: Path) -> None:
        self.storage_dir = Path(storage_dir)
        self.path = self.storage_dir / PROFILES_FILENAME

    def load(self) -> dict[str, Any]:
        """Load and validate `profiles.json`, returning defaults when absent.

        Corrupt JSON or unsupported schemas raise `ProfileStoreError` without
        modifying the existing file on disk.
        """
        if not self.path.exists():
            return default_store_data()
        try:
            text = self.path.read_text(encoding="utf-8-sig")
        except OSError as exc:
            raise ProfileStoreError(f"Failed to read {self.path}: {exc}") from exc

        try:
            raw_data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ProfileStoreError(
                f"Corrupt JSON in {self.path} (line {exc.lineno}, col {exc.colno}): "
                "file preserved on disk"
            ) from exc

        return _validate_store_payload(raw_data)

    def _write_atomic(self, data: dict[str, Any]) -> None:
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(data, indent=2, sort_keys=False) + "\n"
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.storage_dir,
                prefix=".profiles.",
                suffix=".tmp",
                delete=False,
            ) as tmp_file:
                tmp_path = Path(tmp_file.name)
                tmp_file.write(serialized)
                tmp_file.flush()
                os.fsync(tmp_file.fileno())
            os.replace(tmp_path, self.path)
            tmp_path = None
        except OSError as exc:
            raise ProfileStoreError(f"Failed to write {self.path}: {exc}") from exc
        finally:
            if tmp_path is not None and tmp_path.exists():
                with contextlib.suppress(OSError):
                    tmp_path.unlink()

    def list_profile_names(self) -> list[str]:
        """Return sorted profile names from storage."""
        data = self.load()
        return sorted(data["profiles"].keys())

    def get_profile(self, name: str) -> dict[str, Any] | None:
        """Return a deep copy of the named profile, or `None` if not found."""
        clean_name = validate_profile_name(name)
        data = self.load()
        entry = data["profiles"].get(clean_name)
        return deepcopy(entry) if entry is not None else None

    def upsert_profile(
        self,
        name: str,
        profile: dict[str, Any],
        previous_name: str | None = None,
        *,
        allow_overwrite: bool = True,
    ) -> dict[str, Any]:
        """Create, update, or rename a validated profile atomically."""
        clean_name = validate_profile_name(name)
        clean_prev = (
            validate_profile_name(previous_name)
            if previous_name is not None and previous_name != ""
            else None
        )
        data = self.load()
        profiles = data["profiles"]

        if clean_prev is not None:
            if clean_prev not in profiles:
                raise ProfileStoreError(f"Cannot rename missing profile {clean_prev!r}")
            prev_folded = clean_name.casefold()
            for existing_key in profiles:
                if existing_key != clean_prev and existing_key.casefold() == prev_folded:
                    raise ProfileStoreError(
                        f"Profile {clean_name!r} already exists (conflicts with {existing_key!r})"
                    )
            if clean_prev != clean_name:
                del profiles[clean_prev]
        else:
            existing_key = find_profile_key_casefold(profiles, clean_name)
            if existing_key is not None:
                if not allow_overwrite:
                    raise ProfileStoreError(
                        f"Profile {clean_name!r} already exists (conflicts with {existing_key!r})"
                    )
                if existing_key != clean_name:
                    del profiles[existing_key]

        profiles[clean_name] = validate_and_normalize_profile(profile)
        self._write_atomic(data)
        return data

    def delete_profile(self, name: str) -> dict[str, Any]:
        """Delete a named profile atomically."""
        clean_name = validate_profile_name(name)
        data = self.load()
        if clean_name not in data["profiles"]:
            raise ProfileStoreError(f"Profile {clean_name!r} does not exist")
        del data["profiles"][clean_name]
        self._write_atomic(data)
        return data

    def save_global_settings(self, settings: dict[str, Any]) -> dict[str, Any]:
        """Validate and persist updated `global_settings` atomically."""
        if not isinstance(settings, dict):
            raise ProfileStoreError("global_settings must be a JSON object")
        data = self.load()
        merged = {**data["global_settings"], **settings}
        data["global_settings"] = validate_global_settings(merged)
        self._write_atomic(data)
        return data
