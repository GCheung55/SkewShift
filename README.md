<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/skewshift-icon-dark.svg">
    <img src="docs/images/skewshift-icon.svg" alt="SkewShift logo" width="40" height="40" align="left">
  </picture>
  &nbsp;SkewShift
</h1>

In-slicer XY, XZ, and YZ axis skew calibration and arc-safe G-code compensation for OrcaSlicer.

[![CI](https://github.com/GCheung55/SkewShift/actions/workflows/ci.yml/badge.svg)](https://github.com/GCheung55/SkewShift/actions/workflows/ci.yml)
[![codecov](https://codecov.io/gh/GCheung55/SkewShift/graph/badge.svg)](https://codecov.io/gh/GCheung55/SkewShift)
[![Release](https://img.shields.io/github/v/release/GCheung55/SkewShift?include_prereleases)](https://github.com/GCheung55/SkewShift/releases)
[![OrcaSlicer](https://img.shields.io/badge/OrcaSlicer-Nightly%20%28Py3.12%2B%29-00786f.svg)](https://github.com/OrcaSlicer/OrcaSlicer)
[![Python](https://img.shields.io/badge/python-%3E%3D3.12-3776ab.svg)](pyproject.toml)
[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)

## About

Mechanical frame misalignment on FFF 3D printers introduces non-orthogonal axis skew across the XY, XZ, and YZ planes. Many printers run closed or stock firmware without Klipper `SET_SKEW` or Marlin `M852` enabled, and external G-code skew scripts break when OrcaSlicer's Arc Fitting (`G2`/`G3`) is active because shearing a circle produces an ellipse that circular arc commands cannot represent.

SkewShift solves this inside OrcaSlicer. You manage named skew profiles in a top-level **SkewShift** tab, select the active profile per process preset, and SkewShift compensates straight moves and linearizes `G17` `G2`/`G3` arcs into `G1` chords during G-code export.

> **Status:** SkewShift is in pre-release development (version `0.0.1`). Core Slices 1–3 ([#4](https://github.com/GCheung55/SkewShift/issues/4), [#5](https://github.com/GCheung55/SkewShift/issues/5), and [#6](https://github.com/GCheung55/SkewShift/issues/6)), plugin branding ([#30](https://github.com/GCheung55/SkewShift/issues/30)), and the Vite/React/shadcn/ui redesign ([#74](https://github.com/GCheung55/SkewShift/issues/74)) are implemented on `main` per [initial-spec.md](docs/design/initial-spec.md), [ui-redesign.md](docs/design/ui-redesign.md), and [DESIGN.md](docs/design/DESIGN.md). Light/dark UI screenshots ([#31](https://github.com/GCheung55/SkewShift/issues/31)) remain deferred post-cutover.

## Features

- **Four-tab calibration workspace:** Provides `Calibrate & Models`, `Profiles`, `Firmware Commands`, and `Guide / How-To` tabs in the top-level **SkewShift** page (`orca.pages`) with model-guided plane toggling, diagonal (`AC`, `BD`, `AD`), angle, or tangent inputs, bundled support-free calibration STLs (`100 mm` XY frame and `80 mm` XYZ corner triad), and guarded profile CRUD.
- **Offline firmware command generation:** Generates offline skew commands for Klipper, RepRapFirmware, Marlin, and Bambu Lab caveats, paired with a non-dismissible at-your-own-risk liability disclaimer.
- **Named profiles and scope-aware preset binding:** Stores named profiles in `profiles.json` and selects them through `SkewShift Post-Processor`'s Global/Preset `PluginConfig` dialog (with default inheritance, preset override reset, read-only preset handling, and a double-compensation warning when active), supporting multiple physical printers that share stock presets.
- **Exact 3D inverse shear:** Applies inverse shear around the active bed center (`printable_area`) with layer 1 anchored at `Z = 0` and full `+ z * s_xy * s_yz` cross-term compensation.
- **Arc-safe `G17` linearization:** Subdivides `G17` `G2`/`G3` (`I`/`J` and `R`) arcs into `G1` chords within configurable chord-error tolerance (default `0.01 mm`) while conserving cumulative `E` within `1e-5 mm`.
- **Machine routine isolation:** Keeps start G-code, end G-code, `; CP TOOLCHANGE START/END` blocks, Bambu Lab `M620`–`M621` filament swaps, and `; SKEW_DISABLE`/`; SKEW_ENABLE` regions unskewed.
- **Guardrails:** Rejects binary `.bgcode` files (`GCDE`), out-of-bounds coordinates, impossible skew values (`> 5.0°`), and active preamble firmware skew (`SET_SKEW`, `SKEW_PROFILE`, `M852`) unless coexistence is enabled.
- **Standard-library runtime:** Ships as a pure-Python wheel (`skewshift-<version>-py3-none-any.whl`) with zero third-party runtime dependencies and zero `orca.request_permissions(...)` prompts.

## Requirements

- **OrcaSlicer Nightly** with Python 3.12+ plugin support
- **WebKitGTK 2.42+** minimum Linux WebView baseline (for Linux OrcaSlicer users; matches `chrome111` / `safari16.4` UI build targets)
- **ASCII G-code output** (`.bgcode` binary G-code is unsupported and triggers a recoverable error)

## Installation

### Option 1: Orca Cloud Plugin Hub
1. Sign in to [Orca Cloud](https://cloud.orcaslicer.com/) and subscribe to **SkewShift**.
2. Open OrcaSlicer signed in with the same Orca Cloud account.
3. Open **File > Plugins**, click **Refresh**, and check **Activate** next to SkewShift.

### Option 2: Local Wheel Side-Load
1. Download `skewshift-<version>-py3-none-any.whl` (for example, `skewshift-0.0.1-py3-none-any.whl`) from [GitHub Releases](https://github.com/GCheung55/SkewShift/releases) (or build it from source).
2. In OrcaSlicer, open **File > Plugins**, click the arrow next to **Browse plugins**, and select **Install local plugin**.
3. Select the `.whl` file, click **Refresh**, and check **Activate**.

## Usage

1. **Print a calibration model:** Open the **SkewShift** tab in OrcaSlicer's main window and export the bundled support-free `calibration_xy_100mm.stl` (`100 mm` flat XY frame) and `calibration_xyz_80mm.stl` (`80 mm` 3-wall XYZ corner triad, no supports required) files. Import and slice the model for the plane(s) you are calibrating.
2. **Create a named skew profile:** Measure the printed diagonals (`AC`, `BD`, and optionally `AD`) with calipers—or enter a measured angle or tangent directly—then save a named profile (for example, `X1C-Workshop-01`).
3. **Bind SkewShift to a process preset:** In your OrcaSlicer process preset, select **SkewShift Post-Processor** in `slicing_pipeline_plugin` (named `post_process_plugin` in legacy builds).
4. **Select the active profile:** Open **SkewShift Post-Processor**'s **Config** dialog—globally to set a default profile inherited by presets, or on a specific preset to override it, inherit the global default (reset preset override), or select `None` (Disabled). Read-only presets display active settings without allowing edits.
5. **Slice and export:** Slice normally (with or without Arc Fitting). SkewShift prepends `; SKEWSHIFT_APPLIED ...` on line 1 of the exported `.gcode` file to prevent double execution across export and upload.

### Standalone CLI

You can also run SkewShift directly against exported ASCII `.gcode` files outside OrcaSlicer:

```bash
skewshift --version
skewshift --input part.gcode --output part_skewed.gcode --s-xy 0.002 --verify-idempotent
# Or run via module invocation:
python -m skewshift --input part.gcode --output part_skewed.gcode --s-xy 0.002
```

## Documentation

- [Technical Design Specification](docs/design/initial-spec.md)
- [UI Redesign Design Specification](docs/design/ui-redesign.md)
- [UI Design System](docs/design/DESIGN.md)
- [Orca Cloud Plugin Hub Listing](docs/orca-cloud.md)
- [Changelog](CHANGELOG.md)
- [Release Process](RELEASE.md)
- [Contributing Guide](CONTRIBUTING.md)
- [Code of Conduct](CODE_OF_CONDUCT.md)
- [Security Policy](SECURITY.md)

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) and our [Code of Conduct](CODE_OF_CONDUCT.md) before opening a pull request.

### Development Setup

Building the offline UI bundles and wheel requires **Node.js 22+** (not needed at runtime in OrcaSlicer). Wheel packaging uses `hatchling>=1.27` with a custom build hook (`hatch_build.py`) that compiles `ui/` into gitignored single-file bundles at `src/skewshift/ui/{page,config}.html`.

```bash
git clone https://github.com/GCheung55/SkewShift.git
cd SkewShift
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip && pip install --group dev -e .
python scripts/dev.py ui-install
python scripts/dev.py ui-build
```

To run the headless Chromium browser UI tests as well:

```bash
pip install --group dev --group ui -e .
python -m playwright install chromium
```

### Running Checks and Tests

```bash
python scripts/dev.py test          # Run unit tests (non-UI) + CLI smoke check
python scripts/dev.py ui-test       # Run UI unit tests (Vitest)
python scripts/dev.py ui-check      # Run UI lint, format check, typecheck, coverage, and build
pytest -m ui -v                     # Run Playwright Chromium UI behavior tests
ruff check . && ruff format --check . && mypy src scripts hatch_build.py
python scripts/dev.py check-docs    # Validate documentation links and OrcaCloud listing rules
python scripts/dev.py build --verify
python scripts/preview_ui.py --view page --theme dark
python scripts/preview_ui.py --view config --theme light --scope preset --has-preset-override
```

`scripts/preview_ui.py` supports `--view page|config`, `--theme light|dark`, `--scope global|preset`, `--read-only`, and `--has-preset-override` (plus `--profiles`, `--selected`, `--out`, and `--no-open`).

> **CI / release optimization:** Set `SKEWSHIFT_SKIP_UI_BUILD=1` only when prebuilt `src/skewshift/ui/page.html` and `src/skewshift/ui/config.html` already exist in the workspace (used by CI/release packaging to avoid redundant Node.js rebuilds).

## Roadmap

- [x] **Slice 1 ([#4](https://github.com/GCheung55/SkewShift/issues/4)):** Core skew math, `G17` arc linearization, and streaming G-code processor
- [x] **Slice 2 ([#5](https://github.com/GCheung55/SkewShift/issues/5)):** OrcaSlicer plugin entrypoint, `ProfileStore`, and `SkewShiftPipeline`
- [x] **Slice 3 ([#6](https://github.com/GCheung55/SkewShift/issues/6)):** Top-level `SkewShift` calibration tab (`orca.pages`) and bundled static calibration STLs
- [x] **Plugin branding ([#30](https://github.com/GCheung55/SkewShift/issues/30)):** Theme-adaptive vector icons (`docs/images/skewshift-icon{,-dark}.svg`) and OrcaCloud PNG exports (`320×320`, `512×512`)
- [x] **UI redesign cutover ([#74](https://github.com/GCheung55/SkewShift/issues/74)):** Offline Vite/React/shadcn/ui 4-tab `SkewShift` page and scope-aware Global/Preset `PluginConfig` dialog
- [ ] **UI screenshots ([#31](https://github.com/GCheung55/SkewShift/issues/31)):** Light/dark UI screenshots *(deferred post-cutover)*
- [ ] **Future work:** Post-skew `G2`/`G3` arc re-fitting, `G18`/`G19` arcs, and `G20` inch unit support

## License

SkewShift is licensed under the GNU Affero General Public License v3.0. See [LICENSE](LICENSE) for the full license text.
