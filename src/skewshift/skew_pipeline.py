"""OrcaSlicer slicing pipeline capability, config UI, and G-code post-processor."""

from __future__ import annotations

import contextlib
import json
import math
import os
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any, TextIO, cast

from skewshift.gcode_processor import (
    BedBounds,
    GCodeProcessingError,
    GCodeProcessor,
    ProcessingCancelledError,
    ProcessorConfig,
)
from skewshift.math_skew import SkewFactors, validate_skew_factors
from skewshift.profile_store import ProfileStore, ProfileStoreError, validate_profile_name

orca: Any = None
try:
    import orca as _orca

    orca = _orca
except ModuleNotFoundError:  # pragma: no cover - outside OrcaSlicer runtime
    orca = None

PIPELINE_NAME: str = "SkewShift Post-Processor"
PREFLIGHT_HEAD_BYTES: int = 4096
BGCODE_MAGIC: bytes = b"GCDE"
APPLIED_MARKER: bytes = b"; SKEWSHIFT_APPLIED"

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


def render_config_ui_html(
    profile_names: list[str],
    error_message: str | None = None,
) -> str:
    """Build the self-contained HTML config dialog for `SkewShiftPipeline`."""
    payload = _safe_json_for_script(
        {
            "profiles": list(profile_names),
            "error": error_message,
        }
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="color-scheme" content="light dark">
<title>SkewShift Post-Processor Config</title>
<style>
  :root {{
    color-scheme: light dark;
  }}
  body {{
    font-family: var(--orca-font, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif);
    background: var(--orca-bg, transparent);
    color: var(--orca-fg, inherit);
    margin: 0;
    padding: 16px;
    font-size: 13px;
    line-height: 1.45;
  }}
  .card {{
    border: 1px solid var(--orca-border, #8884);
    border-radius: 6px;
    padding: 14px;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }}
  label {{
    font-weight: 600;
    display: block;
    margin-bottom: 4px;
  }}
  select {{
    width: 100%;
    padding: 6px 8px;
    border: 1px solid var(--orca-border, #8886);
    border-radius: 4px;
    background: var(--orca-bg, inherit);
    color: var(--orca-fg, inherit);
    font: inherit;
  }}
  .hint {{
    color: var(--orca-muted, #888);
    font-size: 12px;
    margin: 0;
  }}
  .alert {{
    border: 1px solid #d97706;
    border-radius: 4px;
    padding: 8px 10px;
    font-size: 12px;
  }}
  .alert[hidden] {{
    display: none;
  }}
  .actions {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }}
  button {{
    background: var(--orca-accent, #0078d4);
    color: var(--orca-accent-fg, #ffffff);
    border: 1px solid var(--orca-border, transparent);
    border-radius: 4px;
    padding: 6px 12px;
    font: inherit;
    font-weight: 600;
    cursor: pointer;
  }}
  .status {{
    color: var(--orca-muted, #888);
    font-size: 12px;
  }}
</style>
</head>
<body>
  <div class="card">
    <div>
      <label for="profileSelect">Printer Skew Profile</label>
      <select id="profileSelect"></select>
      <p class="hint">Manage calibration profiles in the top-level SkewShift tab.</p>
    </div>
    <div id="alertBox" class="alert" role="alert" hidden></div>
    <div class="actions">
      <span id="statusText" class="status" role="status" aria-live="polite"></span>
      <button id="saveButton" type="button">Save Profile Selection</button>
    </div>
  </div>
<script>
(() => {{
  const INITIAL = {payload};
  const selectEl = document.getElementById("profileSelect");
  const alertEl = document.getElementById("alertBox");
  const statusEl = document.getElementById("statusText");
  const saveBtn = document.getElementById("saveButton");
  let savedProfile = "";

  function showAlert(message) {{
    if (!message) {{
      alertEl.hidden = true;
      alertEl.textContent = "";
      return;
    }}
    alertEl.hidden = false;
    alertEl.textContent = String(message);
  }}

  function setStatus(message) {{
    statusEl.textContent = String(message || "");
  }}

  function parseConfig(raw) {{
    if (!raw) {{
      return {{ profile: "" }};
    }}
    if (typeof raw === "string") {{
      try {{
        const parsed = JSON.parse(raw);
        return parsed && typeof parsed === "object" ? parsed : {{ profile: "" }};
      }} catch (_err) {{
        return {{ profile: "" }};
      }}
    }}
    return typeof raw === "object" ? raw : {{ profile: "" }};
  }}

  function populateSelect(selectedProfile) {{
    while (selectEl.firstChild) {{
      selectEl.removeChild(selectEl.firstChild);
    }}
    const disabledOpt = document.createElement("option");
    disabledOpt.value = "";
    disabledOpt.textContent = "Disabled (no skew compensation)";
    selectEl.appendChild(disabledOpt);

    const names = Array.isArray(INITIAL.profiles) ? INITIAL.profiles : [];
    for (const name of names) {{
      const opt = document.createElement("option");
      opt.value = name;
      opt.textContent = name;
      selectEl.appendChild(opt);
    }}

    if (selectedProfile && !names.includes(selectedProfile)) {{
      const missingOpt = document.createElement("option");
      missingOpt.value = selectedProfile;
      missingOpt.textContent = selectedProfile + " (missing)";
      selectEl.appendChild(missingOpt);
      showAlert(
        "Configured profile '" + selectedProfile + "' is missing from profiles.json."
      );
    }} else if (INITIAL.error) {{
      showAlert(INITIAL.error);
    }} else {{
      showAlert("");
    }}

    selectEl.value = selectedProfile || "";
  }}

  async function saveSelection() {{
    const chosen = selectEl.value || "";
    if (!window.orca || typeof window.orca.saveConfig !== "function") {{
      setStatus("Orca config bridge unavailable.");
      return;
    }}
    try {{
      const ok = await Promise.resolve(window.orca.saveConfig({{ profile: chosen }}));
      if (ok === false) {{
        setStatus("Failed to save configuration.");
      }} else {{
        savedProfile = chosen;
        setStatus(chosen ? "Saved profile: " + chosen : "SkewShift disabled for preset.");
        if (!chosen || (INITIAL.profiles || []).includes(chosen)) {{
          showAlert(INITIAL.error || "");
        }}
      }}
    }} catch (err) {{
      setStatus("Error saving configuration: " + String(err));
    }}
  }}

  async function init() {{
    let selected = "";
    if (window.orca && typeof window.orca.getConfig === "function") {{
      try {{
        const rawCfg = await Promise.resolve(window.orca.getConfig());
        const cfg = parseConfig(rawCfg);
        if (typeof cfg.profile === "string") {{
          selected = cfg.profile.trim();
        }}
      }} catch (err) {{
        showAlert("Failed to read preset config: " + String(err));
      }}
    }}
    savedProfile = selected;
    populateSelect(selected);
    setStatus("");
  }}

  selectEl.addEventListener("change", () => {{
    if (selectEl.value !== savedProfile) {{
      setStatus("Unsaved changes — click Save Profile Selection.");
    }} else {{
      setStatus("");
    }}
  }});
  saveBtn.addEventListener("click", saveSelection);
  init();
}})();
</script>
</body>
</html>
"""


def _unlink_silent(path: Path | None) -> None:
    if path is None:
        return
    with contextlib.suppress(OSError):
        path.unlink(missing_ok=True)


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
            names = ProfileStore(storage_dir).list_profile_names()
            return render_config_ui_html(names)
        except (ProfileStoreError, RuntimeError, OSError) as exc:
            return render_config_ui_html([], error_message=str(exc))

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

        profile_entry = store_data["profiles"].get(profile_name)
        if profile_entry is None:
            return self._recoverable_error(
                f"Configured SkewShift profile {profile_name!r} was not found in profiles.json"
            )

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
        if APPLIED_MARKER in head:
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

        tmp_path: Path | None = None
        try:
            with (
                gcode_path.open("r", encoding="utf-8", errors="replace") as fin,
                tempfile.NamedTemporaryFile(
                    mode="w",
                    encoding="utf-8",
                    newline="",
                    dir=gcode_path.parent,
                    prefix=f".{gcode_path.name}.",
                    suffix=".skew.tmp",
                    delete=False,
                ) as fout,
            ):
                tmp_path = Path(fout.name)
                stats = processor.process_stream(
                    fin,
                    cast(TextIO, fout),
                    cancel_check=cancel_check if callable(cancel_check) else None,
                )
                fout.flush()
                os.fsync(fout.fileno())
            os.replace(tmp_path, gcode_path)
            tmp_path = None
        except ProcessingCancelledError:
            return orca.ExecutionResult.skipped("Cancelled")
        except (GCodeProcessingError, ValueError, OverflowError, OSError) as exc:
            return self._recoverable_error(str(exc))
        finally:
            _unlink_silent(tmp_path)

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
