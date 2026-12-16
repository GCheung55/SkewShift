# Contributing to SkewShift

Thank you for contributing to SkewShift. All design and implementation work follows the specification in [docs/design/initial-spec.md](docs/design/initial-spec.md).

## Prerequisites

- **Python 3.12+**
- **Git**
- **OrcaSlicer Nightly** (required for end-to-end empirical plugin verification)

## Development Setup

Once Slice 1 adds `pyproject.toml`, install SkewShift in editable mode with dev dependencies:

```bash
git clone https://github.com/GCheung55/SkewShift.git
cd SkewShift
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip && pip install --group dev -e .
```

Run the automated test suite with:

```bash
pytest
```

## Design and Implementation Rules

- **Zero runtime dependencies:** Production code under `src/skewshift/` must use only the Python standard library so the plugin packages as a pure-Python `py3-none-any.whl`. Keep `pytest` in `[dependency-groups]`.
- **Follow the spec:** Check [docs/design/initial-spec.md](docs/design/initial-spec.md) before changing math formulas, state-machine region boundaries, or `profiles.json` schemas.
- **Keep worker execution UI-free:** `SkewShiftPipeline.execute(ctx)` runs on OrcaSlicer's slicing worker thread and must never call `orca.host.ui.*` or read live GUI preset state. Read slice configuration from `ctx.config_value(...)`.
- **No unsolicited audit prompts:** Keep all persistent state inside `orca.host.plugin.storage()` and operate only on `ctx.gcode_path` during `psGCodePostProcess`. Do not add `orca.request_permissions(...)` calls.
- **No webview `innerHTML` on untrusted strings:** Escape or assign via `textContent` when rendering profile names or error strings in `src/skewshift/ui/page.html` and `get_config_ui()`.

## Verification Expectations

Pull requests touching plugin code must include:

1. **Automated tests:** `pytest` unit tests, seeded property-based invariant checks (Slice 1+), and `orca_stub.py` integration tests (Slice 2+).
2. **Empirical verification:** Results from CLI fixture runs, wheel packaging checks, or OrcaSlicer Nightly side-load tests matching the target slice in [docs/design/initial-spec.md](docs/design/initial-spec.md).

## Pull Request Guidelines

- Keep each pull request focused on a single issue or delivery slice.
- Link the corresponding GitHub issue in the PR description and complete all checklist items in `.github/PULL_REQUEST_TEMPLATE.md`.
- Use clear, imperative commit subjects (for example, `feat(core): add G17 R-format arc center resolution`).
- Never commit macOS `.DS_Store` files or `*.skew.tmp` temporary G-code artifacts.

## License

By contributing to SkewShift, you agree that your contributions will be licensed under the GNU Affero General Public License v3.0 ([LICENSE](LICENSE)).
