"""Validation checks for OrcaCloud release metadata and publishing workflows."""

from __future__ import annotations

import pathlib
import re

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
ORCA_CLOUD_DOC = REPO_ROOT / "docs" / "orca-cloud.md"
RELEASE_DOC = REPO_ROOT / "RELEASE.md"
RELEASE_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "release.yml"
ORCACLOUD_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "publish-orcacloud.yml"


def test_orca_cloud_description_meets_platform_constraints() -> None:
    text = ORCA_CLOUD_DOC.read_text(encoding="utf-8")
    assert 100 <= len(text) <= 10000

    for match in re.finditer(r"!\[[^\]]*\]\(([^)]+)\)", text):
        target = match.group(1)
        assert not target.startswith(("http://", "https://")), (
            f"Image path in docs/orca-cloud.md should be repo-relative, got {target!r}"
        )
        resolved = (ORCA_CLOUD_DOC.parent / target).resolve()
        assert resolved.is_file(), f"Missing image asset referenced by docs/orca-cloud.md: {target}"

    for match in re.finditer(r"(?<!!)\[[^\]]+\]\(([^)]+)\)", text):
        target = match.group(1)
        assert target.startswith(("https://", "#")), (
            f"Non-image link in docs/orca-cloud.md must be a full https:// URL, got {target!r}"
        )


def test_release_workflow_creates_draft_github_release_only() -> None:
    workflow = RELEASE_WORKFLOW.read_text(encoding="utf-8")
    for required_fragment in (
        "tags:",
        '"v*"',
        'pytest -m "not ui"',
        "SHA256SUMS.txt",
        "gh release create",
        "--draft",
    ):
        assert required_fragment in workflow, f"Missing {required_fragment!r} in release.yml"

    assert "audience=orcacloud" not in workflow
    assert "id-token: write" not in workflow


def test_publish_orcacloud_workflow_configures_safe_oidc_publish() -> None:
    workflow = ORCACLOUD_WORKFLOW.read_text(encoding="utf-8")
    for required_fragment in (
        "types: [published]",
        "!github.event.release.prerelease",
        "ORCA_CLOUD_PUBLISH_URL",
        "id-token: write",
        "audience=orcacloud",
        "docs/orca-cloud.md",
        '--form-string "metadata=$metadata"',
        '(.release.body // "")[0:4000]',
        "trap 'rm -f response.json' EXIT",
        "'{status: $status, version, level: .security.level}'",
    ):
        assert required_fragment in workflow, (
            f"Missing {required_fragment!r} in publish-orcacloud.yml"
        )

    assert '-F "metadata=$metadata"' not in workflow
    assert "head -c 4000" not in workflow
    assert "cat response.json" not in workflow


def test_publish_orcacloud_workflow_hardens_permissions_integrity_and_transport() -> None:
    workflow = ORCACLOUD_WORKFLOW.read_text(encoding="utf-8")

    # Workflow-level permissions are empty; job-level permissions & environment gate are set.
    jobs_idx = workflow.index("\njobs:\n")
    top_level = workflow[:jobs_idx]
    jobs_section = workflow[jobs_idx:]
    assert "\npermissions: {}\n" in top_level
    assert "id-token: write" not in top_level
    assert "    environment: orcacloud\n" in jobs_section
    assert "    permissions:\n      id-token: write\n      contents: read\n" in jobs_section

    # Exact versioned wheel & SHA256SUMS verification before publishing; no wildcard globbing.
    for required_fragment in (
        'expected_wheel="skewshift-${RELEASE_TAG#v}-py3-none-any.whl"',
        '--pattern "$expected_wheel"',
        '--pattern "SHA256SUMS.txt"',
        "(cd dist && sha256sum -c SHA256SUMS.txt)",
        'python3 scripts/dev.py verify-wheel --wheel "dist/${expected_wheel}"',
        'if [[ "$PUBLISH_URL" != https://* ]]; then',
        "--proto '=https' --tlsv1.2",
    ):
        assert required_fragment in workflow, (
            f"Missing {required_fragment!r} in publish-orcacloud.yml"
        )

    assert "skewshift-*-py3-none-any.whl" not in workflow
    assert workflow.index('if [[ "$PUBLISH_URL" != https://* ]]; then') < workflow.index(
        "ACTIONS_ID_TOKEN_REQUEST_URL"
    )
    assert workflow.index("scripts/dev.py verify-wheel") < workflow.index(
        "ACTIONS_ID_TOKEN_REQUEST_URL"
    )


def test_release_doc_mentions_orcacloud_environment() -> None:
    release_doc = RELEASE_DOC.read_text(encoding="utf-8")
    assert "`orcacloud`" in release_doc
    assert "Settings > Environments" in release_doc


def test_release_workflow_runs_lint_typecheck_and_doc_checks() -> None:
    workflow = RELEASE_WORKFLOW.read_text(encoding="utf-8")
    for required_fragment in (
        "ruff check .",
        "ruff format --check .",
        "mypy src scripts",
        "python3 scripts/dev.py check-docs",
    ):
        assert required_fragment in workflow, f"Missing {required_fragment!r} in release.yml"


def test_publish_orcacloud_workflow_validates_release_tag_and_docs() -> None:
    workflow = ORCACLOUD_WORKFLOW.read_text(encoding="utf-8")
    for required_fragment in (
        'RELEASE_TAG: "${{ github.event.release.tag_name }}"',
        r'[[ ! "$RELEASE_TAG" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]',
        'expected_wheel="skewshift-${RELEASE_TAG#v}-py3-none-any.whl"',
        'version="${RELEASE_TAG#v}"',
        "python3 scripts/dev.py check-docs",
    ):
        assert required_fragment in workflow, (
            f"Missing {required_fragment!r} in publish-orcacloud.yml"
        )
    assert "GITHUB_REF_NAME" not in workflow


def test_dependabot_monitors_github_actions_and_pip() -> None:
    dependabot = (REPO_ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
    assert 'package-ecosystem: "github-actions"' in dependabot
    assert 'package-ecosystem: "pip"' in dependabot
