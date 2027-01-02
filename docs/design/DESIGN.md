# SkewShift UI Design System

- **Reference Tokens:** [`globals.css`](./globals.css) (stone + teal shadcn/ui OKLCH palette with `--ss-*` brand tokens, adapted from HullGuard)
- **Functional Spec:** [`ui-redesign.md`](./ui-redesign.md)
- **Stitch Project:** `SkewShift - OrcaSlicer Plugin` (`projects/11898957349750615118`, `DESIGN_V2`)
- **Surfaces:** `page.html` (4-tab OrcaSlicer `orca.pages` tab, no sidebar) and `config.html` (`max-width: 680px` centered single-column `PluginConfig` dialog)

---

## 1. Visual Direction & Elevation

SkewShift uses a flat, calm engineering aesthetic tailored for embedded OrcaSlicer WebViews (WebView2, WKWebView, and WebKitGTK 2.42+):

- **Flat elevation:** `box-shadow: none` on cards, buttons, inputs, accordions, and banners. Hierarchy comes strictly from `1px` structural borders and subtle tonal surface shifts.
- **Locked radius hierarchy (`--radius: 0.45rem`):**
  - `0.45rem` (`7.2px`) — cards, accordions, badges, dialogs, model selection tiles
  - `0.325rem` (`~5.2px`) — buttons, inputs, selects, textareas, alert banners, inline `<code>` tags
  - `9999px` (`rounded-full`) — pills and active status dots only (never use global `border-radius: 0 !important`)
- **Spacing grid:** `4px` base unit (`4 / 8 / 12 / 16 / 20 / 24px`).

---

## 2. Color Palette & OrcaSlicer Theme Mapping

### Light Mode (`:root`, `html[data-orca-theme="light"]`)

| Role | Token | Hex / Value | Notes |
| --- | --- | --- | --- |
| Canvas | `--background` | `#ffffff` | Page background (`var(--orca-bg, #ffffff)`) |
| Card / Surface | `--card` | `#ffffff` | Primary card surfaces |
| Header / Sticky Footer | `--sidebar` | `#fafaf9` | Alabaster tint separating header/footer |
| Muted / Hover | `--muted` / `--accent` | `#f5f5f4` | Subtle control hover, code pills, inactive tabs |
| Secondary | `--secondary` | `#f4f4f5` | Secondary buttons (`Cancel`, `Reset`, `Copy`) |
| Structural Border | `--border` | `#e7e5e4` | Card/divider hairline |
| Interactive Control Border | `--input` | `#79716b` | Raised for WCAG AA non-text contrast `>= 3:1` on `#ffffff` (`4.87:1`) |
| Focus Ring | `--ring` | `#00786f` | Visible `2px` outline with `1px` offset |
| Primary Text | `--foreground` | `#0c0a09` | Body & headings (`19.8:1` on `#ffffff`) |
| Secondary Text | `--muted-foreground` | `#57534e` | Descriptions & hints (`7.4:1` on `#ffffff`, safe AA) |
| Primary Action | `--primary` | `#00786f` | Deep Teal (`5.36:1` vs `#ffffff` / `#f0fdfa`) |
| Primary Hover | `--sidebar-primary` | `#009689` | Vibrant Jade |
| Primary Text | `--primary-foreground` | `#f0fdfa` | Mint Frost |
| Destructive / Error | `--destructive` | `#dc2626` | Crimson (`4.83:1` on `#ffffff`), wash `#fde6e7` |
| Caution / Warning | `--chart-2` / `--chart-3` | `#e17100` / `#bb4d00` | `3px` left border on `rgba(254, 154, 0, 0.12)` tint; dark text `#78350f` |
| Brand Cyan / Emerald | `--ss-brand-cyan` / `--ss-brand-emerald` | `#007ea7` / `#008767` | Transparent SVG logo (`4.62:1` / `4.51:1` on `#ffffff`) |
| Default Badge | `--ss-default-badge-*` | `#f0fdf4` bg / `#bbf7d0` border / `#166534` fg | Active plane / documented status badge |

### Dark Mode (`.dark`, `html[data-orca-theme="dark"]`, and `@media (prefers-color-scheme: dark)` under `html:not([data-orca-theme])`)

