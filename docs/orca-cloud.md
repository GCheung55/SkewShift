# SkewShift — OrcaSlicer Skew Calibration & Compensation

SkewShift measures 3D printer axis skew (XY, XZ, YZ) inside OrcaSlicer and compensates exported G-code coordinates while keeping `G2`/`G3` Arc Fitting safe on Marlin, Klipper, and Bambu Lab firmware.

## Why SkewShift

- **No firmware skew required:** Compensates printers running stock or locked firmware without `SET_SKEW` or `M852`.
- **Arc Fitting safe:** Shearing a circular `G2`/`G3` arc turns it into an ellipse, causing firmware arc-radius mismatch errors in external skew scripts. SkewShift linearizes `G17` `G2`/`G3` arcs into chord-error-bounded `G1` segments (default `0.01 mm` tolerance) while conserving extrusion (`E` within `1e-5 mm`).
- **Exact 3D inverse shear:** Applies XY, XZ, and YZ compensation around the active bed center (`printable_area`), anchoring layer 1 to the build plate and preserving the full `z * s_xy * s_yz` cross-term.
- **Machine routine isolation:** Leaves start G-code, end G-code, `; CP TOOLCHANGE START/END` blocks, and Bambu Lab `M620`–`M621` filament-swap moves untouched.
- **Zero external dependencies:** Pure-Python wheel (`any` universal platform, Python 3.12+) requiring no `orca.request_permissions(...)` prompts.

## Compatibility

- **Supported Operating Systems:** Windows, macOS, and Linux (`py3-none-any.whl`, starting at version `0.0.1`)
- **Required Slicer:** OrcaSlicer Nightly (with Python 3.12+ plugin runtime)
- **G-code Output:** Standard ASCII `.gcode` (binary `.bgcode` is detected and rejected with a recoverable error)

## Quick Start

1. Open the **SkewShift** tab in OrcaSlicer and export the bundled support-free calibration STLs (`calibration_xy_100mm.stl` flat 100 mm XY frame and `calibration_xyz_80mm.stl` 80 mm 3-wall XYZ corner triad—no supports required).
2. Print a frame, measure its diagonals (`AC`, `BD`, `AD`) with calipers (or enter an angle/tangent directly), and save a named profile (e.g., `X1C-01`).
3. In your process preset, select **SkewShift Post-Processor** under `post_process_plugin`.
4. Open **SkewShift Post-Processor > Config** for that preset and select your saved profile.
5. Slice and export as usual. SkewShift prepends `; SKEWSHIFT_APPLIED` on line 1 to prevent double-skewing between file export and network upload.

## Guardrails

- Detects and rejects binary `.bgcode` files before modifying output.
- Checks skewed coordinates against the active printer's `printable_area` bounds.
- Rejects impossible or typo skew angles (`> 5.0°`).
- Detects preamble `SET_SKEW`, `SKEW_PROFILE`, and `M852` commands to prevent accidental double-skewing.

## Links

- Repository: https://github.com/GCheung55/SkewShift
- Technical Specification: https://github.com/GCheung55/SkewShift/blob/main/docs/design/initial-spec.md
- Issue Tracker: https://github.com/GCheung55/SkewShift/issues
- License (AGPL-3.0): https://github.com/GCheung55/SkewShift/blob/main/LICENSE
