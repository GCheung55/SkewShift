# Release Process

Step-by-step checklist for building, tagging, and publishing SkewShift releases (starting at version `0.0.1`) to GitHub Releases and Orca Cloud.

## 1. One-Time Orca Cloud Setup (First Release Only)

- [ ] Build an initial local wheel (`skewshift-0.0.1-py3-none-any.whl`) and upload it in [Orca Cloud](https://cloud.orcaslicer.com/) under **Plugins > Shared > +** to create the plugin listing (select **Slicing-pipeline** or the matching plugin types, add icon and description).
- [ ] Open the listing, click **Edit plugin**, and under **GitHub publishing**, enter `GCheung55/SkewShift` and click **Connect**.
- [ ] Copy the generated **Release workflow URL** (`https://api.orcaslicer.com/api/v1/plugin-publish/plugins/<YOUR-PLUGIN-ID>/releases`).
- [ ] In GitHub (**Settings > Secrets and variables > Actions > Variables**), add repository variable `ORCA_CLOUD_PUBLISH_URL` set to that Release workflow URL.

## 2. Pre-Release Preparation

- [ ] Pull the latest `main` branch and confirm working tree is clean (`git status -s`) and CI is green on `main`.
- [ ] Update `version` in `pyproject.toml` (starting at `0.0.1`; each release must use a semantic version strictly greater than the previous release).
- [ ] Move `[Unreleased]` notes in [CHANGELOG.md](CHANGELOG.md) into a dated section `## [X.Y.Z] - YYYY-MM-DD`, add a new empty `## [Unreleased]` header above it, and update the comparison links at the bottom of the file.
- [ ] Review [docs/orca-cloud.md](docs/orca-cloud.md):
  - Confirm character count is between `100` and `10,000` (`wc -m docs/orca-cloud.md`).
  - Confirm all non-image links use full `https://` URLs (no relative repository paths).
- [ ] Run the full automated test suite and confirm zero failures:
  ```bash
  pytest
  ```

## 3. Build and Local Wheel Verification

- [ ] Remove stale build artifacts and build the pure-Python wheel:
  ```bash
  rm -rf dist/ build/ *.egg-info src/*.egg-info
  python -m build --wheel
  ```
- [ ] Verify the built filename carries the universal `py3-none-any` suffix (`dist/skewshift-X.Y.Z-py3-none-any.whl`).
- [ ] Inspect the wheel archive (`python -m zipfile -l dist/skewshift-X.Y.Z-py3-none-any.whl`) and confirm:
  - Exactly one `skewshift-X.Y.Z.dist-info/` directory containing `METADATA`, `WHEEL` (`Tag: py3-none-any`), and `RECORD`.
  - Bundled `skewshift/ui/page.html` and `skewshift/assets/calibration_{xy,xz,yz}_100mm.stl` are included.
- [ ] Generate and inspect the SHA-256 checksum:
  ```bash
  shasum -a 256 dist/skewshift-X.Y.Z-py3-none-any.whl > dist/skewshift-X.Y.Z-py3-none-any.whl.sha256
  ```
- [ ] Side-load `dist/skewshift-X.Y.Z-py3-none-any.whl` in **OrcaSlicer Nightly** (**File > Plugins > Browse plugins > Install local plugin > Refresh > Activate**) and run empirical smoke checks:
  - Open the **SkewShift** tab and verify light/dark theme rendering, profile CRUD persistence across restart, and calibration STL materialization.
  - Select **SkewShift Post-Processor** in a process preset's `post_process_plugin`, choose a test profile in its **Config** dialog, slice a test model with Arc Fitting enabled, and verify: line 1 has `; SKEWSHIFT_APPLIED`, zero `G2`/`G3` moves remain inside `BODY`, and `.bgcode` mode triggers a recoverable error dialog.

## 4. Tag and Publish GitHub Release

- [ ] Commit the version and changelog updates:
  ```bash
  git add pyproject.toml CHANGELOG.md docs/orca-cloud.md
  git commit -m "chore(release): prepare vX.Y.Z"
  ```
- [ ] Create an annotated tag matching `vX.Y.Z` (without a `v` in `pyproject.toml`, with `v` on the git tag) and push `main` with tags:
  ```bash
  git tag -a vX.Y.Z -m "Release vX.Y.Z"
  git push origin main --follow-tags
  ```
- [ ] Publish the GitHub Release (creates the `release: published` event that triggers `.github/workflows/release.yml`):
  ```bash
  gh release create vX.Y.Z --title "vX.Y.Z" --notes-from-tag
  ```
  *(Or publish the release in the GitHub Releases web UI using the `vX.Y.Z` tag and the matching `CHANGELOG.md` notes.)*

## 5. Post-Publish Verification and Troubleshooting

- [ ] Watch the `.github/workflows/release.yml` run on GitHub Actions and confirm:
  - `pytest` and wheel validation pass.
  - `skewshift-X.Y.Z-py3-none-any.whl` and `.sha256` are attached to the GitHub Release.
  - When `ORCA_CLOUD_PUBLISH_URL` is configured, the OIDC publish step prints `{ "status": "201", "version": "X.Y.Z", "level": ... }` without dumping `response.json` to logs.
- [ ] Open the plugin page on Orca Cloud and verify the new version, changelog, and updated description from [docs/orca-cloud.md](docs/orca-cloud.md).
- [ ] In OrcaSlicer Nightly (signed in to Orca Cloud), open **File > Plugins > Refresh**, install/update SkewShift, and confirm it activates with zero permission prompts.

### Orca Cloud Publish Troubleshooting
- **HTTP `401`:** `GCheung55/SkewShift` is not connected to the plugin URL in `ORCA_CLOUD_PUBLISH_URL`. Re-check **Edit plugin > GitHub publishing** in Orca Cloud.
- **Version error:** The release tag (`X.Y.Z`) is not strictly greater than the current version published on Orca Cloud. Bump to a higher patch/minor version.
- **HTTP `503`:** Orca Cloud's automated security check did not finish before timeout. Re-run the failed GitHub Actions job (re-running a successful release fails safely with no side effects).
