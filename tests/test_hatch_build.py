"""Unit tests for the custom Hatchling build hook in `hatch_build.py`."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

import hatch_build


def _make_hook(root: Path, *, target_name: str = "wheel") -> hatch_build.CustomBuildHook:
    return hatch_build.CustomBuildHook(
        root=str(root),
        config={},
        build_config={},
        metadata={},
        directory=str(root / "dist"),
        target_name=target_name,
    )


def _create_html_artifacts(root: Path) -> None:
    ui_dir = root / "src" / "skewshift" / "ui"
    ui_dir.mkdir(parents=True, exist_ok=True)
    (ui_dir / "page.html").write_text("<html></html>\n", encoding="utf-8")
    (ui_dir / "config.html").write_text("<html>__SKEWSHIFT_INITIAL_CONFIG__</html>\n", "utf-8")


def test_hook_skips_editable_and_non_wheel_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_run(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("subprocess.run should not be called")

    monkeypatch.setattr(hatch_build.subprocess, "run", fail_run)

    _make_hook(tmp_path, target_name="wheel").initialize("editable", {})
    _make_hook(tmp_path, target_name="sdist").initialize("standard", {})


def test_hook_skip_env_succeeds_when_artifacts_exist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _create_html_artifacts(tmp_path)
    monkeypatch.setenv("SKEWSHIFT_SKIP_UI_BUILD", "1")

    def fail_run(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("subprocess.run should not be called")

    monkeypatch.setattr(hatch_build.subprocess, "run", fail_run)
    _make_hook(tmp_path).initialize("standard", {})


def test_hook_skip_env_raises_when_artifacts_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ui_dir = tmp_path / "src" / "skewshift" / "ui"
    ui_dir.mkdir(parents=True)
    (ui_dir / "page.html").write_text("<html></html>\n", encoding="utf-8")
    monkeypatch.setenv("SKEWSHIFT_SKIP_UI_BUILD", "1")

    with pytest.raises(RuntimeError, match=r"src/skewshift/ui/config\.html.*ui-build"):
        _make_hook(tmp_path).initialize("standard", {})


def test_hook_raises_when_node_modules_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SKEWSHIFT_SKIP_UI_BUILD", raising=False)

    with pytest.raises(RuntimeError, match="ui-install"):
        _make_hook(tmp_path).initialize("standard", {})


def test_hook_raises_when_npm_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "ui" / "node_modules").mkdir(parents=True)
    monkeypatch.delenv("SKEWSHIFT_SKIP_UI_BUILD", raising=False)
    monkeypatch.setattr(hatch_build.shutil, "which", lambda _name: None)

    with pytest.raises(RuntimeError, match=r"Node\.js 22\+"):
        _make_hook(tmp_path).initialize("standard", {})


def test_hook_builds_artifacts_and_supports_windows_npm_cmd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "ui" / "node_modules").mkdir(parents=True)
    monkeypatch.delenv("SKEWSHIFT_SKIP_UI_BUILD", raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(
        hatch_build.shutil,
        "which",
        lambda name: "C:\\Program Files\\nodejs\\npm.cmd" if name == "npm.cmd" else None,
    )

    calls: list[tuple[list[str], Path | None, bool]] = []

    def fake_run(
        cmd: list[str], *, cwd: Path | None = None, check: bool = False
    ) -> subprocess.CompletedProcess[str]:
        calls.append((cmd, cwd, check))
        _create_html_artifacts(tmp_path)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(hatch_build.subprocess, "run", fake_run)
    _make_hook(tmp_path).initialize("standard", {})

    assert calls == [
        (["C:\\Program Files\\nodejs\\npm.cmd", "--prefix", "ui", "run", "build"], tmp_path, True)
    ]


def test_hook_builds_on_posix_and_checks_post_build_artifacts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "ui" / "node_modules").mkdir(parents=True)
    monkeypatch.delenv("SKEWSHIFT_SKIP_UI_BUILD", raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(
        hatch_build.shutil,
        "which",
        lambda name: "/usr/bin/npm" if name == "npm" else None,
    )

    calls: list[tuple[list[str], Path | None, bool]] = []

    def fake_run_missing_output(
        cmd: list[str], *, cwd: Path | None = None, check: bool = False
    ) -> subprocess.CompletedProcess[str]:
        calls.append((cmd, cwd, check))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(hatch_build.subprocess, "run", fake_run_missing_output)
    with pytest.raises(RuntimeError, match=r"page\.html.*config\.html"):
        _make_hook(tmp_path).initialize("standard", {})

    assert calls == [(["/usr/bin/npm", "--prefix", "ui", "run", "build"], tmp_path, True)]
