"""OrcaSlicer slicing pipeline capability, config UI, and G-code post-processor."""

from __future__ import annotations

import json
import math
import sys
import tempfile
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING, Any

from skewshift.gcode_processor import (
    BedBounds,
    GCodeProcessingError,
    GCodeProcessor,
    ProcessingCancelledError,
    ProcessorConfig,
    has_applied_marker,
    rewrite_gcode_atomic,
)
from skewshift.math_skew import SkewFactors, validate_skew_factors
from skewshift.profile_store import (
    ProfileStore,
    ProfileStoreError,
    find_profile_key_casefold,
    validate_profile_name,
)

orca: Any = None
try:
    import orca as _orca

    orca = _orca
except ModuleNotFoundError:  # pragma: no cover - outside OrcaSlicer runtime
    orca = None

PIPELINE_NAME: str = "SkewShift Post-Processor"
PREFLIGHT_HEAD_BYTES: int = 4096
BGCODE_MAGIC: bytes = b"GCDE"
_CONFIG_UI_PLACEHOLDER: str = "__SKEWSHIFT_INITIAL_CONFIG__"

if TYPE_CHECKING:

    class _SlicingPipelineBase:
        def get_config(self) -> str | None: ...
else:
    _SlicingPipelineBase = (
        orca.slicing.SlicingPipelineCapabilityBase if orca is not None else object
    )


