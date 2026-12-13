## Summary

<!-- Briefly describe what this pull request changes and why. -->

## Linked Issue

Closes #

## Spec Alignment

Check the applicable area(s) in [docs/design/initial-spec.md](docs/design/initial-spec.md):

- [ ] Docs / GitHub / CI
- [ ] Slice 1 — Core Math & G-code Engine
- [ ] Slice 2 — Plugin Entrypoint, ProfileStore, & Slicing Pipeline
- [ ] Slice 3 — Calibration Page UI & Bundled Static Calibration STLs

## Verification

### Automated Verification

- [ ] `pytest` passes (including property-based invariant checks and `orca_stub.py` tests where applicable)
- [ ] Wheel build (`python -m build --wheel`) succeeds with `*-none-any` / `py3-none-any.whl` metadata intact

### Empirical Verification

- [ ] Verified against real G-code fixtures, GitHub UI/Actions, or OrcaSlicer Nightly as specified in the linked issue / `docs/design/initial-spec.md`

<!-- Summarize commands run, fixture/benchmark results, or OrcaSlicer Nightly observations. -->

## Review Checklist

- [ ] Runtime code under `src/skewshift/` uses Python standard library dependencies only
- [ ] No `orca.request_permissions(...)` calls added
- [ ] `SkewShiftPipeline.execute(ctx)` never calls `orca.host.ui.*` or reads live GUI state
- [ ] User-supplied strings in webviews (`page.html` / `get_config_ui()`) use `textContent` or HTML escaping (never `innerHTML`)
- [ ] No `.DS_Store` or `*.skew.tmp` artifacts committed
- [ ] Documentation / `CHANGELOG.md` updated if user-facing behavior changed
