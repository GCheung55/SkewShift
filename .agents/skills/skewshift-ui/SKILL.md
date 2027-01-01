---
name: skewshift-ui
description: Use when modifying, previewing, auditing, or testing SkewShift's ui/ workspace (Vite 6, React 19, TypeScript, Tailwind CSS v4, shadcn/ui), compiled src/skewshift/ui/{page,config}.html offline bundles, hatch_build.py UI packaging, or window.orca host bridge integration.
---

# SkewShift UI Workspace

SkewShift ships two strictly offline, single-file HTML interfaces embedded in OrcaSlicer WebViews (WebView2, WKWebView, and WebKitGTK 2.42+):

- `page.html`: 4-tab top-level `orca.pages` tab (`Calibrate & Models`, `Profiles`, `Firmware Commands`, `Guide / How-To`, no sidebar).
- `config.html`: Single-column (`max-width: 680px`) `PluginConfig` dialog for Global Configuration and Preset Post-Processing.

Reference specs: [DESIGN.md](../../../docs/design/DESIGN.md) and [ui-redesign.md](../../../docs/design/ui-redesign.md).

## Architecture & Build Constraints

- **Stack (`ui/`):** Vite 6, React 19, TypeScript, Tailwind CSS v4, and shadcn/ui ([package.json](../../../ui/package.json); `engines.node >= 22`, `ignore-scripts=true` in `ui/.npmrc`).
- **Build outputs (gitignored):** [build.mjs](../../../ui/build.mjs) runs two sequential `vite-plugin-singlefile` passes (`BUILD_TARGET=page|config`), normalizes line endings to LF, verifies `config.html` retains `__SKEWSHIFT_INITIAL_CONFIG__`, and writes:
  - `src/skewshift/ui/page.html`
  - `src/skewshift/ui/config.html`
- **Wheel packaging:** [hatch_build.py](../../../hatch_build.py) (`CustomBuildHook`) runs `npm --prefix ui run build` on wheel builds and skips editable installs or non-wheel targets. Set `SKEWSHIFT_SKIP_UI_BUILD=1` **only** when both compiled HTML files are already up to date (missing artifacts fail immediately with an actionable `ui-build` error).
- **Bundle size budget:** Each uncompressed HTML bundle must stay strictly `< 512 KiB` (`524,288` bytes; enforced as `_MAX_BUNDLE_BYTES = 512 * 1024` in [test_calibration_page.py](../../../tests/test_calibration_page.py)).
- **Browser / CSS targets ([vite.config.ts](../../../ui/vite.config.ts)):**
  - `build.target` and `build.cssTarget`: `["chrome111", "safari16.4"]` (covers WebKitGTK 2.42+).
  - LightningCSS uses `browserslist(["chrome >= 111", "safari >= 16.4"])` with `exclude: Features.LightDark`.
  - Keep `cssCodeSplit: false`, `sourcemap: false`, and `assetsInlineLimit: 100_000_000`.
- **Flat visual rules ([DESIGN.md](../../../docs/design/DESIGN.md), [globals.css](../../../ui/src/styles/globals.css)):** Zero `shadow-*` classes (`box-shadow: none`); use `1px` borders and tonal surface shifts. Map `--orca-bg`, `--orca-fg`, `--orca-muted`, `--orca-border`, `--orca-accent`, `--orca-accent-fg`, and `--orca-font` with per-variable fallbacks. Explicit `html[data-orca-theme="light"]` / `html[data-orca-theme="dark"]` override OS preference; `@media (prefers-color-scheme: dark)` applies only under `html:not([data-orca-theme])`.
- **Offline & security bans:** Zero external CDNs, fonts, or URLs (`http://`, `https://`, `wss://`, `//` in HTML URL attributes or CSS `url()`/`@import`). Zero `fetch`, `XMLHttpRequest`, `localStorage`, `confirm`, `alert`, `window.history` (`history.pushState` / `history.replaceState`), `popstate` listeners, `sendBeacon`, or `dangerouslySetInnerHTML` (enforced by [biome.json](../../../ui/biome.json) and `_OfflineHygieneParser`, `_FORBIDDEN_SCRIPT_PATTERNS`, and `_assert_offline_bundle_hygiene` in [test_calibration_page.py](../../../tests/test_calibration_page.py)).

## Local Preview Workflow