def _safe_json_for_script(payload: Any) -> str:
    """Serialize JSON safely for inline `<script>` embedding."""
    raw = json.dumps(payload, ensure_ascii=True)
    return (
        raw.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _parse_point_item(item: Any) -> tuple[float, float]:
    if isinstance(item, str):
        text = item.strip()
        if "," in text:
            parts = text.split(",")
        elif "x" in text.lower():
            parts = text.lower().split("x")
        else:
            raise ValueError(f"Unrecognized printable_area point format: {item!r}")
        if len(parts) != 2:
            raise ValueError(f"Expected 2 coordinates in point {item!r}")
        x_val = float(parts[0].strip())
        y_val = float(parts[1].strip())
    elif isinstance(item, (tuple, list)):
        if len(item) != 2:
            raise ValueError(f"Expected 2-element point sequence, got {item!r}")
        if isinstance(item[0], bool) or isinstance(item[1], bool):
            raise ValueError(f"Boolean value is not a valid coordinate: {item!r}")
        x_val = float(item[0])
        y_val = float(item[1])
    elif hasattr(item, "x") and hasattr(item, "y"):
        if isinstance(item.x, bool) or isinstance(item.y, bool):
            raise ValueError(f"Boolean value is not a valid coordinate: {item!r}")
        x_val = float(item.x)
        y_val = float(item.y)
    else:
        raise ValueError(f"Unsupported printable_area point entry: {item!r}")

    if not (math.isfinite(x_val) and math.isfinite(y_val)):
        raise ValueError(f"Non-finite coordinate in printable_area: {(x_val, y_val)!r}")
    return x_val, y_val


def parse_printable_area(raw_area: Any) -> BedBounds:
    """Parse OrcaSlicer `printable_area` config value into axis-aligned `BedBounds`."""
    if raw_area is None:
        raise ValueError("Missing 'printable_area' in slice configuration")

    items: list[Any]
    if isinstance(raw_area, str):
        text = raw_area.strip()
        if not text:
            raise ValueError("Empty 'printable_area' string in slice configuration")
        if ";" in text:
            items = [part.strip() for part in text.split(";") if part.strip()]
        else:
            items = [part.strip() for part in text.split(",") if part.strip()]
            # Support serialized "x0,y0,x1,y1" fallback if tokens have no 'x' separator.
            if items and all(("x" not in tok.lower() and "," not in tok) for tok in items):
                if len(items) % 2 != 0:
                    raise ValueError(f"Odd coordinate count in printable_area: {raw_area!r}")
                items = [(float(items[i]), float(items[i + 1])) for i in range(0, len(items), 2)]
    elif isinstance(raw_area, (list, tuple)):
        items = list(raw_area)
    else:
        raise ValueError(f"Unsupported type for 'printable_area': {type(raw_area).__name__}")

    if len(items) < 3:
        raise ValueError(
            f"'printable_area' must contain at least 3 polygon points, got {len(items)}"
        )

    points = [_parse_point_item(entry) for entry in items]
    xs = [pt[0] for pt in points]
    ys = [pt[1] for pt in points]
    return BedBounds(
        min_x=min(xs),
        max_x=max(xs),
        min_y=min(ys),
        max_y=max(ys),
    )


def _default_profile_summary() -> dict[str, Any]:
    return {
        "factors": {"s_xy": 0.0, "s_xz": 0.0, "s_yz": 0.0},
        "updated_at": "",
    }


def render_config_ui_html(
    profile_names: list[str],
    error_message: str | None = None,
    *,
    profiles_map: dict[str, dict[str, Any]] | None = None,
    allow_firmware_skew_coexistence: bool = False,
) -> str:
    """Build the self-contained HTML config dialog for `SkewShiftPipeline`."""
    profiles_snapshot: dict[str, dict[str, Any]] = {}
    for name in profile_names:
        entry = profiles_map.get(name) if profiles_map is not None else None
        raw_factors = entry.get("factors") if isinstance(entry, dict) else None
        if isinstance(raw_factors, dict):
            profiles_snapshot[name] = {
                "factors": {
                    "s_xy": float(raw_factors["s_xy"]),
                    "s_xz": float(raw_factors["s_xz"]),
                    "s_yz": float(raw_factors["s_yz"]),
                },
                "updated_at": str(entry.get("updated_at", "")) if isinstance(entry, dict) else "",
            }
        else:
            profiles_snapshot[name] = _default_profile_summary()

    payload = _safe_json_for_script(
        {
            "profiles": profiles_snapshot,
            "allow_firmware_skew_coexistence": bool(allow_firmware_skew_coexistence),
            "error": error_message,
        }
    )
    try:
        template = (
            resources.files("skewshift").joinpath("ui", "config.html").read_text(encoding="utf-8")
        )
    except FileNotFoundError as exc:
        raise FileNotFoundError(
            "Compiled UI bundle 'skewshift/ui/config.html' is missing. "
            "Run `python scripts/dev.py ui-build` to compile the UI bundles."
        ) from exc

    if _CONFIG_UI_PLACEHOLDER not in template:
        raise RuntimeError(
            f"Compiled UI bundle 'skewshift/ui/config.html' is missing required placeholder "
            f"{_CONFIG_UI_PLACEHOLDER!r}."
        )
    return template.replace(_CONFIG_UI_PLACEHOLDER, payload, 1)


class SkewShiftPipeline(_SlicingPipelineBase):
    """Slicing-pipeline capability that compensates G-code skew on export."""

    def get_name(self) -> str:
        return PIPELINE_NAME

    def get_default_config(self) -> dict[str, str]:
        return {"profile": ""}

    def has_config_ui(self) -> bool:
        return True

    def get_config_ui(self) -> str:
        try:
            storage_dir = Path(orca.host.plugin.storage())
            store_data = ProfileStore(storage_dir).load()
        except (ProfileStoreError, RuntimeError, OSError) as exc:
            return render_config_ui_html([], error_message=str(exc))

        return render_config_ui_html(
            sorted(store_data["profiles"]),
            profiles_map=store_data["profiles"],
            allow_firmware_skew_coexistence=bool(
                store_data["global_settings"]["allow_firmware_skew_coexistence"]
            ),
        )

    def _recoverable_error(self, message: str) -> Any:
        return orca.ExecutionResult.failure(orca.PluginResult.RecoverableError, message)

    def execute(self, ctx: Any) -> Any:
        if ctx.step != orca.slicing.Step.psGCodePostProcess:
            return orca.ExecutionResult.skipped()

        raw_cfg = self.get_config()
        try:
            cfg_obj = json.loads(raw_cfg) if raw_cfg else {}
        except (TypeError, json.JSONDecodeError) as exc:
            return self._recoverable_error(
                f"Invalid SkewShift capability configuration JSON: {exc}"
            )
        if not isinstance(cfg_obj, dict):
            return self._recoverable_error(
                "Invalid SkewShift capability configuration: expected JSON object"
            )

        raw_profile = cfg_obj.get("profile", "")
        if raw_profile is None:
            raw_profile = ""
        if not isinstance(raw_profile, str):
            return self._recoverable_error(
                "Invalid SkewShift capability configuration: 'profile' must be a string"
            )
        if not raw_profile.strip(" "):
            return orca.ExecutionResult.skipped("No SkewShift profile selected")
        try:
            profile_name = validate_profile_name(raw_profile)
        except ProfileStoreError as exc:
            return self._recoverable_error(f"Invalid SkewShift capability configuration: {exc}")

        try:
            storage_dir = Path(orca.host.plugin.storage())
            store_data = ProfileStore(storage_dir).load()
        except (ProfileStoreError, RuntimeError, OSError) as exc:
            return self._recoverable_error(f"Failed to load SkewShift profiles: {exc}")

        resolved_key = find_profile_key_casefold(store_data["profiles"], profile_name)
        if resolved_key is None:
            return self._recoverable_error(
                f"Configured SkewShift profile {profile_name!r} was not found in profiles.json"
            )
        profile_entry = store_data["profiles"][resolved_key]

        raw_factors = profile_entry["factors"]
        try:
            factors = SkewFactors(
                s_xy=float(raw_factors["s_xy"]),
                s_xz=float(raw_factors["s_xz"]),
                s_yz=float(raw_factors["s_yz"]),
            )
            validate_skew_factors(factors)
        except (KeyError, TypeError, ValueError) as exc:
            return self._recoverable_error(
                f"Invalid skew factors in profile {profile_name!r}: {exc}"
            )

        if factors.is_identity():
            return orca.ExecutionResult.skipped("Zero skew factors")

        raw_gcode_path = getattr(ctx, "gcode_path", None)
        if not raw_gcode_path:
            return self._recoverable_error(
                "OrcaSlicer did not provide gcode_path at psGCodePostProcess"
            )
        gcode_path = Path(raw_gcode_path)

        try:
            with gcode_path.open("rb") as head_file:
                head = head_file.read(PREFLIGHT_HEAD_BYTES)
        except OSError as exc:
            return self._recoverable_error(f"Unable to read G-code file {gcode_path}: {exc}")

        if head[:4] == BGCODE_MAGIC:
            return self._recoverable_error(
                "Binary G-code (.bgcode) is enabled; disable binary G-code in printer settings "
                "to use SkewShift compensation."
            )
        if has_applied_marker(head):
            return orca.ExecutionResult.skipped("Already skew-compensated")

        try:
            bed_bounds = parse_printable_area(ctx.config_value("printable_area"))
        except ValueError as exc:
            return self._recoverable_error(f"Invalid printer printable_area: {exc}")

        cancel_check = getattr(ctx, "cancelled", None)
        if callable(cancel_check) and cancel_check():
            return orca.ExecutionResult.skipped("Cancelled")

        settings = store_data["global_settings"]
        try:
            processor_cfg = ProcessorConfig(
                profile_name=profile_name,
                factors=factors,
                bed_bounds=bed_bounds,
                arc_tolerance_mm=float(settings["arc_tolerance_mm"]),
                arc_min_segment_mm=float(settings["arc_min_segment_mm"]),
                out_of_bounds_policy=settings["out_of_bounds_policy"],
                allow_firmware_skew_coexistence=bool(settings["allow_firmware_skew_coexistence"]),
            )
        except ValueError as exc:
            return self._recoverable_error(str(exc))
        processor = GCodeProcessor(processor_cfg)

        try:
            stats = rewrite_gcode_atomic(
                processor,
                gcode_path,
                gcode_path,
                cancel_check=cancel_check if callable(cancel_check) else None,
                temp_file_factory=tempfile.NamedTemporaryFile,
            )
        except ProcessingCancelledError:
            return orca.ExecutionResult.skipped("Cancelled")
        except (GCodeProcessingError, ValueError, OverflowError, OSError) as exc:
            return self._recoverable_error(str(exc))

        notes: list[str] = []
        if stats.out_of_bounds:
            oob_note = (
                f"Skewed moves exceeded bed bounds {bed_bounds}: "
                f"X=[{stats.min_x_emitted}, {stats.max_x_emitted}], "
                f"Y=[{stats.min_y_emitted}, {stats.max_y_emitted}]"
            )
            notes.append(oob_note)
            print(f"[SkewShift] Warning: {oob_note}", file=sys.stderr)
        if stats.firmware_skew_detected:
            fw_note = (
                f"Firmware skew command {stats.firmware_skew_detected} present "
                "(allow_firmware_skew_coexistence=True)"
            )
            notes.append(fw_note)
            print(f"[SkewShift] Note: {fw_note}", file=sys.stderr)

        summary = (
            f"Applied SkewShift profile '{profile_name}' "
            f"({stats.lines_skewed} lines skewed, {stats.arcs_linearized} arcs linearized "
            f"into {stats.segments_emitted} segments)"
        )
        if notes:
            summary = f"{summary}. {'; '.join(notes)}"
        return orca.ExecutionResult.success(summary)