| Role | Token | Hex / Value | Notes |
| --- | --- | --- | --- |
| Canvas | `--background` | `#0c0a09` | Deep stone (`var(--orca-bg, #0c0a09)`) |
| Card / Surface | `--card` | `#1c1917` | Elevated tonal surface |
| Header / Sticky Footer | `--sidebar` | `#1c1917` | Matches card elevation with `1px` border |
| Muted / Hover | `--muted` / `--accent` | `#292524` | Inactive tab fill, code tags |
| Secondary | `--secondary` | `#27272a` | Secondary buttons |
| Structural Border | `--border` | `rgba(255, 255, 255, 0.12)` | Card/divider hairline |
| Interactive Control Border | `--input` | `#79716b` | WCAG AA non-text contrast `>= 3:1` on `#1c1917` (`3.55:1`) |
| Focus Ring | `--ring` | `#00bba7` | Crisp visible keyboard outline |
| Primary Text | `--foreground` | `#fafaf9` | Body & headings (`17.0:1` on `#1c1917`) |
| Secondary Text | `--muted-foreground` | `#a8a29e` | Descriptions & hints (`6.7:1` on `#1c1917`) |
| Primary Action | `--primary` | `#005f5a` | Deep Teal fill, hover `#00bba7` (text `#022f2e`) |
| Primary Text | `--primary-foreground` | `#f0fdfa` | Mint Frost |
| Destructive / Error | `--destructive` | `#ff6467` | Luminous Coral Red (`6.3:1` on `#1c1917`), wash `#3a1a1b` |
| Caution / Warning | `--chart-2` / `--chart-3` | `#e17100` / `#ffd230` | `3px` left border on `rgba(254, 154, 0, 0.12)` tint; text `#fde68a` |
| Brand Cyan / Emerald | `--ss-brand-cyan` / `--ss-brand-emerald` | `#24c2e8` / `#25e4a7` | Original vibrant transparent SVG (`8.29:1` / `10.60:1` on `#1c1917`) |
| Default Badge | `--ss-default-badge-*` | `#166534` bg / `#15803d` border / `#f0fdf4` fg | Active plane / documented status badge |

### OrcaSlicer Host Variable Bridge

Map host variables with per-variable fallbacks so partial host injection never produces broken contrast:

- `--orca-bg` → `--background`
- `--orca-fg` → `--foreground`
- `--orca-muted` → `--muted-foreground`
- `--orca-border` → `--border`
- `--orca-accent` → `--primary`
- `--orca-accent-fg` → `--primary-foreground`
- `--orca-font` → `--font-sans`

Explicit `html[data-orca-theme="light"] { color-scheme: light; }` and `html[data-orca-theme="dark"] { color-scheme: dark; }` always override OS preference. `@media (prefers-color-scheme: dark)` applies **only** under `html:not([data-orca-theme])`.

---

## 3. Typography Rules

Strictly offline system font stacks (zero Google Fonts or external fetches in runtime bundles):

- **UI Sans:** `var(--orca-font, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif)`
- **Tabular Monospace:** `ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace` with `font-variant-numeric: tabular-nums`

| Role | Size / Line Height | Weight | Tracking |
| --- | --- | --- | --- |
| Page Title | `18px / 24px` | `600` | `-0.015em` |
| Section Heading | `14px / 20px` | `600` | `-0.005em` |
| Micro Group Label | `11px / 16px` | `600` | `0.06em` (uppercase) |
| Field Label | `13px / 18px` | `600` | `0` |
| Body / Helper Description | `12px / 18px` | `400` | `0` |
| Monospace Values / Commands / Paths | `13px / 18px` | `500` | `0` |

---

## 4. Brand Icon

- **Light / Default (`docs/images/skewshift-icon.svg`):** Transparent `64×64` SVG with `#007ea7` upright frame (`3.0px` miter) and `#008767` sheared parallelogram (`2.7px` miter). Used on Light headers, README Light mode, and rasterized PNGs (`320×320`, `512×512`).
- **Dark (`docs/images/skewshift-icon-dark.svg`):** Transparent `64×64` SVG with `#24c2e8` upright frame and `#25e4a7` sheared parallelogram. Used on Dark headers and README Dark mode.
- **Header size:** `32px × 32px` (in `config.html` dialog) or `36px × 36px` (in `page.html` tab header), `shrink-0`, `aria-hidden="true"` when paired with visible title text.

---

## 5. Layout & Component Rules