Use [preview_ui.py](../../../scripts/preview_ui.py) to render either bundle with an offline mock `window.orca` bridge. It auto-builds compiled HTML only when either `src/skewshift/ui/page.html` or `src/skewshift/ui/config.html` is missing and `ui/node_modules` exists.

```bash
# Preview the 4-tab SkewShift page in dark mode without launching a browser
python3 scripts/preview_ui.py --view page --theme dark --no-open --out /tmp/skewshift-page.html

# Preview the config dialog in preset scope with an existing override
python3 scripts/preview_ui.py --view config --scope preset --selected X1C-Demo --has-preset-override --theme light --no-open

# Preview a read-only system preset with custom profiles JSON
python3 scripts/preview_ui.py --view config --scope preset --read-only --profiles '{"MyPrinter":{"factors":{"s_xy":0.001,"s_xz":0.0,"s_yz":0.0}}}'
```

### All `scripts/preview_ui.py` Flags

| Flag | Values / Default | Purpose |
| --- | --- | --- |
| `--view` | `config` \| `page` (default: `page`) | Choose `PluginConfig` dialog or `orca.pages` tab. |
| `--theme` | `light` \| `dark` (default: follow OS) | Sets `data-orca-theme` and injects `<style id="preview-theme-override">`. |
| `--profiles` | JSON file path or inline JSON object | Pre-seeds mock store/profiles (supports full store or name-keyed map). |
| `--selected` | string (default: `""`) | Initially selected profile name for `config` preview. |
| `--scope` | `global` \| `preset` (default: `global`) | Config dialog scope passed to mock `getContext()`. |
| `--read-only` | boolean flag | Simulates `context.readOnly = true` (e.g., system preset). |
| `--has-preset-override` | boolean flag | Simulates `context.hasPresetOverride = true` in preset scope. |
| `--out` | output file path (default: OS temp `.html`) | Writes preview HTML to a specific path (creates parent dirs). |
| `--no-open` | boolean flag | Prints output path without calling `webbrowser.open()`. |

### Mock Bridge Behavior Notes

- **`config` preview (`<script id="skewshift-preview-bridge">`):** Mirrors OrcaSlicer Nightly `plugin-config-ui.js`. `onConfig` and `onTheme` fire synchronously on registration; `saveConfig` and `restoreDefaults` return `undefined` and coalesce back-to-back notifications via a single `setTimeout(..., 0)` timer. Exposes `window.__previewSavedConfig` and `window.__previewRestoredDefaults` for inspection.
- **`page` preview:** `syncState()` emits shallow-copied objects (`{ ...store.global_settings }`, `{ ...store.profiles }`, and `stlPaths ? { ...stlPaths } : null`) so React `Object.is` comparisons never bail out on in-place state updates.

## Known WebView & DOM Pitfalls

1. **Opaque-origin / sandboxed WebViews:** Never rely on `localStorage`, `fetch`, `XMLHttpRequest`, `sendBeacon`, `window.history`, `window.confirm`, or `window.alert`. Use shadcn/ui `<AlertDialog>` for confirmations and inline alert banners for errors.
2. **Radix `SelectContent` portaling ([select.tsx](../../../ui/src/components/ui/select.tsx)):** Portal `SelectContent` inside `#root` (`document.getElementById("root")`) with `position="popper"` and `collisionPadding = 8` so menus are never clipped or orphaned outside themed roots in OrcaSlicer WebViews.
3. **`orca.pages` new-window navigation ([CopyableUrlRow.tsx](../../../ui/src/components/CopyableUrlRow.tsx)):** Never render `<a target="_blank">` for external documentation URLs; `orca.pages` navigates the plugin tab itself. Use `CopyableUrlRow` (read-only selectable `<input>` + **Copy URL** button using `navigator.clipboard.writeText` with a `document.execCommand("copy")` fallback).
4. **`320px` narrow-viewport zero horizontal overflow:** Maintain `document.documentElement.scrollWidth <= 320` across every tab and dialog. Keep `overflow-x: auto` on `<pre>` command blocks, `truncate`/`break-all` on file paths, and wrapping on tabs/action bars.
5. **Hidden-panel non-focusability ([tabs.tsx](../../../ui/src/components/ui/tabs.tsx)):** Never pass `forceMount` to inactive `TabsContent` panels. Inactive panels use `data-[state=inactive]:hidden` (or `hidden` / `inert`) so keyboard `Tab` focus never lands on invisible inputs.
6. **`window.orca` bridge contract ([orcaBridge.ts](../../../ui/src/lib/orcaBridge.ts)):**
   - **`page.html`:** Register `window.orca.onMessage(...)` **strictly before** calling `window.orca.postMessage({ type: "ready" })`.
   - **Nightly async returns:** `saveConfig()` and `restoreDefaults()` return `undefined` in OrcaSlicer Nightly (tracked as `"pending"` with `isSaving` and a `DEFAULT_SAVE_TIMEOUT_MS = 5000` ms timeout), whereas unit mocks may return `true` (`"saved"`) or `false` (`"failed"`).
   - **StrictMode single registration:** Guard `onConfig` and `onTheme` registration so React 19 `<StrictMode>` double-mounts do not attach duplicate listeners (neither returns an unsubscribe function).
   - **Live context updates:** Re-read `window.orca.getContext?.()` inside `onConfig` because `onConfig` passes only `config` while `hasPresetOverride` can change live.
   - **Preset-only reset:** Gate `restoreDefaults()` strictly on `getContext().scope === "preset"`.
