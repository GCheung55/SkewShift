# SkewShift UI Redesign (Offline React & shadcn/ui Bundles)

- **Author:** Garrick Cheung
- **Status:** Proposed
- **Date:** 2026-12-27

---

## Overview

SkewShift ships two offline HTML interfaces inside OrcaSlicer: a top-level calibration and profile management tab (`orca.pages`, served from `src/skewshift/ui/page.html`) and a slicing pipeline configuration dialog (`SkewShiftPipeline.get_config_ui()`, served from `src/skewshift/ui/config.html`).

This design replaces those hand-written vanilla HTML/JS templates with a Vite, React, TypeScript, Tailwind CSS v4, and shadcn/ui codebase under `ui/` that compiles into two standalone offline HTML bundles (`src/skewshift/ui/page.html` and `src/skewshift/ui/config.html`). The compiled HTML bundles are gitignored and generated via a `hatchling` custom build hook (`hatch_build.py`), `scripts/dev.py` wrappers, a single SHA-pinned CI build job passing artifacts downstream, and Node.js build steps in `.github/workflows/release.yml` (matching HullGuard, a companion OrcaSlicer plugin repository that uses the same Vite and Hatchling offline config-UI build pattern).

The redesign keeps SkewShift's existing v1 Python backend, name-keyed `profiles.json` (`schema_version: 1`), bundled support-free calibration STL assets (`calibration_xy_100mm.stl` and `calibration_xyz_80mm.stl`), and retained OrcaSlicer `PluginConfig` bridge methods (`window.orca.getConfig()` and `saveConfig()`). For OrcaSlicer Nightly's injected `plugin-config-ui.js` (the host bridge script provided to custom config UIs), it additionally adopts optional `getContext()`, `restoreDefaults()`, `onConfig()`, and `onTheme()` methods. New user-facing capabilities include model-guided calibration presets, guarded profile CRUD with dirty-state interception, an offline firmware command generator with a mandatory user-risk disclaimer, an inline help guide, and a scope-aware configuration dialog for Global Configuration and Preset Post-Processing.

## The Problem

SkewShift's current UI (`src/skewshift/ui/page.html` and `src/skewshift/ui/config.html`) exposes the core calibration math and profile selector, but has four operational and usability gaps:

1. **Limited calibration onboarding and firmware handoff**: Users see raw measurement inputs and an STL preparation button without model-guided plane toggling (`xy_frame`, `xz_yz_guides`, `full_3plane_block`), without an offline command generator for moving calibration into printer firmware (Klipper, RepRapFirmware, Marlin, or Bambu Lab caveats), and without an offline reference guide inside the tab.
2. **Unguarded profile editing and collision handling**: Editing a profile does not block navigation or reset when unsaved edits exist (`isDirty`), does not offer a deterministic "Save as New Copy" flow with auto-suffixing, and does not enforce case-insensitive uniqueness on profile names.
3. **Configuration scope and double-compensation visibility**: OrcaSlicer Nightly's `plugin-config-ui.js` exposes `getContext()` returning `{ scope, readOnly, hasPresetOverride }` and `restoreDefaults()`, while older hosts may omit `getContext()`. The current `config.html` renders only a single profile dropdown with no global-default inheritance workflow, no active-plane summary badges, and no non-dismissible warning reminding users to disable firmware skew when SkewShift compensation is active or inherited.
4. **Monolithic UI maintenance (980 lines)**: Maintaining 980 lines of inline HTML, CSS, and untyped DOM manipulation in `src/skewshift/ui/page.html` makes adding accessible tabs, confirmation dialogs, accordions, and strict host-bridge contracts error-prone.

## Goals

- **Two gitignored offline single-file HTML bundles**: Build `src/skewshift/ui/page.html` and `src/skewshift/ui/config.html` via two sequential Vite + `vite-plugin-singlefile` passes with all JS, CSS, and assets inlined and zero runtime network fetches, CDNs, URL routing, or `window.history` calls. Package both bundles in wheels via `hatchling>=1.27` (`hatch_build.py`) and one SHA-pinned CI build job without installing Node.js in the 9-cell OS×Python matrix (3 OSes × 3 Python versions in `ci.yml`) or requiring Node.js at runtime.
- **Four-tab `SkewShift` page (`page.html`)**: Provide a header plus four horizontal tabs (`Calibrate & Models`, `Profiles`, `Firmware Commands`, `Guide / How-To`) with no sidebar. Preserve existing `diagonal`/`angle`/`tangent` input modes and place existing v1 `global_settings` (`arc_tolerance_mm`, `arc_min_segment_mm`, `out_of_bounds_policy`, `allow_firmware_skew_coexistence`) in a collapsed-by-default `"Advanced Post-Processor Settings"` accordion at the bottom of the `Profiles` tab with its own independent Save action (`save_global_settings`), clearly labeled as global across all profiles.
- **Model-guided calibration mapped to support-free STLs**: Let users choose `xy_frame`, `xz_yz_guides`, or `full_3plane_block` to toggle matching plane measurement inputs, jump to the matching guide section, and prepare/copy paths to the bundled support-free STLs (`calibration_xy_100mm.stl`, `calibration_xyz_80mm.stl`) stored in `<plugin.storage()>/calibration_stls/`.
- **Protected profile CRUD and dirty-state semantics**: Trim and reject empty profile names, enforce case-insensitive uniqueness, block name collisions on overwrite, auto-suffix collisions on Save as New Copy (`<Base Name> (Copy)`, `<Base Name> (Copy 2)`, ...), require permanent-removal confirmation on delete, detect and normalize dangling global or preset profile references on next `config.html` load (with a non-blocking notice) and on slice (`RecoverableError`, i.e., `orca.PluginResult.RecoverableError`), and prompt before discarding unsaved profile edits on tab switches, profile swaps, or Cancel (Reset).
- **Offline firmware command generator, liability disclaimer, and guide**: Generate offline skew commands for Klipper and RepRapFirmware (documented), Marlin (`SKEW_CORRECTION` compile-time gate), and Bambu Lab (unsupported/manual-only `M1005` caveats), paired with a prominent, non-dismissible at-your-own-risk disclaimer banner across all firmware targets stating users are solely responsible for reviewing and applying generated firmware commands at their own risk and the SkewShift author assumes no responsibility or liability for printer behavior or damage. Provide a collapsible Guide / How-To accordion and display official documentation URLs with copy-URL controls instead of `<a target="_blank">` links.
- **Scope-aware `config.html` using OrcaSlicer `PluginConfig` inheritance**: Serve Global Configuration and Preset Post-Processing from one bundle using `readHostContext()` (`window.orca.getContext?.()`). When `getContext()` is present, persist global defaults and preset overrides through `saveConfig({ profile })` and clear preset overrides via `restoreDefaults()` (never fabricating a parent `<Name>` when an override hides it). When `getContext()` is absent on older hosts, render a scope-neutral selector without fabricating inheritance claims or calling `restoreDefaults()`. Honor `context.readOnly` on read-only presets (e.g., system presets).
- **Non-dismissible double-compensation warning (when active or inherited)**: Display active plane badges (`XY`, `XZ`, `YZ`), collapsible usage instructions, and a non-dismissible `ConflictWarningAlert` whenever a profile is active or inherited in either Global or Preset scope.
- **Backward-compatible v1 storage and `PluginConfig` format**: Keep `<plugin_data_dir>/profiles.json` at `schema_version: 1` with name-keyed profiles and existing `global_settings`, keep `PluginConfig` strictly `{"profile": "<name-or-empty>"}` (ignoring unexpected extra keys on read and never writing them back), and ship a pure-Python wheel (`skewshift-<version>-py3-none-any.whl`) with zero runtime dependencies.

## Non-Goals

