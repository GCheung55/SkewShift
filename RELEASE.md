# Release Process

Step-by-step checklist for building, tagging, and publishing SkewShift releases (starting at version `0.0.1`) to GitHub Releases and Orca Cloud.

## 1. One-Time Orca Cloud Setup (First Release Only)

- [ ] Build an initial local wheel (`skewshift-0.0.1-py3-none-any.whl`) and upload it in [Orca Cloud](https://cloud.orcaslicer.com/) under **Plugins > Shared > +** to create the plugin listing (select **Slicing-pipeline** or the matching plugin types, add icon and description).
  - Icon upload assets: [docs/images/skewshift-icon-320.png](docs/images/skewshift-icon-320.png) (`320×320`) and [docs/images/skewshift-icon-512.png](docs/images/skewshift-icon-512.png) (`512×512`), rasterized from vector source [docs/images/skewshift-icon.svg](docs/images/skewshift-icon.svg) (dark-theme SVG variant: [docs/images/skewshift-icon-dark.svg](docs/images/skewshift-icon-dark.svg)).
- [ ] Open the listing, click **Edit plugin**, and under **GitHub publishing**, enter `GCheung55/SkewShift` and click **Connect**.
- [ ] Copy the generated **Release workflow URL** (`https://api.orcaslicer.com/api/v1/plugin-publish/plugins/<YOUR-PLUGIN-ID>/releases`).
- [ ] In GitHub (**Settings > Secrets and variables > Actions > Variables**), add repository variable `ORCA_CLOUD_PUBLISH_URL` set to that Release workflow URL (must use `https://`).
- [ ] In GitHub (**Settings > Environments**), create the `orcacloud` environment used by `.github/workflows/publish-orcacloud.yml` and configure deployment protection rules (such as required reviewers or deployment branch/tag policies) to gate OIDC publishing.

## 2. Pre-Release Preparation

- [ ] Pull the latest `main` branch and confirm working tree is clean (`git status -s`) and CI is green on `main`.
- [ ] Create a release preparation branch and bump the semantic version across [src/skewshift/_version.py](src/skewshift/_version.py), [README.md](README.md), and [SECURITY.md](SECURITY.md) (each release must use a semantic version strictly greater than the previous release):
  ```bash
  git checkout -b chore/release-vX.Y.Z
  python scripts/dev.py bump X.Y.Z
  ```
- [ ] Move `[Unreleased]` notes in [CHANGELOG.md](CHANGELOG.md) into a dated section `## [X.Y.Z] - YYYY-MM-DD`, add a new empty `## [Unreleased]` header above it, and update the comparison links at the bottom of the file.
- [ ] Review [docs/orca-cloud.md](docs/orca-cloud.md) and validate all documentation links and listing constraints:
  ```bash
  python scripts/dev.py check-docs
  ```
  - Confirm character count is between `100` and `10,000`.
  - Confirm all non-image links use full `https://` URLs (no relative repository paths).
- [ ] Ensure **Node.js 22+** is installed and build the offline UI HTML bundles (`src/skewshift/ui/page.html` and `src/skewshift/ui/config.html`) before running local tests, type checks, or `build --verify`:
  ```bash
  python scripts/dev.py ui-install
  python scripts/dev.py ui-build
  python scripts/dev.py ui-check
  ```
  - `ui-install` runs `npm --prefix ui ci`; `ui-build` compiles the Vite bundles; `ui-check` runs UI lint, format check, typecheck, coverage tests, and build.
- [ ] Run the full automated quality gate (unit tests + CLI smoke check, UI tests, Ruff, and mypy):
  ```bash
  python scripts/dev.py test
  pytest -m ui -v
  ruff check . && ruff format --check . && mypy src scripts hatch_build.py
  ```

## 3. Build and Local Wheel Verification

- [ ] Remove stale build artifacts, build the pure-Python wheel, and verify it in an isolated offline venv:
  ```bash
  rm -rf dist/ build/ *.egg-info src/*.egg-info
  python scripts/dev.py build --verify
  ```
- [ ] Verify the built filename carries the universal `py3-none-any` suffix (`dist/skewshift-X.Y.Z-py3-none-any.whl`).
- [ ] Generate and inspect the SHA-256 checksum (`dist/SHA256SUMS.txt`) and confirm wheel metadata and assets:
  ```bash
  python scripts/dev.py verify-wheel --write-sha256
  ```
  - Exactly one `skewshift-X.Y.Z.dist-info/` directory containing `METADATA`, `WHEEL` (`Tag: py3-none-any`), and `RECORD`.
  - Bundled `skewshift/ui/config.html`, `skewshift/ui/page.html`, and `skewshift/assets/calibration_{xy,xz,yz}_100mm.stl` are included.
  - `python -m zipfile -l dist/skewshift-X.Y.Z-py3-none-any.whl` can be used for manual inspection.
- [ ] Side-load `dist/skewshift-X.Y.Z-py3-none-any.whl` in **OrcaSlicer Nightly** (**File > Plugins > Browse plugins > Install local plugin > Refresh > Activate**) and run empirical smoke checks:
  - Open the **SkewShift** tab and verify light/dark theme rendering across all four tabs (**Calibrate & Models**, **Profiles**, **Firmware Commands**, and **Guide / How-To**), profile CRUD persistence across restart, and calibration STL materialization.
  - Select **SkewShift Post-Processor** in a process preset's `slicing_pipeline_plugin` (or legacy `post_process_plugin` on older OrcaSlicer builds), check both **Global** and **Preset** modes in its **Config** dialog (default selection, preset override/reset, active plane badges, and double-compensation warning when active or inherited), slice a test model with Arc Fitting enabled, and verify: line 1 has `; SKEWSHIFT_APPLIED`, zero `G2`/`G3` moves remain inside `BODY`, and `.bgcode` mode triggers a recoverable error dialog.

## 4. Tag and Publish GitHub Release

- [ ] Commit the version, documentation, and changelog updates on your release preparation branch and open a PR to `main`:
  ```bash
  git add src/skewshift/_version.py README.md SECURITY.md CHANGELOG.md docs/orca-cloud.md
  git commit -m "chore(release): prepare vX.Y.Z"
  git push -u origin chore/release-vX.Y.Z
  ```
- [ ] Merge the PR into `main` and wait for CI checks on `main` to finish green.
- [ ] Pull the merged `main` commit locally, create an annotated tag matching `vX.Y.Z` (without a `v` in `src/skewshift/_version.py`, with `v` on the git tag), and push only the tag:
  ```bash
  git checkout main && git pull --ff-only origin main
  git tag -a vX.Y.Z -m "Release vX.Y.Z"
  git push origin vX.Y.Z
  ```
  Pushing the tag triggers `.github/workflows/release.yml`, which validates lint/format/types/docs/tests, builds and verifies the wheel, and creates a **Draft** GitHub Release with `skewshift-X.Y.Z-py3-none-any.whl` and `SHA256SUMS.txt`.
- [ ] Review the Draft Release on GitHub, edit release notes as needed, and click **Publish release**.
  - Publishing a normal release creates the `release: published` event that triggers `.github/workflows/publish-orcacloud.yml` to publish to Orca Cloud via OIDC.
  - To publish a GitHub-only release without pushing to Orca Cloud, check **Set as a pre-release** before clicking **Publish release**.

## 5. Post-Publish Verification and Troubleshooting

- [ ] Watch `.github/workflows/release.yml` (on tag push) and `.github/workflows/publish-orcacloud.yml` (on release publish) in GitHub Actions and confirm:
  - `ruff check .`, `ruff format --check .`, `mypy src scripts hatch_build.py`, `scripts/dev.py check-docs`, Node.js 22 UI build steps (`npm --prefix ui ci`, `npm --prefix ui run build`), `pytest -m "not ui"`, wheel build (with `SKEWSHIFT_SKIP_UI_BUILD=1`), wheel metadata validation, and isolated offline venv install pass.
  - `skewshift-X.Y.Z-py3-none-any.whl` and `SHA256SUMS.txt` are attached to the GitHub Release.
  - When `ORCA_CLOUD_PUBLISH_URL` is configured (and not a pre-release), the OIDC publish step prints `{ "status": "201", "version": "X.Y.Z", "level": ... }` without dumping `response.json` to logs.
- [ ] Open the plugin page on Orca Cloud and verify the new version, changelog, and updated description from [docs/orca-cloud.md](docs/orca-cloud.md).
- [ ] In OrcaSlicer Nightly (signed in to Orca Cloud), open **File > Plugins > Refresh**, install/update SkewShift, and confirm it activates with zero permission prompts.

### Orca Cloud Publish Troubleshooting
- **HTTP `401`:** `GCheung55/SkewShift` is not connected to the plugin URL in `ORCA_CLOUD_PUBLISH_URL`. Re-check **Edit plugin > GitHub publishing** in Orca Cloud.
- **Version error:** The release tag (`X.Y.Z`) is not strictly greater than the current version published on Orca Cloud. Bump to a higher patch/minor version.
- **HTTP `503`:** Orca Cloud's automated security check did not finish before timeout. Re-run the failed GitHub Actions job (re-running a successful release fails safely with no side effects).
