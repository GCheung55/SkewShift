# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

Initial release starts at `0.0.1`.

### Added
- **Slice 1 (Core math & G-code engine):** Diagonal/angle/tangent calibration math and 3D inverse shear (`math_skew.py`), `G17` `I`/`J`/`R` chord-bounded arc linearization (`arc_engine.py`), and streaming G-code processor (`gcode_processor.py`) isolating preamble/epilogue, `; CP TOOLCHANGE START/END`, `; FLUSH_START/END`, `; NOZZLE_CHANGE_START/END`, `;TYPE:Custom` / `; FEATURE: Custom`, and Bambu `M620`–`M621` blocks.
- **Slice 2 (Plugin entrypoint & pipeline):** `SkewShiftPlugin` (`__init__.py`), atomic `ProfileStore` (`profile_store.py`), and `SkewShiftPipeline` (`skew_pipeline.py`) with `Save Profile Selection` Config UI, `.bgcode` guard, line-1 `; SKEWSHIFT_APPLIED` idempotency, bed-bounds check, and firmware double-skew guardrails.
- **Slice 3 (Calibration UI & STLs):** Top-level `SkewShift` tab (`calibration_page.py`, `ui/page.html`) and bundled watertight 100 mm `XY`, `XZ`, and `YZ` calibration STLs.
- **Standalone CLI:** `skewshift` console script and `python -m skewshift` entrypoint with `--version` and `--verify-idempotent`.
- **Packaging, tooling & CI:** Single-source `_version.py`, PEP 561 `py.typed`, PEP 735 `[dependency-groups]`, `scripts/dev.py`, `scripts/preview_ui.py`, Playwright Chromium UI behavior tests, Ruff/mypy checks, 9-leg OS × Python CI matrix, decoupled Draft GitHub Release + OrcaCloud OIDC publish workflow, and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
- Initial technical design specification in [docs/design/initial-spec.md](docs/design/initial-spec.md) and open-source repository documentation (`README.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, `SECURITY.md`, `RELEASE.md`, `docs/orca-cloud.md`).

[Unreleased]: https://github.com/GCheung55/SkewShift/commits/main