- **Schema v2 or UUID-keyed profile storage**: Migrating `profiles.json` from name-keyed entries to opaque profile IDs is out of scope under the v1 backend alignment.
- **Plugin-owned `config.json` or eager cross-preset mutation**: SkewShift will not introduce a separate `config.json` duplicating OrcaSlicer's `PluginConfig`, nor rewrite OrcaSlicer's `data_dir()/orca_plugins/config.json` (where `data_dir()` is OrcaSlicer's platform user configuration directory) or saved preset files directly when a profile is deleted in `page.html`.
- **New bundled CAD/STL geometry**: Authoring new combined STL meshes for `xz_yz_guides` or `full_3plane_block` is out of scope; the three existing 100 mm single-plane STLs remain the bundled assets.
- **Direct build-plate STL import in this redesign**: Calling OrcaSlicer's `project_import` tool or launching an OS single-instance handoff from `orca.pages` is out of scope here (see `## Future Improvements`).
- **G-code math or post-processor changes**: `math_skew.py`, `arc_engine.py`, `gcode_lexer.py`, and `gcode_processor.py` are not redesigned here.
- **Blocking hard WebView window closes**: Offline WebViews cannot reliably intercept host window termination; unsaved profile drafts live only in ephemeral session memory and never silently overwrite saved profiles.
- **Online features or client-side routing**: No external network fetches, CDNs, telemetry, or `window.history` mutations.

## Open Questions

- None currently open.

## Critical User Journeys (CUJs)

### CUJ 1: Calibrate a Printer Using a Guided Model Preset

- **Given**: The user opens the top-level `SkewShift` tab (`page.html`) in OrcaSlicer with an empty or existing `profiles.json`.
- **When**: The user selects a calibration model (`xy_frame`, `xz_yz_guides`, or `full_3plane_block`), prepares and copies the mapped bundled 100 mm STL path(s) to drag or **File → Import** onto the build plate, enters measured diagonals (or switches to angle/tangent input) for the enabled planes, names the profile, and saves it.
- **Then**: Only the measurement inputs and STL paths for the selected model's planes are shown (hidden plane values remain preserved in local form state, and only enabled planes are saved when creating a profile from `CalibrateTab`), a `"View guide"` link jumps to the matching Guide / How-To section, live preview factors validate within `|theta| <= 5.0°`, Python atomically persists the profile to `profiles.json`, and the saved profile appears immediately in the `Profiles` tab and future `config.html` openings.

### CUJ 2: Edit, Duplicate, and Safely Guard Unsaved Profile Changes

- **Given**: The user opens an existing profile (e.g., `Voron-2.4`) in the `Profiles` tab and edits a measurement or name without saving (`isDirty === true`).
- **When**:
  1. The user attempts to switch to another tab, select a different profile, or click `Cancel (Reset)`.
  2. The user clicks `Save Changes (Overwrite)` with a name that differs only by case from another saved profile (e.g., `x1c-demo` when `X1C-Demo` exists).
  3. The user clicks `Save as New Copy` on `Voron-2.4` twice.
  4. The user expands `"Advanced Post-Processor Settings"` at the bottom of the `Profiles` tab and saves `arc_tolerance_mm`.
- **Then**:
  1. A confirmation dialog intercepts the action and warns that unsaved profile changes will be lost; cancelling keeps the draft intact, and confirming discards it.
  2. Overwrite is rejected with an inline collision error, `previous_name` remains unchanged, focus moves to the offending field (`error.field` mapping with `aria-invalid`), and `profiles.json` is not modified.
  3. The first copy saves as `Voron-2.4 (Copy)` and the second saves as `Voron-2.4 (Copy 2)` via deterministic case-insensitive collision resolution (truncated if needed to stay within 80 characters).
  4. Saving global post-processor settings persists `global_settings` independently via `save_global_settings` without altering or clearing the active profile draft.

### CUJ 3: Delete a Profile Referenced Globally or by a Process Preset

- **Given**: Profile `X1C-Demo` is saved in OrcaSlicer's global `PluginConfig` or in a process preset's `PluginConfig`.
- **When**: The user clicks `Delete` on `X1C-Demo` in the `Profiles` tab, confirms the permanent-removal dialog, and later opens `config.html` (in Global or Preset scope) or slices with that preset.
- **Then**: `X1C-Demo` is permanently removed from `profiles.json` and the `Profiles` tab selects the first remaining profile (or empty state). On next `config.html` load, the UI detects that `X1C-Demo` no longer exists, displays a non-blocking notice naming the missing profile, normalizes the editable selection toward `None` (marking `config.html` dirty until saved or reset), and slicing before re-saving fails with a `RecoverableError` naming the missing profile.

### CUJ 4: Configure Global Default and Preset Post-Processing with Conflict Warning

- **Given**: At least one profile with non-zero XY skew exists in `profiles.json`, and the user opens `SkewShift Post-Processor` config (`config.html`).
- **When**:
  1. In Global scope (`getContext().scope === "global"`), the user selects a profile as the global default and clicks **Save**.
  2. In Preset scope (`getContext().scope === "preset"`, editable preset), the user either leaves the preset inheriting the global default (`hasPresetOverride === false`), overrides it to `None` or another profile and clicks **Save**, or resets the override via **"Reset Preset Override"** (or selecting `"Inherit global default (reset preset override)"` and clicking **Save**).
  3. In Preset scope on a read-only preset (`context.readOnly === true`, e.g., system presets), the user opens `config.html`.
  4. The host does not provide `window.orca.getContext()` (older OrcaSlicer builds).
- **Then**:
  1. Global mode treats `window.orca.getConfig()` as authoritative, defaults to `profile: ""` (`None`), persists `{ "profile": "<name-or-empty>" }` via `window.orca.saveConfig(...)`, explains that a non-`None` default applies globally unless overridden per preset, and renders a non-dismissible `ConflictWarningAlert` whenever a non-empty profile is selected.
  2. Preset mode displays the single-column selector (`"Inherit global default (reset preset override)"` when `hasPresetOverride === true`, or `"Global default: <Name>"` / `"Global default: None"` when `hasPresetOverride === false` because `getConfig()` then returns the live inherited global config), `None (Disable for this preset)`, and saved profiles, plus active plane badges, collapsible instructions, and a non-dismissible `ConflictWarningAlert` whenever a profile is active or inherited.
  3. Read-only presets disable editing controls and Save/Reset buttons while still rendering active plane badges and the conflict warning.
  4. Hosts without `getContext()` render a scope-neutral selector (`None` / saved profiles + `PlaneBadges` + `ConflictWarningAlert`) without fabricating inheritance claims or calling `restoreDefaults()`.

### CUJ 5: Generate Firmware Skew Commands Offline

- **Given**: The user has a calibrated profile and opens the `Firmware Commands` tab in `page.html` without internet access.
- **When**: The user selects a profile and switches between Klipper, RepRapFirmware, Marlin, and Bambu Lab outputs.
- **Then**: The UI displays a prominent, non-dismissible at-your-own-risk disclaimer banner across all four targets stating users are solely responsible for reviewing and applying generated firmware commands at their own risk and the author assumes no responsibility or liability. It generates documented offline firmware commands for Klipper and RepRapFirmware (synthesizing 100 mm virtual diagonals when `input_mode !== "diagonal"`), notes Marlin's `SKEW_CORRECTION` compile-time requirement, displays Bambu Lab's unsupported/manual-only `M1005` caveats, and shows official documentation URLs with copy-to-clipboard actions.

## Technical Plan (Architecture)

### 1. System Architecture, Data Flow & Workspace Layout

SkewShift separates build-time React/TypeScript authoring (`ui/`, requiring Node.js only during development and packaging) from runtime execution (a pure-Python wheel containing two self-contained single-file HTML bundles and zero Node.js or external Python runtime dependencies).

```mermaid
flowchart LR
    subgraph Authoring["ui/ Workspace (Build-Time Only)"]
        Contracts["src/contracts/ (profiles, scope, firmware)"]
        Core["src/lib/ (bridge, configScope, math, collision, firmware)"]
        PageApp["src/page/ (4-tab SkewShift page)"]
        ConfigApp["src/config/ (scope-aware config dialog)"]
        Styles["src/styles/globals.css (OKLCH + --orca-* bridge)"]
        Vite["Two sequential Vite + vite-plugin-singlefile builds"]
    end

    subgraph Build["Build & CI Seam (Hatchling)"]
        Hook["hatch_build.py (skips editable; builds wheel)"]
        DevPy["scripts/dev.py (ui-* wrappers + wheel checks)"]
        Bundles["src/skewshift/ui/page.html & config.html (gitignored)"]
        CI["ui-build-and-test CI job (uploads artifact)"]
    end

    subgraph Runtime["OrcaSlicer Runtime (Node-Free Wheel)"]
        PagePy["calibration_page.py (orca.pages + STL materialization)"]
        PipePy["skew_pipeline.py (get_config_ui + psGCodePostProcess)"]
        Store["profile_store.py (atomic schema_version=1 profiles.json)"]
        OrcaCfg["OrcaSlicer PluginConfig (global config.json + preset overrides)"]
        WebPage["WebView: page.html (postMessage / onMessage)"]
        WebCfg["WebView: config.html (getConfig / saveConfig / optional getContext, restoreDefaults, onConfig, onTheme)"]
    end

    Contracts --> Core --> PageApp & ConfigApp
    Styles --> PageApp & ConfigApp
    PageApp & ConfigApp --> Vite
    Hook & DevPy --> Vite
    Vite --> Bundles --> CI
    Bundles --> PagePy & PipePy
    PagePy <--> Store
    PipePy --> Store
    PagePy <--> WebPage
    PipePy --> WebCfg
    OrcaCfg <--> WebCfg
    OrcaCfg --> PipePy
```

Workspace layout for the UI workspace and Python seam:

```text
SkewShift/
├── hatch_build.py                           # Hatchling custom build hook invoking npm build
├── pyproject.toml                           # hatchling>=1.27 build config & wheel artifacts
├── scripts/
│   ├── dev.py                               # ui-install, ui-build, ui-test, ui-check, verify-wheel
│   └── preview_ui.py                        # Local preview launcher (--scope, --read-only, etc.)
├── src/skewshift/
│   ├── calibration_page.py                  # orca.pages capability + STL materialization
│   ├── profile_store.py                     # v1 atomic profiles.json + casefold lookup helper
│   ├── skew_pipeline.py                     # get_config_ui + psGCodePostProcess (ctx)
│   └── ui/
│       ├── config.html                      # gitignored build artifact
│       └── page.html                        # gitignored build artifact
├── tests/
│   ├── fakes/orca_stub.py                   # Note: does not model preset-override layering
│   ├── test_hatch_build.py                  # CustomBuildHook unit tests
│   ├── test_preview_ui.py                   # Preview launcher + Playwright save smoke test
│   └── test_ui_behavior.py                  # Playwright Chromium E2E covering CUJs 1–5
└── ui/
    ├── .npmrc                               # ignore-scripts=true
    ├── biome.json                           # Lint, format, restricted globals, Tailwind CSS
    ├── build.mjs                            # Sequential dual-target build orchestrator
    ├── components.json                      # shadcn/ui metadata
    ├── config.html / page.html              # HTML entry shells
    ├── package.json / package-lock.json     # Node >=22 workspace deps (lockfile-pinned)
    ├── tsconfig.json                        # Strict TypeScript config
    ├── vite.config.ts                       # Single-file Vite + Vitest config
    └── src/
        ├── vite-env.d.ts
        ├── styles/globals.css
        ├── contracts/{profiles,scope,firmware}.ts
        ├── lib/{utils,skewMath,collision,firmware,configScope,orcaBridge}.ts
        ├── components/
        │   ├── ui/                          # 10 shadcn/ui primitives
        │   └── {ProfileEditorFields,PlaneBadges,ConflictWarningAlert,CopyableUrlRow}.tsx
        ├── page/{main.tsx,PageApp.tsx,CalibrateTab.tsx,ProfilesTab.tsx,AdvancedGlobalSettingsAccordion.tsx,FirmwareTab.tsx,GuideTab.tsx}
        ├── config/{main.tsx,ConfigApp.tsx}
        └── __tests__/{skewMath,collision,firmware,configScope,orcaBridge}.test.ts
```

### 2. Offline Single-File Build & Packaging Pipeline

- **Two sequential Vite passes**: `vite-plugin-singlefile` emits one self-contained HTML file per build pass. `ui/build.mjs` runs one pass for `page` (`ui/page.html` → `src/skewshift/ui/page.html`) and one for `config` (`ui/config.html` → `src/skewshift/ui/config.html`), verifying that `config.html` preserves the literal `__SKEWSHIFT_INITIAL_CONFIG__` placeholder.
- **Offline & WebView targets**: Zero external fetches, CDN links, font URLs, URL routing, or `window.history` mutations. CSS targets `chrome >= 111` and `safari >= 16.4` (covering WebView2, WKWebView, and WebKitGTK 2.42+).
- **Hatchling build hook (`hatch_build.py`)**: Replaces `setuptools` with `hatchling>=1.27` (required for PEP 639 `license-files = ["LICENSE"]`), lists both compiled HTML bundles under wheel `artifacts`, skips Vite for editable installs and when `SKEWSHIFT_SKIP_UI_BUILD=1` with both files already present, and invokes `npm --prefix ui run build` otherwise (with Windows `npm.cmd` lookup).
- **CI & Release**: `.github/workflows/ci.yml` adds one SHA-pinned `ui-build-and-test` job (Node 22, Ubuntu) uploading `skewshift-ui-html`; the 9-cell OS×Python matrix and `ui-browser-tests` (the Playwright Chromium CI job) download it into `src/skewshift/ui/` with `SKEWSHIFT_SKIP_UI_BUILD: "1"`. `.github/workflows/release.yml` runs Node 22 build steps before `pytest -m "not ui"`, then builds and verifies the wheel with `SKEWSHIFT_SKIP_UI_BUILD=1`.

### 3. TypeScript Contracts (`ui/src/contracts/`)

All contracts align directly with SkewShift's v1 name-keyed `profiles.json` (`schema_version: 1`) and OrcaSlicer's `PluginConfig` boundary.

#### 3.1 `profiles.ts` — Profiles, Calibration Models, Global Settings & Page Bridge Messages

```typescript
export type SkewPlane = "xy" | "xz" | "yz";
export type InputMode = "diagonal" | "angle" | "tangent";
export type CalibrationModelId = "xy_frame" | "xz_yz_guides" | "full_3plane_block";

export interface DiagonalMeasurement {
  ac: number | null; // mm: origin A to opposite corner C
  bd: number | null; // mm: second axis corner B to first axis corner D
  ad: number | null; // mm: first axis side length (optional; defaults to equal legs)
}

export interface SkewFactors {
  s_xy: number; // dimensionless tangent s = tan(theta)
  s_xz: number;
  s_yz: number;
}

export interface SkewProfileData {
  input_mode: InputMode;
  measurements: Record<SkewPlane, DiagonalMeasurement>;
  angles_deg: Record<SkewPlane, number | null>;
  factors: SkewFactors; // tangent mode stores user inputs directly in factors
  updated_at: string;
}

export interface GlobalPostProcessorSettings {
  arc_tolerance_mm: number;
  arc_min_segment_mm: number;
  out_of_bounds_policy: "error" | "log";
  allow_firmware_skew_coexistence: boolean;
}

export interface ProfilesDocument {
  schema_version: 1;
  global_settings: GlobalPostProcessorSettings;
  profiles: Record<string, SkewProfileData>;
}

export type CalibrationStlKey = "xy" | "xyz";
export type CalibrationStlPaths = Record<CalibrationStlKey, string>;

export interface CalibrationModelSpec {
  id: CalibrationModelId;
  label: string;
  planes: SkewPlane[];
  stlKeys: CalibrationStlKey[];
  guideSectionId: string;
  description: string;
}

export type PageToHostMessage =
  | { type: "ready" }
  | {
      type: "save_profile";
      name: string;
      previous_name: string | null;
      profile: SkewProfileData;
      allow_overwrite: boolean;
    }
  | { type: "delete_profile"; name: string }
  | { type: "save_global_settings"; global_settings: GlobalPostProcessorSettings }
  | { type: "export_calibration_stls" };

export type HostToPageMessage =
  | {
      type: "state_sync";
      global_settings: GlobalPostProcessorSettings;
      profiles: Record<string, SkewProfileData>;
      stl_paths: CalibrationStlPaths | null;
    }
  | { type: "calibration_stls_ready"; stl_paths: CalibrationStlPaths }
  | { type: "error"; code: string; message: string; field: string | null };
```

`GlobalPostProcessorSettings` validation bounds (matching `src/skewshift/profile_store.py:88-116`):

| Field | Default | Valid Range / Values | Runtime Effect |
| --- | --- | --- | --- |
| `arc_tolerance_mm` | `0.01 mm` | `0.001–0.5` | Maximum chord-error tolerance when linearizing `G17` `G2`/`G3` arcs into `G1` segments |
| `arc_min_segment_mm` | `0.05 mm` | `0.01–1.0` | Minimum chord segment length emitted during arc linearization |
| `out_of_bounds_policy` | `"error"` | `"error"` \| `"log"` | Fails slice (`RecoverableError`) or logs warning when sheared coordinates exceed `printable_area` |
| `allow_firmware_skew_coexistence` | `false` | `boolean` | Permits preamble firmware skew commands (`SET_SKEW`, `SKEW_PROFILE`, `M852`) at slice time without `RecoverableError` |

`CALIBRATION_MODELS` mapping onto the two bundled support-free STLs (see [#103](https://github.com/GCheung55/SkewShift/issues/103)):

| `CalibrationModelId` | Active `planes` | Mapped Bundled STLs (`stlKeys`) | Guide Jump Target |
| --- | --- | --- | --- |
| `xy_frame` | `["xy"]` | `["xy"]` (`calibration_xy_100mm.stl`) | `calibrate-xy` |
| `xz_yz_guides` | `["xz", "yz"]` | `["xyz"]` (`calibration_xyz_80mm.stl`) | `calibrate-xz-yz` |
| `full_3plane_block` | `["xy", "xz", "yz"]` | `["xyz"]` (`calibration_xyz_80mm.stl`) | `calibrate-3plane` |

#### 3.2 `scope.ts` — Config UI Snapshot, Host Context & Effective Binding

OrcaSlicer's `PluginConfig.cpp` (`capability_get_config()` → `active_capability_config()`) resolves the active preset override before falling back to the global base config; neither Python nor `window.orca` exposes a separate base-global getter inside a preset dialog. `ConfigInitialSnapshot` therefore omits `global_config` and `profile_names` (sorted names are derived from `Object.keys(snapshot.profiles).sort()`).

```typescript
export type ConfigScope = "global" | "preset";

export interface PluginConfigPayload {
  profile: string; // "" = disabled / None (matches SkewShiftPipeline.get_default_config())
}

export interface ConfigInitialSnapshot {
  profiles: Record<string, { factors: SkewFactors; updated_at: string }>;
  allow_firmware_skew_coexistence: boolean;
  error: string | null;
}

export interface HostContext {
  scope: ConfigScope | null; // null when window.orca.getContext() is absent
  readOnly: boolean;
  hasPresetOverride: boolean;
}

export interface EffectivePresetBinding {
  selectionKind: "none" | "inherit_global" | "override_profile" | "missing";
  selectedName: string | null;
  effectiveProfileName: string | null;
  activePlanes: SkewPlane[]; // planes where |s_<plane>| > 0
  warningRequired: boolean; // true whenever effectiveProfileName resolves to an active profile
  missingProfileName: string | null;
}
```

#### 3.3 `firmware.ts` — Offline Firmware Command Generator

Measurements `ac`, `bd`, and `ad` are caliper lengths in millimeters; `s = tan(theta)` is the dimensionless skew factor stored in `factors` (tangent mode stores user values directly in `factors`), and `isIdentityFactors` returns `true` when all three factors equal `0`.

```typescript
export type FirmwareTargetId = "klipper" | "reprapfirmware" | "marlin" | "bambu_lab";
export type FirmwareSupportStatus = "documented" | "compile_gated" | "manual_only";

export interface FirmwareDocLink {
  label: string;
  url: string;
}

export interface FirmwareCommandOutput {
  target: FirmwareTargetId;
  displayName: string;
  status: FirmwareSupportStatus;
  commands: string[];
  caveats: string[];
  docLinks: FirmwareDocLink[];
  hasSynthesizedDiagonals: boolean;
}
```

Command generation rules (100% offline, with a mandatory non-dismissible at-your-own-risk disclaimer rendered across all four targets in `FirmwareTab.tsx`):

- **Formatting precision & zero-skew output**: Format mm diagonals and `M556` offsets to `3` decimal places and `M852` tangents to `6` decimal places. When `isIdentityFactors(factors)` is `true`, emit `SET_SKEW CLEAR=1` (Klipper), `M556 S100 X0 Y0 Z0` (RepRapFirmware), or `M852 I0 J0 K0` (Marlin) alongside a zero-skew notice.
- **Klipper (`documented`)**: Gate raw-diagonal `SET_SKEW XY=<ac>,<bd>,<ad>` strictly on `profile.input_mode === "diagonal"`. When `ad === null` in diagonal mode, compute `ad = 0.5 * sqrt(ac^2 + bd^2)`. In `"angle"`/`"tangent"` mode, always synthesize 100 mm virtual diagonals from `factors` (`ad = 100`, `sin(theta) = s / sqrt(1 + s^2)`, `ac = 100 * sqrt(2 + 2 * sin(theta))`, `bd = 100 * sqrt(2 - 2 * sin(theta))`) rather than reading stale retained diagonal fields from `profile_store.py`. Include `SKEW_PROFILE SAVE=my_skew_profile` and official docs URL: `https://www.klipper3d.org/Skew_Correction.html`.
- **RepRapFirmware (`documented`)**: Emit `M556 S100 X<xy_offset> Y<yz_offset> Z<xz_offset>` (`X = s_xy * 100`, `Y = s_yz * 100`, `Z = s_xz * 100`), note persistence in `config.g`, and show official docs URL: `https://docs.duet3d.com/User_manual/Reference/Gcodes#m556-axis-compensation`.
- **Marlin (`compile_gated`)**: Emit `M852 I<s_xy> J<s_xz> K<s_yz>` (and `M500` persistence note), warning that firmware must be compiled with `#define SKEW_CORRECTION` (and `#define SKEW_CORRECTION_FOR_Z` for XZ/YZ). Official docs URL: `https://marlinfw.org/docs/gcode/M852.html`.
- **Bambu Lab (`manual_only`)**: Display unsupported/manual-only status with `M1005` caveats (not guaranteed across firmware versions; recommend SkewShift G-code post-processing instead of manual `M1005` edits). Official docs URL: `https://wiki.bambulab.com/en/general/printer-calibration`.

### 4. Host Context & Async `window.orca` Bridge (`ui/src/lib/configScope.ts`, `orcaBridge.ts`)

OrcaSlicer Nightly's `plugin-config-ui.js` defines `OrcaConfigContext` strictly as `{ scope, readOnly, hasPresetOverride }`. It does not inject query/hash flags, envelope messages, or a separate base-global getter, and a manual switcher cannot redirect `parent.postMessage({ __orca: "save" | "restore" })`.

- **`readHostContext()`**: Reads `window.orca.getContext?.()`. Returns `{ scope: "global" | "preset", readOnly: Boolean(...), hasPresetOverride: Boolean(...) }` when valid; otherwise returns `{ scope: null, readOnly: false, hasPresetOverride: false }`.
- **Fallback when `getContext()` is absent**: Renders a scope-neutral selector (`None` / saved profiles + `PlaneBadges` + `ConflictWarningAlert`) without fabricating inheritance labels or calling `restoreDefaults()`.
- **Async save/reset semantics**: In OrcaSlicer Nightly, `saveConfig(cfg)` and `restoreDefaults()` post messages and return `undefined` (whereas unit mocks may return `true`/`false`). Treat `undefined` as an async Nightly call (tracking an `isSaving` flag cleared inside a single ref-guarded `onConfig` listener, with a plain timeout notice if no echo arrives), `false` as immediate mock failure, and `true` as immediate mock success.
- **Single-registration listeners**: `onConfig(cb)` and `onTheme(cb)` fire synchronously on registration and return no unsubscribe function. Guard registration with a ref so React 19 `<StrictMode>` does not attach duplicate handlers. Because `onConfig` passes only `config`, re-read `window.orca.getContext?.()` inside the handler to pick up updated `hasPresetOverride`.
- **Host document wrapping**: OrcaSlicer's `BuildCustomConfigDocument` prepends `<style id="orca-host-theme-vars">` and `<script>` before `<!DOCTYPE html>`; both `config.html` and offline scanners handle that layout safely.
- **Malformed config & explicit saves**: Coerce malformed `getConfig()` payloads to `{ profile: "" }` with a non-blocking recovery banner. Dropdown selection never autosaves — clicking **Save** persists `{ profile }` or invokes `restoreDefaults()`. Gate preset `restoreDefaults()` strictly on `getContext()` confirming `scope === "preset"`.

### 5. Bridge Protocol & Persistence Rules

#### 5.1 `page.html` <-> `calibration_page.py` (`orca.pages`)

On mount, `page.html` registers `window.orca.onMessage(...)` **before** calling `window.orca.postMessage({ type: "ready" })` so Python responds after the WebView is mounted. All existing v1 message types are retained with stricter case-insensitive uniqueness on `save_profile`:

| Direction | `type` | Payload Summary |
| --- | --- | --- |
| JS → Py | `ready` | `{ type: "ready" }`; replies with `state_sync` |
| Py → JS | `state_sync` | `{ type: "state_sync", global_settings, profiles, stl_paths }` (existing payload unchanged) |
| JS → Py | `save_profile` | `{ type: "save_profile", name, previous_name, profile, allow_overwrite }`; Python enforces case-insensitive uniqueness via `.casefold()` |
| JS → Py | `delete_profile` | `{ type: "delete_profile", name }` |
| JS → Py | `save_global_settings` | `{ type: "save_global_settings", global_settings }` |
| JS → Py | `export_calibration_stls` | `{ type: "export_calibration_stls" }`; materializes bundled STLs into `<plugin.storage()>/calibration_stls/` and replies with `calibration_stls_ready` |
| Py → JS | `calibration_stls_ready` | `{ type: "calibration_stls_ready", stl_paths: { xy, xyz } }` |
| Py → JS | `error` | `{ type: "error", code, message, field }` |

Per OrcaSlicer's [Pages API](https://www.orcaslicer.com/wiki/developer_reference/plugin_development/api_reference/pages.html), links that would open a new window navigate the plugin tab itself. External firmware documentation references in `page.html` render as read-only selectable `<input>` rows (`CopyableUrlRow`) with a Copy URL button (and optional `execCommand("copy")` fallback) instead of `<a target="_blank">` links.

#### 5.2 `config.html` <-> `skew_pipeline.py` & OrcaSlicer `PluginConfig`

- **Render-time snapshot injection**: `skew_pipeline.py:render_config_ui_html(...)` builds `ConfigInitialSnapshot` (`profiles`, `allow_firmware_skew_coexistence`, `error`), escapes it via `_safe_json_for_script()`, and substitutes it into `<script type="application/json" id="skewshift-initial-config">__SKEWSHIFT_INITIAL_CONFIG__</script>`.
- **Global scope (`scope === "global"`)**: Treats `window.orca.getConfig()` as authoritative, defaults to `profile: ""` (`None`), explains that a non-`None` default applies globally unless overridden per preset, saves `{ profile: "<name-or-empty>" }`, and displays `PlaneBadges` + non-dismissible `ConflictWarningAlert` when a non-empty profile is selected.
- **Preset scope (`scope === "preset"`)**: Single-column selector offering:
  - When `hasPresetOverride === false`: `"Global default: <Name>"` (or `"Global default: None"`), reading `window.orca.getConfig()` as the live inherited default.
  - When `hasPresetOverride === true`: neutral `"Inherit global default (reset preset override)"` (without fabricating a hidden parent `<Name>`), plus a dedicated **"Reset Preset Override"** button disabled when `!hasPresetOverride`.
  - `"None (Disable for this preset)"` (`profile: ""`) and each saved profile name.
  - Honors `context.readOnly` (disabling selector, Save, and Reset Preset Override while keeping `PlaneBadges` and `ConflictWarningAlert` visible).
- **Corrupt `profiles.json` recovery**: When `snapshot.error !== null`, users can still save `profile: ""` (`None`) to disable post-processing on a preset or globally.
- **Backward compatibility in `skew_pipeline.py:execute(ctx)`**: `ctx` is the slicing hook context passed by OrcaSlicer at `psGCodePostProcess` (the post-export G-code slicing step). `PluginConfig` stays strictly `{"profile": ""}` or `{"profile": "<name>"}`. Unexpected extra keys in stored JSON are ignored on read and not written back. On exact-key miss in `profiles.json`, `execute(ctx)` falls back to a `.casefold()` lookup helper in `profile_store.py`; if still missing, it returns `RecoverableError` naming the missing profile.
- **Coexistence-aware warning**: `ConflictWarningAlert` is always non-dismissible whenever a profile is active or inherited. It names all four firmware skew commands (`SET_SKEW`, `M852`, `M556`, `M1005`) as user guidance (noting that runtime preamble detection in `src/skewshift/gcode_lexer.py:77-90` blocks `SET_SKEW`, `SKEW_PROFILE`, and `M852`). When `allow_firmware_skew_coexistence === true`, its copy adapts to coexistence-aware double-compensation guidance instead of contradicting `profiles.json`.

#### 5.3 Profile Naming, Collision, Delete Normalization & Dirty-State Rules

- **Trim & normalize**: Strip leading/trailing whitespace; reject empty names, control characters, or names >80 chars (matching `profile_store.py:validate_profile_name`).
- **Case-insensitive uniqueness (`ui/src/lib/collision.ts` and `profile_store.py:upsert_profile`)**:
  - Client checks optimistically with `toLowerCase()`; Python `.casefold()` is authoritative.
  - `upsert_profile(name, profile, previous_name, allow_overwrite)` rules:
    - When `clean_prev` is set (rename/edit): delete `clean_prev` on rename (including case-only self-renames where `clean_prev.casefold() == clean_name.casefold()`); reject a case-insensitive collision with any key other than `clean_prev`.
    - When `clean_prev is None` (new profile / copy): reject any case-insensitive match when `allow_overwrite=False`; replace the matching key when `allow_overwrite=True`.
    - Pre-existing case-colliding v1 `profiles.json` files are grandfathered on `load()` while new collisions are blocked on write.
  - New Profile saves (from `CalibrateTab` or `ProfilesTab`) and `Save as New Copy` always send `allow_overwrite: false` and `previous_name: null`.
- **Delete & dangling references**:
  - Delete requires a shadcn/ui `<AlertDialog>` explicitly naming the profile and stating removal is permanent, then selects the first remaining profile (or empty state).
  - Because OrcaSlicer owns `data_dir()/orca_plugins/config.json` and preset files, `page.html` cannot rewrite them directly. On next `config.html` load, if the saved `profile` is absent from `profiles` (after exact and `.casefold()` fallback), `config.html` displays a non-blocking alert naming the missing profile, normalizes the editable selection toward `None`, and marks `config.html` dirty until saved or reset.
- **Dirty-state guards & `state_sync` preservation (`CalibrateTab.tsx`, `ProfilesTab.tsx`, `PageApp.tsx`)**:
  - Normalize empty numeric inputs to `null` before running fixed-shape typed draft equality (`isDirty`).
  - Intercept tab switches, profile selection switches, `"New Profile"`, and `Cancel (Reset)` when `isDirty === true` with a confirmation `<AlertDialog>`.
  - Incoming `state_sync` updates `savedProfiles`, `global_settings`, and `stl_paths` without resetting active dirty profile drafts or `AdvancedGlobalSettingsAccordion` drafts.
  - Drafts live only in React session memory; never silently written to `profiles.json`.
  - The collapsed `"Advanced Post-Processor Settings"` `<Accordion>` at the bottom of `ProfilesTab` keeps its own independent draft/save lifecycle via `save_global_settings`.

### 6. Theme Integration & Accessibility

- `ui/src/styles/globals.css` maps OrcaSlicer's `--orca-bg`, `--orca-fg`, `--orca-muted`, `--orca-accent`, `--orca-accent-fg`, `--orca-border`, and `--orca-font` custom properties onto Tailwind v4 / shadcn/ui OKLCH semantic tokens, with individual fallback values when partial `--orca-*` tokens are absent.
- Explicit `html[data-orca-theme="light"] { color-scheme: light; }` and `html[data-orca-theme="dark"]` selectors override OS preference when OrcaSlicer sets theme attributes; `@media (prefers-color-scheme: dark)` applies only under `html:not([data-orca-theme])`.
- `config.html` subscribes to optional `window.orca.onTheme?.(cb)` (ref-guarded for StrictMode) to reflect live theme flips without reload.
- Radix `SelectContent` portals inside `#root` with `position="popper"` and collision padding to prevent clipping inside OrcaSlicer WebViews.
- Zero `localStorage`, zero `window.confirm()` / `window.alert()`, explicit `<label for>`, `aria-invalid`, `aria-describedby`, `role="alert"` on `ConflictWarningAlert` / liability disclaimer / errors, and `role="status"` `aria-live="polite"` on save notices.

### 7. Testing & Offline-Scan Architecture

- **Unit tests (Vitest, Node environment)**: Cover `ui/src/lib/` pure modules (`skewMath`, `collision`, `firmware`, `configScope`, `orcaBridge`, `utils`) with enforced `>= 90%` branch coverage and `1e-12` parity tolerance against `src/skewshift/math_skew.py`.
- **Static offline scan (Python `tests/test_calibration_page.py`)**: Parse emitted HTML with `HTMLParser` inspecting element attributes (`src`, `href`, `srcset`, `action`, `formaction`, `poster`, `data`) and `<style>` CSS (`url(...)`, `@import`) to reject `http://`, `https://`, and `//` while ignoring `<script>` bodies (React internals and display-only firmware doc URLs). Pair with JS static checks banning `window.confirm`, `window.alert`, `history.pushState`, `history.replaceState`, `popstate`, and `sendBeacon`, plus a `< 512 KB` uncompressed per-bundle size check.
- **Packaging & backend tests (pytest)**: Test `CustomBuildHook` (`test_hatch_build.py`), case-insensitive `ProfileStore` uniqueness and `.casefold()` lookup (`test_profile_store.py`), `#skewshift-initial-config` JSON/XSS escaping (`test_skew_pipeline.py`), and pure-Python wheel verification (`dev.py verify-wheel`).
- **Browser E2E tests (Playwright Chromium, `pytest -m ui`)**: Exercise CUJs 1–5 across `page.html` and `config.html` in light and dark themes with outbound network requests blocked.

## Alternatives Considered

### Alternative A: Migrate Backend to `schema_version: 2` UUID-Keyed Profiles or Separate `profiles.json` + `config.json`

- **Pros**: Opaque profile IDs survive profile renames without breaking preset bindings, and a separate `config.json` would isolate plugin settings from OrcaSlicer's `PluginConfig`.
- **Cons**: Requires a schema migration for existing v1 `profiles.json` users plus coordinated rewrites across `profile_store.py`, `calibration_page.py`, `skew_pipeline.py`, `cli.py` (the standalone `skewshift` CLI entrypoint), and Python tests. A plugin-owned `config.json` also conflicts with OrcaSlicer's `PluginConfig` boundary because `config.html` only writes through `window.orca.saveConfig()` (no `postMessage` channel to Python) and cannot isolate per-preset overrides in a single plugin JSON file.
- **Decision**: Not selected. Keeping v1 `schema_version: 1` name-keyed `profiles.json` and OrcaSlicer's `PluginConfig` boundary preserves backward compatibility with existing user profiles, pipeline execution, CLI, and Python tests without a schema migration.

### Alternative B: Author New Combined STL Meshes (`xz_yz_guides`, `full_3plane_block`) or Replace Model Presets with Raw Per-Plane Toggles

- **Pros**: Combined meshes give a 1:1 STL file per UI model preset; independent `XY`/`XZ`/`YZ` checkboxes avoid grouping assumptions.
- **Cons**: Authoring new binary STLs requires CAD design, manifold verification, larger wheel assets, and risks caliper axis-orientation ambiguity on monolithic 3-axis prints. Dropping the three model presets removes guided onboarding for new users.
- **Decision**: Not selected. Mapping `xy_frame`, `xz_yz_guides`, and `full_3plane_block` onto the existing three 100 mm single-plane STLs preserves guided calibration UX with zero new binary assets or STL test churn.

### Alternative C: Commit Compiled HTML Bundles to Git or Keep `setuptools` Without a Build Hook

- **Pros**: Committing compiled `src/skewshift/ui/page.html` and `src/skewshift/ui/config.html` allows Python-only checkouts to run tests without Node.js; keeping `setuptools` avoids migrating `[build-system]` to `hatchling`.
- **Cons**: Committing two minified React/Tailwind bundles adds large generated diffs and merge conflicts across parallel UI PRs. Gitignoring HTML bundles under `setuptools` without a build hook causes standalone `python -m build --wheel` on a fresh clone to silently produce a wheel missing `ui/*.html` unless caught downstream.
- **Decision**: Not selected. Adopting HullGuard's pattern (gitignored compiled HTML + `hatchling`/`hatch_build.py` + single SHA-pinned CI artifact job) keeps git history clean and avoids Node.js setup across the 9-cell OS×Python matrix.

### Alternative D: Preset-Only Profile Selection or Storing Global Default in `profiles.json`

- **Pros**: Disabling profile selection in Global Config removes global-default inheritance complexity. Storing `default_profile` in `profiles.json` lets `page.html` eagerly clear it on profile deletion and works without `window.orca.restoreDefaults()`.
- **Cons**: Preset-only selection forces single-printer users to configure every process preset manually. Storing global default in `profiles.json` makes Global Config in `config.html` read-only (since `config.html` cannot write `profiles.json`) or introduces split-brain with OrcaSlicer's `PluginConfig`.
- **Decision**: Not selected. Managing Global default and Preset override through OrcaSlicer's `PluginConfig` (`getContext`, `saveConfig`, `restoreDefaults`, `onConfig`) keeps Global Config editable directly in `config.html` and aligns with OrcaSlicer's native override model.

### Alternative E: Place Existing v1 `global_settings` in a Header Settings Modal or Move Them into `config.html`

- **Pros**: A header modal keeps the `Profiles` tab strictly scoped to profile CRUD; moving the four post-processor settings into `config.html` groups all global execution knobs in OrcaSlicer's Plugins dialog.
- **Cons**: A header modal hides post-processor settings behind an extra click. Moving them to `config.html` splits storage between OrcaSlicer's `PluginConfig` and `profiles.json`, breaks parity with `calibration_page.py`'s `save_global_settings` handler and `cli.py`, and risks preset overrides shadowing global engine tolerances.
- **Decision**: Not selected. Placing `arc_tolerance_mm`, `arc_min_segment_mm`, `out_of_bounds_policy`, and `allow_firmware_skew_coexistence` in a collapsed `"Advanced Post-Processor Settings"` accordion at the bottom of the `Profiles` tab keeps all `profiles.json` data editable in `page.html` without modal dialogs or storage split-brain.

### Alternative F: Continue Maintaining Hand-Edited Vanilla HTML/JS Templates

- **Pros**: Zero Node.js build tooling, zero `[build-system]` changes, and minimal bundle byte size.
- **Cons**: Extending 980 lines of untyped inline DOM scripting to support a 4-tab layout, dirty-state confirmation dialogs, case-insensitive collision resolution, offline firmware command generation, collapsible documentation, and scope-aware config detection requires re-implementing accessible controls by hand and increases UI regressions.
- **Decision**: Not selected. Compiling Vite, React, TypeScript, Tailwind CSS v4, and shadcn/ui into two standalone offline HTML bundles provides typed contracts, unit-testable pure logic modules, and accessible UI primitives while keeping the runtime wheel Node-free.

## Risks & Mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Linux-only CI UI builds miss macOS/Windows build quirks | Platform-specific path or `npm.cmd` failures during local wheel builds | Use `shutil.which("npm.cmd")` on Windows in `hatch_build.py` and `scripts/dev.py`; unit-test hook branching in `tests/test_hatch_build.py` |
| Cross-OS lockfile native binaries (LightningCSS / Rollup) | `npm ci` fails if `package-lock.json` omits optional platform binaries | Generate `ui/package-lock.json` cleanly with npm 10+ (Node 22), pin `engines: { node: ">=22" }`, and never commit partial platform lockfiles |
| Malicious or flaky npm lifecycle scripts | Supply-chain risk or CI hangs during `npm ci` | Commit `ui/.npmrc` with `ignore-scripts=true` |
| Uncompressed single-file bundle bloat | Slow WebView startup inside OrcaSlicer tabs and config dialogs | Enforce `< 512 KB` uncompressed per-bundle size budget in `tests/test_calibration_page.py` |
| Stale local HTML under `SKEWSHIFT_SKIP_UI_BUILD=1` | Packaging or testing outdated compiled bundles locally | Document `SKEWSHIFT_SKIP_UI_BUILD=1` as a CI/release optimization only; if HTML files are missing when set, fail immediately with actionable `ui-build` instructions |
| Pre-2.42 WebKitGTK / Tailwind v4 CSS incompatibility | Visual breakage on older Linux distributions | Target `chrome >= 111` and `safari >= 16.4` in LightningCSS (covering WebKitGTK 2.42+); note the minimum baseline in `README.md` |
| Dangling preset references after profile delete or rename | Slice fails with `RecoverableError` until preset is updated | Enforce `.casefold()` fallback for case-only renames; show a non-blocking missing-profile banner in `config.html` normalizing selection to `None` (marking dirty until saved or reset) |

## Non-Functional Requirements

- **Offline & Zero External Runtime Dependencies**: Both compiled HTML bundles must inline all JS, CSS, and local assets, make zero network requests, and omit any `http://`, `https://`, or protocol-relative asset loads or `window.history` calls. The distributed wheel (`skewshift-<version>-py3-none-any.whl`) remains pure Python (`requires-python = ">=3.12"`, `dependencies = []`) with zero runtime Node.js requirement.
- **Security (XSS & Bridge Hardening)**: `skew_pipeline.py:render_config_ui_html()` continues escaping `<`, `>`, `&`, `\u2028`, and `\u2029` via `_safe_json_for_script()` before embedding JSON into `<script type="application/json">`. React renders all profile names, paths, and error strings as text (zero `dangerouslySetInnerHTML`). `calibration_page.py:on_message()` validates all incoming payloads server-side.
- **Cross-Platform WebView Compatibility**: Compiled CSS targets `chrome >= 111` and `safari >= 16.4` via LightningCSS to support WebView2 (Windows), WKWebView (macOS), and WebKitGTK 2.42+ (Linux) without `localStorage`, `window.confirm()`, or `window.alert()`.
- **Backward Compatibility & Rollout Safety**: Existing `profiles.json` (`schema_version: 1`) files and existing preset `PluginConfig` payloads (`{"profile": ""}` / `{"profile": "<name>"}`) load and execute without migration. `render_config_ui_html(profile_names, error_message=None)` preserves positional/keyword compatibility for existing callers and tests.
- **CI Supply-Chain Compliance**: All newly added GitHub Actions steps (`actions/setup-node`, `actions/upload-artifact`, `actions/download-artifact`) must be pinned to 40-character commit SHAs verified at implementation time to satisfy `.github/workflows/ci.yml`'s `repo-checks` SHA-pinning check.

## Additional Resources

- Existing SkewShift architecture and math specification: [`initial-spec.md`](./initial-spec.md)
- OrcaSlicer Plugin System & API docs: [Plugin System](https://www.orcaslicer.com/wiki/developer_reference/plugin_development/plugin_system.html), [Plugin Development & Capability Configuration](https://www.orcaslicer.com/wiki/developer_reference/plugin_development/plugin_development.html#capability-configuration), [Pages API](https://www.orcaslicer.com/wiki/developer_reference/plugin_development/api_reference/pages.html), [Registry API](https://www.orcaslicer.com/wiki/developer_reference/plugin_development/api_reference/registry.html), [Slicing Pipeline API](https://www.orcaslicer.com/wiki/developer_reference/plugin_development/api_reference/slicing.html)
- Companion build architecture reference: [HullGuard](https://github.com/GCheung55/HullGuard) (`hatch_build.py`, `ui/vite.config.ts`, `ui/src/lib/orcaBridge.ts`)

## Future Improvements

- **Direct build-plate STL import**: In current OrcaSlicer Nightly, `orca.host.plater()` is read-only for adding models and `orca.host.tools.call("project_import", ...)` is blocked outside `Script` capability workers. An OS single-instance launcher handoff (requiring `process` permission prompts and subject to multi-instance/file-association caveats) or a separate `Script` capability (requiring `tools=True` permission) may be evaluated later; revisit if OrcaSlicer exposes a `Pages`-callable import API.
- **Schema v2 opaque profile IDs**: If frequent profile renaming across many saved presets becomes a user pain point, add a `schema_version: 1 → 2` migration in `profile_store.py` with UUID keys and legacy name fallback in `skew_pipeline.py`.
- **Dedicated combined calibration STLs**: Author and manifold-verify a combined `xz_yz_guides` or `full_3plane_block` STL if CAD geometry with unambiguous caliper axis markings is contributed.
- **OrcaSlicer bridge parity**: Track upstream OrcaSlicer documentation of `window.orca.getContext()`, `restoreDefaults()`, `onConfig()`, and `onTheme()`, and simplify fallback handling once those methods are formally guaranteed across supported OrcaSlicer releases.

---

## Detailed Implementation Plan

Implementation is organized into four ordered, independently verifiable phases so the repository stays green at every step (no compiled HTML is removed from git until Phase 1's Vite build and Python guards are in place).

### Phase 1 — Build Backend, `ui/` Scaffold & Missing-Artifact Guards

1. **`pyproject.toml` (Modify), `hatch_build.py` (Create), `.gitignore` (Modify), `src/skewshift/ui/{page,config}.html` (`git rm` after `ui-build` works)**
   - `pyproject.toml`: Replace `[build-system]` (`setuptools>=77`) with `hatchling>=1.27` (`build-backend = "hatchling.build"`, required for PEP 639 `license-files = ["LICENSE"]`). Explicitly delete obsolete `[tool.setuptools.dynamic]`, `[tool.setuptools.packages.find]`, and `[tool.setuptools.package-data]` tables. Add `hatchling>=1.27` and `build>=1.2` to `[dependency-groups].dev`; switch dynamic version to `[tool.hatch.version] path = "src/skewshift/_version.py"`; declare `[tool.hatch.build.hooks.custom]`; configure wheel-focused `[tool.hatch.build.targets.wheel]` (`packages = ["src/skewshift"]`, `artifacts = ["src/skewshift/ui/page.html", "src/skewshift/ui/config.html"]`). Do not add untested `sdist.artifacts` or `wheel_from_sdist` steps unless CI adds `python -m build --sdist`. Preserve `requires-python = ">=3.12"`, `dependencies = []`, and the `skewshift` console script.
   - `hatch_build.py`: Mirror HullGuard's contract verbatim: define `PLUGIN_NAME = "custom"` and `CustomBuildHook(BuildHookInterface)` (`from hatchling.builders.hooks.plugin.interface import BuildHookInterface`), skip when `version == "editable"` or `target_name != "wheel"`, skip when `SKEWSHIFT_SKIP_UI_BUILD == "1"` and both HTML files already exist (if either is missing while set, raise `RuntimeError` directing developers to run `python scripts/dev.py ui-build`), and otherwise run `npm --prefix ui run build` with `cwd=root` and Windows `npm.cmd` fallback via `shutil.which`.
   - `.gitignore`: Append `ui/node_modules/`, `ui/dist/`, `ui/coverage/`, `src/skewshift/ui/page.html`, and `src/skewshift/ui/config.html`.
   - Remove `src/skewshift/ui/page.html` and `src/skewshift/ui/config.html` via `git rm` once `npm --prefix ui run build` emits both bundles cleanly.

2. **`ui/` Configuration & Stylesheet (Create)**
   - `ui/.npmrc`: Set `ignore-scripts=true`.
   - `ui/package.json` & `ui/package-lock.json`: Set `"engines": { "node": ">=22" }`. Pin runtime dependencies (`react`, `react-dom`, `@radix-ui/react-accordion`, `@radix-ui/react-alert-dialog`, `@radix-ui/react-label`, `@radix-ui/react-select`, `@radix-ui/react-tabs`, `class-variance-authority`, `clsx`, `lucide-react`, `tailwind-merge`) and dev dependencies (`@biomejs/biome`, `@tailwindcss/vite`, `@types/node`, `@types/react`, `@types/react-dom`, `@vitest/coverage-v8`, `browserslist`, `lightningcss`, `tailwindcss`, `typescript`, `vite`, `vite-plugin-singlefile`, `vitest`). Expose scripts: `build` (`node build.mjs`), `lint`, `format:check`, `typecheck`, `test`, `test:coverage`.
   - `ui/tsconfig.json`, `ui/src/vite-env.d.ts`, `ui/components.json`: Strict TypeScript with `@/*` alias, Vite client type declarations, and shadcn/ui metadata.
   - `ui/biome.json`: Enable `css.parser.tailwindDirectives: true`, `security.noDangerouslySetInnerHtml`, and `noRestrictedGlobals` disallowing `fetch`, `XMLHttpRequest`, `localStorage`, `confirm`, and `alert`. (Dotted member expressions such as `window.confirm`, `window.alert`, `history.pushState`, `history.replaceState`, `popstate`, and `sendBeacon` are enforced by the Python static scan in `tests/test_calibration_page.py`.)
   - `ui/vite.config.ts`: Parameterize by `BUILD_TARGET=page|config` with `rollupOptions.input`, isolated `outDir: "dist"`, `emptyOutDir: true`, `cssCodeSplit: false`, `sourcemap: false`, `assetsInlineLimit: 100_000_000`, LightningCSS targets `chrome >= 111` and `safari >= 16.4`, and Vitest config (`environment: "node"`, `coverage.include: ["src/lib/**/*.ts"]` including `utils.ts`, `thresholds: { branches: 90 }`, reporter `["text", "lcov"]`).
   - `ui/build.mjs`: Run sequential `page` and `config` Vite builds, read `dist/<target>.html`, normalize line endings to LF, write `../src/skewshift/ui/page.html` and `../src/skewshift/ui/config.html`, and fail if `__SKEWSHIFT_INITIAL_CONFIG__` is missing from `config.html`.
   - `ui/page.html` & `ui/config.html`: `<html lang="en">` shells with `<meta name="color-scheme" content="light dark">`, `<div id="root"></div>`, and (in `ui/config.html`) `<script type="application/json" id="skewshift-initial-config">__SKEWSHIFT_INITIAL_CONFIG__</script>`.
   - `ui/src/styles/globals.css`: Map OrcaSlicer's `--orca-*` tokens onto Tailwind v4 / shadcn/ui OKLCH tokens with per-variable fallbacks, explicit `html[data-orca-theme="light"] { color-scheme: light; }` and `html[data-orca-theme="dark"]`, and `@media (prefers-color-scheme: dark)` scoped to `html:not([data-orca-theme])`.

### Phase 2 — Contracts, Pure Domain Logic, Backend Uniqueness & Unit Tests

3. **`ui/src/contracts/{profiles,scope,firmware}.ts` (Create)**
   - Implement contracts defined in `Technical Plan §3`, including the named `CALIBRATION_MODELS` constant mapping `xy_frame`, `xz_yz_guides`, and `full_3plane_block` onto `xy`/`xz`/`yz` STL keys and guide section IDs.

4. **`ui/src/lib/{utils,skewMath,collision,firmware,configScope,orcaBridge}.ts` (Create)**
   - `utils.ts`: `cn()` class-name merge helper and fixed-shape typed draft equality helper for `isDirty` (normalizing empty numeric inputs to `null`, replacing any generic canonical JSON serializer).
   - `skewMath.ts`: Client-side preview calculations mirroring `src/skewshift/math_skew.py` (`computeSkewFromDiagonals`, `computeSkewFromAngle`, `validateSkewFactors` enforcing `|theta| <= 5.0°`, `getActivePlanes`, `isIdentityFactors`).
   - `collision.ts`: Name trimming and validation matching `validate_profile_name` (1–80 printable single-line chars, control-char rejection), optimistic `toLowerCase()` collision check (`hasCaseInsensitiveCollision`; Python `.casefold()` is authoritative), and `resolveCopyName` (iteratively strip trailing ` (Copy)` / ` (Copy N)`, try unbounded `(Copy)`, `(Copy 2)`, `(Copy 3)`, ..., and truncate `<Base>` so `len(truncated + suffix) <= 80`).
   - `firmware.ts`: Offline command generators for Klipper (`input_mode === "diagonal"` gate, `ad === null` midpoint fallback, virtual 100 mm synthesis for `"angle"`/`"tangent"`, 3-decimal mm precision, `SET_SKEW CLEAR=1`), RepRapFirmware (`M556 S100 X Y Z`, 3-decimal precision, `config.g`), Marlin (`M852 I J K`, 6-decimal precision, `SKEW_CORRECTION` / `SKEW_CORRECTION_FOR_Z` / `M500`), and Bambu Lab (`manual_only`, `M1005` caveats), each with the official doc URL from `Technical Plan §3.3`.
   - `configScope.ts`: `readHostContext()` (checking `window.orca.getContext?.()` for `scope === "global" || scope === "preset"`) and `computeEffectiveBinding(...)` (always setting `warningRequired = true` whenever a profile is active or inherited, handling missing/deleted profiles via exact then `.casefold()` lookup, and never fabricating a hidden global default name).
   - `orcaBridge.ts`: Typed bridge clients for `page.html` (registering `onMessage` before `postMessage({ type: "ready" })`) and `config.html` (`getConfig`, `saveConfig`, optional `getContext`, `restoreDefaults`, `onConfig`, `onTheme` with Nightly `undefined` async tracking, StrictMode ref-guarded registration, re-reading `getContext()` inside `onConfig`, malformed config fallback to `{ profile: "" }`, preset-gated `restoreDefaults()`, and in-memory standalone mock when `window.orca` is absent).

5. **`src/skewshift/{profile_store,calibration_page,skew_pipeline}.py` (Modify)**
   - `src/skewshift/profile_store.py`: Implement case-insensitive uniqueness in `upsert_profile()` matching the branching rules in `Technical Plan §5.3` (grandfathering pre-existing case-colliding v1 files on `load()` while blocking new collisions on write), plus a 3-line `.casefold()` lookup fallback helper for exact-key misses. Keep `schema_version = 1` and atomic writes unchanged.
   - `src/skewshift/calibration_page.py`: Raise actionable `FileNotFoundError` directing developers to run `python scripts/dev.py ui-build` when `ui/page.html` is absent. Keep all message handlers (`ready`, `save_profile`, `delete_profile`, `save_global_settings`, `export_calibration_stls`) and `_send_state_sync` unchanged.
   - `src/skewshift/skew_pipeline.py`: Update `render_config_ui_html(profile_names, error_message=None, *, profiles_map=None, allow_firmware_skew_coexistence=False)` to embed `ConfigInitialSnapshot` (`profiles`, `allow_firmware_skew_coexistence`, `error`) into `__SKEWSHIFT_INITIAL_CONFIG__`. When `profiles_map` is omitted, default each entry to `{"factors": {"s_xy": 0.0, "s_xz": 0.0, "s_yz": 0.0}, "updated_at": ""}`. Raise `FileNotFoundError` with `ui-build` instructions if `ui/config.html` is missing, and `RuntimeError` if placeholder is missing. In `execute(ctx)`, ignore unexpected extra keys in stored `PluginConfig` and use `profile_store.py`'s `.casefold()` lookup helper on exact-key miss.

6. **`ui/src/__tests__/{skewMath,collision,firmware,configScope,orcaBridge}.test.ts`, `tests/test_hatch_build.py`, `tests/test_profile_store.py` (Create / Modify)**
   - `skewMath.test.ts`: Verify parity against `math_skew.py` within `1e-12` tolerance, `_TANGENT_EPS` boundary behavior, and `> 5.0°` rejection.
   - `collision.test.ts`, `firmware.test.ts`, `configScope.test.ts`, `orcaBridge.test.ts`: Verify 80-char truncation, unbounded `(Copy N)`, stale-diagonal ignoring in Klipper `"angle"`/`"tangent"` mode, zero-skew outputs, `readHostContext()` present/absent behavior, async `undefined` vs. mock `true`/`false` save semantics, StrictMode single registration, and malformed config coercion.
   - `tests/test_hatch_build.py`: Test editable skip, `SKEWSHIFT_SKIP_UI_BUILD=1` (present vs. missing HTML error), Windows `npm.cmd` fallback, missing `node_modules`/`npm` errors, and mocked build invocation.
   - `tests/test_profile_store.py`: Test `upsert_profile()` `(clean_prev, clean_name, allow_overwrite)` matrix, case-only self-rename, grandfathered duplicate load, and `.casefold()` lookup fallback helper.

### Phase 3 — UI Components, Apps, Previewer & E2E/Python Tests

7. **`ui/src/components/ui/` (Create — explicit 10-file list) & Shared Components (Create)**
   - `ui/src/components/ui/`: `accordion.tsx`, `alert.tsx`, `alert-dialog.tsx`, `badge.tsx`, `button.tsx`, `card.tsx`, `input.tsx`, `label.tsx`, `select.tsx`, `tabs.tsx` (Radix `SelectContent` portaled inside `#root` with `position="popper"` and collision padding).
   - `ui/src/components/ProfileEditorFields.tsx`: Shared profile form fields (name, `input_mode`, plane inputs, live factor preview, `error.field` focus target, `aria-invalid`) reused by both `CalibrateTab` and `ProfilesTab`.
   - `ui/src/components/PlaneBadges.tsx`: Active plane indicators (`XY`, `XZ`, `YZ`) or `"No active skew"` badge when all factors are zero.
   - `ui/src/components/ConflictWarningAlert.tsx`: Non-dismissible alert (`role="alert"`) naming `SET_SKEW`, `M852`, `M556`, and `M1005` as user guidance, switching to coexistence-aware copy when `allow_firmware_skew_coexistence === true`.
   - `ui/src/components/CopyableUrlRow.tsx`: Read-only selectable `<input>` displaying an external official documentation URL with a Copy URL button and optional `execCommand("copy")` fallback.

8. **`ui/src/page/{main.tsx,PageApp.tsx,CalibrateTab.tsx,ProfilesTab.tsx,AdvancedGlobalSettingsAccordion.tsx,FirmwareTab.tsx,GuideTab.tsx}` (Create)**
   - `main.tsx`: Imports `globals.css` and mounts `<PageApp />` into `#root` via `createRoot` inside `<StrictMode>`.
   - `PageApp.tsx`: Header + 4 horizontal `<Tabs>` (`Calibrate & Models`, `Profiles`, `Firmware Commands`, `Guide / How-To`), no sidebar; reconciles incoming `state_sync` without clobbering active dirty drafts in `CalibrateTab`, `ProfilesTab`, or `AdvancedGlobalSettingsAccordion`; intercepts tab switches with `<AlertDialog>` whenever `CalibrateTab` or `ProfilesTab` is dirty.
   - `CalibrateTab.tsx`: Selectable calibration model cards (`CALIBRATION_MODELS`) toggling visible input planes and STL paths without clearing hidden plane values; `"View guide"` jump link; **"Prepare / Copy Calibration STL Paths"** button (calling `export_calibration_stls`, showing only paths matching `model.stlKeys`, with a one-line note to drag or use **File → Import** onto the build plate); shared `ProfileEditorFields` saving only enabled planes with `allow_overwrite: false` and inline collision error display.
   - `ProfilesTab.tsx`: Master-detail CRUD reusing `ProfileEditorFields`, `Save Changes (Overwrite)`, `Save as New Copy`, `Delete` (`<AlertDialog>` naming permanent removal, selecting first remaining profile or empty state), `Cancel (Reset)` (dirty confirmation `<AlertDialog>`), `error.field` focus mapping + `aria-invalid`, and `previous_name` retention on failed rename.
   - `AdvancedGlobalSettingsAccordion.tsx`: Collapsed-by-default `<Accordion>` at the bottom of `ProfilesTab` editing `arc_tolerance_mm`, `arc_min_segment_mm`, `out_of_bounds_policy`, and `allow_firmware_skew_coexistence` with its own independent validation and Save button (`save_global_settings`).
   - `FirmwareTab.tsx`: Prominent, non-dismissible **at-your-own-risk liability disclaimer banner** (`role="alert"`) rendered across all four firmware targets, profile selector, firmware target switcher (`Klipper`, `RepRapFirmware`, `Marlin`, `Bambu Lab`), copyable command output, support status badge (`documented` / `compile_gated` / `manual_only`), caveats, and `CopyableUrlRow` docs links.
   - `GuideTab.tsx`: Collapsible `<Accordion>` covering model calibration (`calibrate-xy`, `calibrate-xz-yz`, `calibrate-3plane`), profile CRUD and collision rules, preset activation via `slicing_pipeline_plugin` (noting `initial-spec.md`'s older `post_process_plugin` name), double-compensation warning, and copyable doc URLs.

9. **`ui/src/config/{main.tsx,ConfigApp.tsx}` (Create)**
   - `main.tsx`: Imports `globals.css` and mounts `<ConfigApp />` into `#root` via `createRoot` inside `<StrictMode>`.
   - `ConfigApp.tsx`: Hydrates `#skewshift-initial-config` + `window.orca` bridge, renders Global view, Preset view (with neutral `"Inherit global default (reset preset override)"` when `hasPresetOverride === true` and dedicated **"Reset Preset Override"** button disabled when `!hasPresetOverride`), or scope-neutral fallback when `getContext()` is absent. Allows saving `profile: ""` (`None`) even when `snapshot.error !== null`. Marks UI dirty when normalizing a deleted profile until saved or reset.

10. **`scripts/preview_ui.py` (Modify)**
    - Update `build_preview_html(*, view="page", theme=None, store_data=None, selected="", scope="global", read_only=False, has_preset_override=False)` to pass `profiles_map` into `render_config_ui_html()`.
    - Mirror `plugin-config-ui.js` in `_build_mock_bridge_script`: synchronous-on-register `onConfig`/`onTheme` and fire-and-forget `saveConfig`/`restoreDefaults`.
    - Add `--scope`, `--read-only`, and `--has-preset-override` CLI flags; inject theme overrides via `<style id="preview-theme-override">` before `</head>`.
    - Auto-build compiled HTML only when files are missing and `ui/node_modules` exists (deferring SHA-256 freshness hashing unless build latency becomes measurable).

11. **Python & Playwright Tests (Modify)**
    - `tests/test_calibration_page.py`: Replace vanilla-DOM checks (`innerHTML`, `onclick=`, `type: "ready"`) with `HTMLParser` attribute scan (`src`, `href`, `srcset`, `action`, `formaction`, `poster`, `data`), `<style>` CSS scan (`url(...)`, `@import`), JS static scan (`window.confirm`, `window.alert`, `history.pushState`, `history.replaceState`, `popstate`, `sendBeacon`), `< 512 KB` uncompressed bundle-size budget check, and actionable missing-HTML `FileNotFoundError` check.
    - `tests/test_skew_pipeline.py`: Replace lines 106–119 assertions with `#skewshift-initial-config` JSON check (`profiles`, `allow_firmware_skew_coexistence`, `error`, XSS escaping); test `.casefold()` fallback and ignoring unexpected extra keys.
    - `tests/test_packaging.py`: Document `ui-build` precondition for lines 22–25 and update `pyproject.toml` assertions for `hatchling>=1.27`.
    - `tests/test_dev_script.py`: Test `dev.py ui-*` subcommands, Windows `npm.cmd` lookup, and updated `verify_wheel()` check.
    - `tests/test_preview_ui.py`: Test new `--scope`/`--read-only`/`--has-preset-override` flags and rewrite `test_preview_page_save_profile_computes_diagonal_and_angle_factors` (lines 102–146) against the new React/shadcn/ui selectors.
    - `tests/test_ui_behavior.py`: Retain `SKEWSHIFT_TEST_PAGE_HTML` support. Rewrite Playwright Chromium E2E tests covering **CUJs 1–5** using accessible role/label/`data-testid` selectors (`role="tab"` for the 4 tabs, `data-testid="firmware-risk-disclaimer"` visible on all 4 targets, `data-testid="conflict-warning-alert"` non-dismissible when active or inherited, `role="alertdialog"` for dirty-state and delete confirmations, `data-testid="stl-path-row"` showing only `model.stlKeys`, and `data-testid="reset-preset-override"` disabled when `!hasPresetOverride`).

### Phase 4 — CI/Release Workflows, `dev.py` & Documentation

12. **`scripts/dev.py`, `.github/workflows/ci.yml`, `.github/workflows/release.yml`, `CONTRIBUTING.md`, `README.md`, `RELEASE.md`, `docs/design/initial-spec.md` (Modify)**
    - `scripts/dev.py`: Add Windows `npm.cmd` lookup and `ui-install`, `ui-build`, `ui-test`, and fail-fast `ui-check` (`lint` → `format:check` → `typecheck` → `test:coverage` → `build`). Auto-build in `dev.py test` only when compiled HTML is missing and `ui/node_modules` exists. Update `verify_wheel()` to assert `skewshift-initial-config` in `render_config_ui_html(["Demo"])`.
    - `.github/workflows/ci.yml`: Add SHA-pinned `ui-build-and-test` job (`actions/setup-node` with `node-version: "22"`, `cache: "npm"`, `cache-dependency-path: ui/package-lock.json`; upload `ui/coverage/lcov.info` to Codecov with `flags: ui`, `fail_ci_if_error: false`; `actions/upload-artifact` `name: skewshift-ui-html`). Wire `needs: ui-build-and-test`, `actions/download-artifact` (`name: skewshift-ui-html`, `path: src/skewshift/ui`), and `SKEWSHIFT_SKIP_UI_BUILD: "1"` into the 9-cell OS×Python matrix and `ui-browser-tests`. Update `mypy` to `mypy src scripts hatch_build.py`.
    - `.github/workflows/release.yml`: Run `npm --prefix ui ci` → `npm --prefix ui run build` → `pytest -m "not ui"` → `SKEWSHIFT_SKIP_UI_BUILD=1 python -m build --wheel` → `python scripts/dev.py verify-wheel`, and update `mypy` to `mypy src scripts hatch_build.py`.
    - `RELEASE.md`: Update `mypy src scripts hatch_build.py` and Node 22 `ui-install`/`ui-build` prerequisites.
    - `CONTRIBUTING.md` & `README.md`: Document Node.js 22+ build prerequisite, `hatchling>=1.27` wheel packaging, WebKitGTK 2.42+ baseline, and new `preview_ui.py` flags.
    - `docs/design/initial-spec.md`: Note `slicing_pipeline_plugin` alongside legacy `post_process_plugin` and cross-link this UI redesign document.
    - Optional follow-up: Add a `/ui` npm ecosystem entry to `.github/dependabot.yml`.

### Verification Plan

- **Frontend Static Analysis, Type Check, Unit Tests & Build**:
  - `npm --prefix ui ci`
  - `npm --prefix ui run lint && npm --prefix ui run format:check && npm --prefix ui run typecheck`
  - `npm --prefix ui run test:coverage` (enforced `>= 90%` branch coverage on `ui/src/lib/**/*.ts`)
  - `npm --prefix ui run build` → verify `src/skewshift/ui/page.html` and `src/skewshift/ui/config.html` exist, each is `< 512 KB` uncompressed, and `config.html` contains `__SKEWSHIFT_INITIAL_CONFIG__`.
- **Python Unit Tests, Static Analysis & Packaging**:
  - `ruff check . && ruff format --check . && mypy src scripts hatch_build.py`
  - `python scripts/dev.py test` and `pytest -m "not ui" --cov=skewshift --cov-report=term-missing`
  - `python scripts/dev.py check-docs` (validates markdown links across documentation files) and `repo-checks` CI YAML / 40-char SHA pinning validation
  - `python -m build --wheel` + `python scripts/dev.py verify-wheel` (inspects wheel contents and installs offline into an isolated venv without `orca` and with `PYTHONPATH` stripped, verifying both HTML bundles and `render_config_ui_html(["Demo"])`).
- **Browser E2E Behavioral Verification (Playwright Chromium)**:
  - `pytest -m ui -v` verifying **CUJs 1–5** across `page.html` and `config.html` in both light and dark themes with outbound network requests blocked.
- **Manual OrcaSlicer Nightly Verification**:
  - Side-load `dist/skewshift-<version>-py3-none-any.whl` into OrcaSlicer Nightly and verify:
    1. Light/dark theme parity in both `page.html` and `config.html`.
    2. Calibration model switching shows only matching STL paths; saving, copying, collision rejection, and deleting profiles persist cleanly across reload.
    3. Firmware Commands tab renders the non-dismissible at-your-own-risk disclaimer on all four targets and copyable doc URLs do not navigate the tab away.
    4. Global Config default, Preset override, `"Reset Preset Override"`, read-only preset locking, and non-dismissible `ConflictWarningAlert` behave as specified in CUJ 4.
    5. Slicing a test model applies the effective profile without errors.

---

*Drafted with EGM*
