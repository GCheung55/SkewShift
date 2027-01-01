# Contributing to SkewShift

Thank you for contributing to SkewShift. All design and implementation work follows [docs/design/initial-spec.md](docs/design/initial-spec.md), [docs/design/ui-redesign.md](docs/design/ui-redesign.md), and [docs/design/DESIGN.md](docs/design/DESIGN.md), and participation is governed by our [Code of Conduct](CODE_OF_CONDUCT.md).

## Prerequisites

- **Python 3.12+**
- **Node.js 22+** (required to install, test, and build the offline UI bundles under `ui/`; not required at runtime)
- **Git**
- **OrcaSlicer Nightly** (required for end-to-end empirical plugin verification; Linux users need **WebKitGTK 2.42+** minimum, matching the `chrome111` / `safari16.4` UI build targets)

## Development Setup

Install SkewShift in editable mode with development dependencies, then install and build the UI workspace:

```bash
git clone https://github.com/GCheung55/SkewShift.git
cd SkewShift
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip && pip install --group dev -e .
python scripts/dev.py ui-install
python scripts/dev.py ui-build
```

Wheel packaging uses `hatchling>=1.27` with a custom build hook (`hatch_build.py`) that compiles `ui/` into gitignored single-file bundles at `src/skewshift/ui/{page,config}.html`. Set `SKEWSHIFT_SKIP_UI_BUILD=1` only as a CI/release optimization when prebuilt `src/skewshift/ui/page.html` and `src/skewshift/ui/config.html` already exist.

Run the unit tests, UI checks, lint/type checks, and local UI previewer with:

```bash
python scripts/dev.py test
python scripts/dev.py ui-test
python scripts/dev.py ui-check
ruff check . && ruff format --check . && mypy src scripts hatch_build.py
python scripts/dev.py check-docs
python scripts/preview_ui.py --view config --theme dark --scope preset --has-preset-override
```

`scripts/preview_ui.py` accepts `--view page|config`, `--theme light|dark`, `--scope global|preset`, `--read-only`, and `--has-preset-override`.

To also run Playwright Chromium UI behavior tests (`pytest -m ui -v`), install the `ui` dependency group and Chromium (`pip install --group dev --group ui -e . && python -m playwright install chromium`).

## Design and Implementation Rules

- **Zero runtime dependencies:** Production code under `src/skewshift/` must use only the Python standard library so the plugin packages as a pure-Python `py3-none-any.whl`. Keep `pytest` in `[dependency-groups]`.
- **Follow the specs:** Check [docs/design/initial-spec.md](docs/design/initial-spec.md) before changing math formulas, state-machine region boundaries, or `profiles.json` schemas, and check [docs/design/ui-redesign.md](docs/design/ui-redesign.md) and [docs/design/DESIGN.md](docs/design/DESIGN.md) before changing UI behavior, tokens, or layout.
- **Keep worker execution UI-free:** `SkewShiftPipeline.execute(ctx)` runs on OrcaSlicer's slicing worker thread and must never call `orca.host.ui.*` or read live GUI preset state. Read slice configuration from `ctx.config_value(...)`.
- **No unsolicited audit prompts:** Keep all persistent state inside `orca.host.plugin.storage()` and operate only on `ctx.gcode_path` during `psGCodePostProcess`. Do not add `orca.request_permissions(...)` calls.
- **Offline UI safety and hygiene:** `src/skewshift/ui/{page,config}.html` are gitignored single-file bundles compiled from `ui/` (Vite, React, TypeScript, Tailwind CSS v4, and shadcn/ui). Keep them strictly offline and XSS-safe—enforced by Biome (`noDangerouslySetInnerHtml`, `noRestrictedGlobals`) and `tests/test_calibration_page.py`'s `HTMLParser` offline hygiene scan.

## Verification Expectations

Pull requests touching plugin code must include:

1. **Automated tests:** Python unit tests (`python scripts/dev.py test`), UI tests/gates (`python scripts/dev.py ui-test` and `python scripts/dev.py ui-check`), Playwright UI behavior tests (`pytest -m ui -v`), Ruff lint/format checks, and `mypy src scripts hatch_build.py`.
2. **Empirical verification:** Results from CLI fixture runs, wheel packaging checks (`python scripts/dev.py build --verify`), or OrcaSlicer Nightly side-load tests matching the target slice in [docs/design/initial-spec.md](docs/design/initial-spec.md) or [docs/design/ui-redesign.md](docs/design/ui-redesign.md).

## Pull Request Guidelines

- Keep each pull request focused on a single issue or delivery slice.
- Link the corresponding GitHub issue in the PR description and complete all checklist items in `.github/PULL_REQUEST_TEMPLATE.md`.
- Use clear, imperative commit subjects (for example, `feat(core): add G17 R-format arc center resolution`).
- Never commit macOS `.DS_Store` files or `*.skew.tmp` temporary G-code artifacts.

## License

By contributing to SkewShift, you agree that your contributions will be licensed under the GNU Affero General Public License v3.0 ([LICENSE](LICENSE)).