### `page.html` (`orca.pages` Top-Level Tab)
- **Container:** `max-width: 960px` centered, `16px–20px` horizontal padding, adapting cleanly down to `320px` width with zero horizontal overflow.
- **Navigation:** Flat header + 4 horizontal shadcn/ui `<Tabs>` (`Calibrate & Models`, `Profiles`, `Firmware Commands`, `Guide / How-To`), **no sidebar**. At narrow widths (`< 480px`), tabs wrap cleanly or scroll internally within the tab bar without overflowing the viewport.
- **`Calibrate & Models`:** 3 selectable model cards (`XY Frame (100 mm)`, `XZ + YZ Triad (80 mm)`, `Full 3-Plane (XY + XZ + YZ)`), `"Prepare / Copy Calibration STL Paths"` card showing only `model.stlKeys` (`xy` / `xyz`) with drag / **File → Import** note, shared `ProfileEditorFields` (`diagonal` / `angle` / `tangent` modes), `"View guide"` link, and `Save Profile`.
- **`Profiles`:** Master-detail layout (collapsing to stacked list-above-editor below `640px`), shared `ProfileEditorFields`, `Save Changes (Overwrite)`, `Save as New Copy`, `Delete` (`<AlertDialog>`), `Cancel (Reset)` (`<AlertDialog>`), and collapsed-by-default `"Advanced Post-Processor Settings"` `<Accordion>` at the bottom.
- **`Firmware Commands`:** Prominent **non-dismissible at-your-own-risk liability disclaimer banner** (`role="alert"`, `3px` left `#e17100` border) across all four targets (`Klipper`, `RepRapFirmware`, `Marlin`, `Bambu Lab`), profile selector, status badge (`documented` / `compile_gated` / `manual_only`), copyable command block, caveats, and `CopyableUrlRow` links.
- **`Guide / How-To`:** Collapsible `<Accordion>` covering model calibration, CRUD/collision rules, preset binding (`slicing_pipeline_plugin`), double-compensation warning, and `CopyableUrlRow` links.

### `config.html` (`PluginConfig` Dialog)
- **Container:** Centered single column, `max-width: 680px`, `20px` outer padding, sticky footer (`#fafaf9` Light / `#1c1917` Dark), adapting cleanly down to `320px`.
- **Controls:** Single-column profile selector (Radix `SelectContent` portaled inside `#root` with `position="popper"` and collision padding), `PlaneBadges` (`XY`, `XZ`, `YZ`, or `No active skew`), inline scope/inheritance note, non-dismissible `ConflictWarningAlert` whenever a profile is active or inherited, collapsed `"How to Use"` `<Accordion>`, and explicit **Save** button (plus **Reset Preset Override** button in Preset scope).

### Shared Components
- **`CopyableUrlRow`:** Read-only selectable `<input>` + **Copy URL** button (never `<a target="_blank">`, because `orca.pages` navigates the plugin tab itself).
- **`ConflictWarningAlert`:** Non-dismissible `role="alert"` amber caution banner; adapts copy when `allow_firmware_skew_coexistence === true`.
- **Confirmation Dialogs:** shadcn/ui `<AlertDialog>` for destructive deletes and unsaved-edit discards (zero `window.confirm()` / `window.alert()`).

---

## 6. Accessibility & Responsive Baselines

- **Narrow viewport (`320px`):** Zero horizontal page overflow (`document.documentElement.scrollWidth <= 320`) across all tabs, dialogs, code blocks (`overflow-x: auto` inside `<pre>`), and path rows (`truncate` / `break-all`).
- **Contrast:** WCAG AA text `>= 4.5:1` (normal text) and non-text borders/controls `>= 3:1` in both Light and Dark themes.
- **Hidden panel focusability:** Inactive tabs and hidden measurement/mode panels must use `hidden` / `display: none` / `inert` so keyboard Tab navigation never lands on invisible inputs.
- **Live announcements & field errors:** Associate every input with `<label htmlFor>`, link hints/errors via `aria-describedby`, mark invalid controls `aria-invalid="true"`, move focus via `error.field`, and announce save notices via `role="status" aria-live="polite"`.

---

## 7. Confirmed 16-Screen Stitch Matrix

| # | Surface | Screen / State | Light | Dark |
| --- | --- | --- | :---: | :---: |
| 1 | `page.html` | Calibrate & Models *(baseline)* | `#79` | `#80` |
| 2 | `page.html` | Profiles CRUD + Collapsed Advanced Settings | `#80` | `#80` |
| 3 | `page.html` | Firmware Commands (with at-your-own-risk disclaimer) | `#80` | `#80` |
| 4 | `page.html` | Guide / How-To Accordion | `#80` | `#80` |
| 5 | `config.html` | Global Configuration *(baseline)* | `#79` | `#80` |
| 6 | `config.html` | Preset Override (with Reset Preset Override) | `#80` | `#80` |
| 7 | `config.html` | Read-Only System Preset | `#80` | `#80` |
| 8 | `config.html` | Missing / Corrupt Profile Error Recovery | `#80` | `#80` |