7. **XSS escaping & host document wrapping ([skew_pipeline.py](../../../src/skewshift/skew_pipeline.py)):** Escape all embedded JSON via `_safe_json_for_script()` (`<`, `>`, `&`, `\u2028`, `\u2029`). OrcaSlicer's `BuildCustomConfigDocument` prepends `<style id="orca-host-theme-vars">` and `<script>` before `<!DOCTYPE html>`; never assume `<!DOCTYPE html>` is byte 0.
8. **React DOM literal `"popstate"` strings:** React's minified bundle contains literal `"popstate"` event-name strings. Keep offline hygiene regexes scoped to `addEventListener\s*\(\s*['"\`]popstate['"\`]|\bonpopstate\b` rather than banning the bare word (see `_FORBIDDEN_SCRIPT_PATTERNS` in [test_calibration_page.py](../../../tests/test_calibration_page.py)).
9. **`.gitignore` `/lib/` anchoring ([.gitignore](../../../.gitignore)):** The Python `lib/` ignore rule must stay anchored as `/lib/` (not `lib/`), or `ui/src/lib/` gets silently ignored. Run `git status --ignored -s ui/src src` after adding files to verify no source files are swallowed.

## Verification & Testing Conventions

### Standard Commands ([dev.py](../../../scripts/dev.py))

```bash
# UI workspace setup, build, unit tests, and full fail-fast gate
python3 scripts/dev.py ui-install      # npm --prefix ui ci
python3 scripts/dev.py ui-build        # npm --prefix ui run build
python3 scripts/dev.py ui-test         # npm --prefix ui run test
python3 scripts/dev.py ui-check        # lint -> format:check -> typecheck -> test:coverage -> build

# Python tests, static checks, docs, and wheel verification
python3 scripts/dev.py test            # pytest -m "not ui" -q tests/ + CLI G-code smoke test
ruff check . && ruff format --check . && mypy src scripts hatch_build.py
python3 scripts/dev.py check-docs      # validates relative links in root docs + docs/
python3 scripts/dev.py build --verify  # builds wheel + verifies offline install
python3 scripts/dev.py verify-wheel    # validates existing wheel metadata & offline install

# Playwright Chromium E2E tests (CUJs 1-5 + preview_ui save test)
pytest -m ui -v
```

### Testing Conventions

- **No unit tests for thin unmodified shadcn/ui primitives** under `ui/src/components/ui/`.
- **One `<ComponentName>.test.tsx` per tested non-trivial component** under `ui/src/__tests__/` (plus `<module>.test.ts` for pure modules in `ui/src/lib/**/*.ts`, which enforce `branches: 90` coverage in [vite.config.ts](../../../ui/vite.config.ts)).
- **Node SSR rendering:** Component unit tests run with Vitest `environment: "node"` using `renderToStaticMarkup` from `react-dom/server` (see [CopyableUrlRow.test.tsx](../../../ui/src/__tests__/CopyableUrlRow.test.tsx)).
- **Async Playwright assertions:** In [test_ui_behavior.py](../../../tests/test_ui_behavior.py), use Playwright's auto-retrying `expect(...)` (helper `_expect(...)`) after `window.__deliver` or `window.__emitConfig` instead of immediate one-shot value checks or sleeps. In [test_preview_ui.py](../../../tests/test_preview_ui.py), wait on DOM state with `.wait_for()` against the preview mock bridge.
