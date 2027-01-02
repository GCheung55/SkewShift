"""Unit tests for `scripts/dev.py` subcommands and helpers."""

from __future__ import annotations

import hashlib
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from scripts import dev

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_read_current_version_matches_package() -> None:
    import skewshift

    assert dev.read_current_version(REPO_ROOT) == skewshift.__version__


def test_resolve_python_prefers_local_and_worktree_venv(tmp_path: Path) -> None:
    fake_main = tmp_path / "main_repo"
    main_venv_py = fake_main / ".venv" / "bin" / "python"
    main_venv_py.parent.mkdir(parents=True)
    main_venv_py.write_text("#!/bin/sh\n", encoding="utf-8")

    # Local .venv takes precedence directly.
    assert dev.resolve_python(fake_main) == main_venv_py

    # Simulated git worktree falls back to main repo's .venv via git rev-parse.
    subprocess.run(["git", "init", str(fake_main)], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(fake_main), "config", "user.name", "Test"],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "-C", str(fake_main), "config", "user.email", "test@example.com"],
        check=True,
        capture_output=True,
    )
    (fake_main / "README.md").write_text("# Test\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(fake_main), "add", "README.md"], check=True)
    subprocess.run(
        ["git", "-C", str(fake_main), "commit", "-m", "init"],
        check=True,
        capture_output=True,
    )
    wt_dir = fake_main / ".worktrees" / "wt1"
    subprocess.run(
        ["git", "-C", str(fake_main), "worktree", "add", "-b", "wt1", str(wt_dir)],
        check=True,
        capture_output=True,
    )

    assert dev.resolve_python(wt_dir).resolve() == main_venv_py.resolve()


def test_bump_updates_version_and_docs_and_rejects_bad_semver(tmp_path: Path) -> None:
    ver_file = tmp_path / "src" / "skewshift" / "_version.py"
    ver_file.parent.mkdir(parents=True)
    ver_file.write_text('__version__ = "0.0.1"\n', encoding="utf-8")
    (tmp_path / "README.md").write_text(
        "Install `skewshift-0.0.1-py3-none-any.whl` now.\n", encoding="utf-8"
    )
    (tmp_path / "SECURITY.md").write_text("| `0.0.1` | Yes |\n", encoding="utf-8")

    old_v, new_v, updated = dev._bump_version_with_files("0.0.2", repo_root=tmp_path)
    assert (old_v, new_v) == ("0.0.1", "0.0.2")
    assert ver_file in updated
    assert '__version__ = "0.0.2"' in ver_file.read_text(encoding="utf-8")
    readme_out = (tmp_path / "README.md").read_text(encoding="utf-8")
    assert "skewshift-0.0.2-py3-none-any.whl" in readme_out
    assert "| `0.0.2` | Yes |" in (tmp_path / "SECURITY.md").read_text(encoding="utf-8")

    with pytest.raises(ValueError, match=r"MAJOR\.MINOR\.PATCH"):
        dev.bump_version("v0.0.2", repo_root=tmp_path)


def test_check_docs_passes_on_repo_and_flags_broken_links(tmp_path: Path) -> None:
    count = dev.check_docs(repo_root=REPO_ROOT)
    assert count >= 6

    (tmp_path / "README.md").write_text("See [missing](missing.md).\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"broken link: missing\.md"):
        dev.check_docs(repo_root=tmp_path)

    bad_oc = tmp_path / "docs"
    bad_oc.mkdir()
    (tmp_path / "README.md").write_text("# OK\n", encoding="utf-8")
    (bad_oc / "orca-cloud.md").write_text("Short text with [rel](README.md).\n", encoding="utf-8")
    with pytest.raises(ValueError, match="between 100 and 10000"):
        dev.check_docs(repo_root=tmp_path)


def test_verify_wheel_rejects_invalid_metadata_and_accepts_clean_wheel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad_whl = tmp_path / "dist" / "skewshift-0.0.1-py3-none-any.whl"
    bad_whl.parent.mkdir(parents=True)
    with zipfile.ZipFile(bad_whl, "w") as zf:
        zf.writestr("skewshift/__init__.py", "__version__ = '0.0.1'\n")
        zf.writestr("skewshift/_version.py", "__version__ = '0.0.1'\n")
        zf.writestr("skewshift/py.typed", "")
        zf.writestr("skewshift/ui/config.html", "<html/>")
        zf.writestr("skewshift/ui/page.html", "<html/>")
        for stl_name in ("calibration_xy_100mm.stl", "calibration_xyz_80mm.stl"):
            zf.writestr(f"skewshift/assets/{stl_name}", "solid\n")
        zf.writestr("skewshift-0.0.1.dist-info/WHEEL", "Tag: py3-none-any\n")
        zf.writestr(
            "skewshift-0.0.1.dist-info/METADATA",
            "Name: SkewShift\nVersion: 0.0.1\nProvides-Extra: dev\n",
        )
        zf.writestr("skewshift-0.0.1.dist-info/RECORD", "")

    with pytest.raises(ValueError, match="Provides-Extra"):
        dev.verify_wheel(repo_root=tmp_path, wheel_path=bad_whl)

    # Missing ui/config.html is rejected cleanly.
    no_cfg_whl = tmp_path / "dist" / "skewshift-0.0.1-no-cfg.whl"
    with zipfile.ZipFile(no_cfg_whl, "w") as zf:
        zf.writestr("skewshift/__init__.py", "__version__ = '0.0.1'\n")
        zf.writestr("skewshift/_version.py", "__version__ = '0.0.1'\n")
        zf.writestr("skewshift/py.typed", "")
        zf.writestr("skewshift/ui/page.html", "<html/>")
        for stl_name in ("calibration_xy_100mm.stl", "calibration_xyz_80mm.stl"):
            zf.writestr(f"skewshift/assets/{stl_name}", "solid\n")
        zf.writestr("skewshift-0.0.1.dist-info/WHEEL", "Tag: py3-none-any\n")
        zf.writestr("skewshift-0.0.1.dist-info/METADATA", "Name: SkewShift\nVersion: 0.0.1\n")
        zf.writestr("skewshift-0.0.1.dist-info/RECORD", "")

    with pytest.raises(ValueError, match=r"skewshift/ui/config\.html"):
        dev.verify_wheel(repo_root=tmp_path, wheel_path=no_cfg_whl)

    # Clean wheel verifies metadata and writes SHA256SUMS.txt (subprocess calls mocked).
    good_whl = tmp_path / "dist" / "skewshift-0.0.1-py3-none-any.whl"
    with zipfile.ZipFile(good_whl, "w") as zf:
        zf.writestr("skewshift/__init__.py", "__version__ = '0.0.1'\n")
        zf.writestr("skewshift/_version.py", "__version__ = '0.0.1'\n")
        zf.writestr("skewshift/py.typed", "")
        zf.writestr("skewshift/ui/config.html", "<html/>")
        zf.writestr("skewshift/ui/page.html", "<html/>")
        for stl_name in ("calibration_xy_100mm.stl", "calibration_xyz_80mm.stl"):
            zf.writestr(f"skewshift/assets/{stl_name}", "solid\n")
        zf.writestr("skewshift-0.0.1.dist-info/WHEEL", "Tag: py3-none-any\n")
        zf.writestr("skewshift-0.0.1.dist-info/METADATA", "Name: SkewShift\nVersion: 0.0.1\n")
        zf.writestr("skewshift-0.0.1.dist-info/RECORD", "")

    recorded_cmds: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        recorded_cmds.append(cmd)
        if len(cmd) >= 3 and cmd[1:3] == ["-m", "venv"]:
            vpy = Path(cmd[3]) / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
            vpy.parent.mkdir(parents=True, exist_ok=True)
            vpy.write_text("", encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    verified = dev.verify_wheel(repo_root=tmp_path, wheel_path=good_whl, write_sha256=True)
    assert verified == good_whl
    verify_cmd = next(cmd for cmd in recorded_cmds if "-c" in cmd)
    assert "skewshift-initial-config" in verify_cmd[verify_cmd.index("-c") + 1]
    sums_text = (tmp_path / "dist" / "SHA256SUMS.txt").read_text(encoding="utf-8")
    expected_digest = hashlib.sha256(good_whl.read_bytes()).hexdigest()
    assert sums_text == f"{expected_digest}  {good_whl.name}\n"


def test_main_cli_check_docs_and_error_exit(capsys: pytest.CaptureFixture[str]) -> None:
    assert dev.main(["check-docs"]) == 0
    assert "all links valid" in capsys.readouterr().out

    assert dev.main(["bump", "not-semver"]) == 1
    assert "dev.py error:" in capsys.readouterr().err


def test_check_docs_reference_links_and_balanced_parentheses(tmp_path: Path) -> None:
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "note(1).md").write_text("# Note\n", encoding="utf-8")
    (tmp_path / "README.md").write_text(
        "Valid [paren](docs/note(1).md) and [ref].\n\n[ref]: docs/note(1).md\n",
        encoding="utf-8",
    )
    assert dev.check_docs(repo_root=tmp_path) == 2

    # Broken reference-style link definition is caught.
    (tmp_path / "README.md").write_text("See [bad].\n\n[bad]: missing.md\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"broken reference link: missing\.md"):
        dev.check_docs(repo_root=tmp_path)

    # Disallowed relative reference-style link in docs/orca-cloud.md is caught.
    (tmp_path / "README.md").write_text("# OK\n", encoding="utf-8")
    (docs_dir / "orca-cloud.md").write_text(
        ("SkewShift description text. " * 5) + "\n\n[rel]: ../README.md\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match=r"must use a full https:// URL"):
        dev.check_docs(repo_root=tmp_path)

    # Missing target with balanced parentheses is caught.
    (docs_dir / "orca-cloud.md").unlink()
    (tmp_path / "README.md").write_text("See [bad](docs/missing(1).md).\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"broken link: docs/missing\(1\)\.md"):
        dev.check_docs(repo_root=tmp_path)


def test_run_tests_arc_detection_catches_padded_and_spaceless_arcs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert dev._line_has_arc_command("G2 X10 Y10 I5 J0") is True
    assert dev._line_has_arc_command("G02 X10 Y10 I5 J0") is True
    assert dev._line_has_arc_command("G3X10Y10I5J0") is True
    assert dev._line_has_arc_command("G03X10Y10R5") is True
    assert dev._line_has_arc_command("G20") is False
    assert dev._line_has_arc_command("G21") is False
    assert dev._line_has_arc_command("G28 X Y") is False
    assert dev._line_has_arc_command("G1 X10 Y10 ; G2 comment") is False

    fixture = tmp_path / "tests" / "fixtures" / "marlin.gcode"
    fixture.parent.mkdir(parents=True)
    fixture.write_text("; LAYER_CHANGE\nG1 X10 Y10\n", encoding="utf-8")

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if "--output" in cmd:
            out_path = Path(cmd[cmd.index("--output") + 1])
            out_path.write_text("; SKEWSHIFT_APPLIED\nG02X10Y10I5J0\n", encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(ValueError, match="still contains arc move"):
        dev.run_tests(repo_root=tmp_path)


def test_resolve_npm_platform_and_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    # POSIX uses `npm`.
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(dev.shutil, "which", lambda name: "/usr/bin/npm" if name == "npm" else None)
    assert dev.resolve_npm() == "/usr/bin/npm"

    # Windows prefers `npm.cmd`.
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(
        dev.shutil,
        "which",
        lambda name: f"C:\\nodejs\\{name}" if name in {"npm.cmd", "npm"} else None,
    )
    assert dev.resolve_npm() == "C:\\nodejs\\npm.cmd"

    # Windows falls back to `npm` if `npm.cmd` is absent.
    monkeypatch.setattr(
        dev.shutil,
        "which",
        lambda name: "C:\\nodejs\\npm" if name == "npm" else None,
    )
    assert dev.resolve_npm() == "C:\\nodejs\\npm"

    # Missing executable raises a clear FileNotFoundError.
    monkeypatch.setattr(dev.shutil, "which", lambda name: None)
    with pytest.raises(
        FileNotFoundError,
        match=r"npm executable not found on PATH; install Node\.js 22\+ to run UI commands\.",
    ):
        dev.resolve_npm()


@pytest.mark.parametrize(
    ("helper_name", "expected_args"),
    [
        ("ui_install", ["--prefix", "ui", "ci"]),
        ("ui_build", ["--prefix", "ui", "run", "build"]),
        ("ui_test", ["--prefix", "ui", "run", "test"]),
    ],
)
def test_ui_helpers_invoke_expected_npm_command(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    helper_name: str,
    expected_args: list[str],
) -> None:
    calls: list[tuple[list[str], Path | None, bool]] = []

    monkeypatch.setattr(dev, "resolve_npm", lambda: "/opt/node/bin/npm")

    def fake_run(
        cmd: list[str],
        *,
        cwd: Path | None = None,
        check: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        calls.append((cmd, cwd, check))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    getattr(dev, helper_name)(repo_root=tmp_path)

    assert calls == [(["/opt/node/bin/npm", *expected_args], tmp_path, True)]


def test_ui_check_runs_all_scripts_in_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    resolve_calls = 0
    calls: list[tuple[list[str], Path | None, bool]] = []

    def fake_resolve_npm() -> str:
        nonlocal resolve_calls
        resolve_calls += 1
        return "/opt/node/bin/npm"

    def fake_run(
        cmd: list[str],
        *,
        cwd: Path | None = None,
        check: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        calls.append((cmd, cwd, check))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(dev, "resolve_npm", fake_resolve_npm)
    monkeypatch.setattr(subprocess, "run", fake_run)

    dev.ui_check(repo_root=tmp_path)

    assert resolve_calls == 1
    assert dev.UI_CHECK_SCRIPTS == ("lint", "format:check", "typecheck", "test:coverage", "build")
    assert calls == [
        (["/opt/node/bin/npm", "--prefix", "ui", "run", script], tmp_path, True)
        for script in ("lint", "format:check", "typecheck", "test:coverage", "build")
    ]


def test_ui_check_stops_on_first_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    invoked_scripts: list[str] = []

    monkeypatch.setattr(dev, "resolve_npm", lambda: "/opt/node/bin/npm")

    def fake_run(
        cmd: list[str],
        *,
        cwd: Path | None = None,
        check: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        script = cmd[-1]
        invoked_scripts.append(script)
        if script == "format:check":
            raise subprocess.CalledProcessError(1, cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)

    with pytest.raises(subprocess.CalledProcessError):
        dev.ui_check(repo_root=tmp_path)

    assert invoked_scripts == ["lint", "format:check"]


@pytest.mark.parametrize("subcommand", ["ui-install", "ui-build", "ui-test", "ui-check"])
def test_main_ui_subcommands_exit_zero(monkeypatch: pytest.MonkeyPatch, subcommand: str) -> None:
    calls: list[list[str]] = []

    monkeypatch.setattr(dev, "resolve_npm", lambda: "/opt/node/bin/npm")

    def fake_run(
        cmd: list[str],
        *,
        cwd: Path | None = None,
        check: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        assert cwd == dev.REPO_ROOT
        assert check is True
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert dev.main([subcommand]) == 0
    assert len(calls) == (len(dev.UI_CHECK_SCRIPTS) if subcommand == "ui-check" else 1)


@pytest.mark.parametrize("subcommand", ["ui-install", "ui-build", "ui-test", "ui-check"])
def test_main_ui_subcommands_exit_one_on_missing_npm_and_failure(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    subcommand: str,
) -> None:
    def raise_missing() -> str:
        raise FileNotFoundError("npm executable not found on PATH")

    monkeypatch.setattr(dev, "resolve_npm", raise_missing)
    assert dev.main([subcommand]) == 1
    assert "dev.py error:" in capsys.readouterr().err

    monkeypatch.setattr(dev, "resolve_npm", lambda: "/opt/node/bin/npm")

    def raise_called_process_error(
        cmd: list[str],
        *,
        cwd: Path | None = None,
        check: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        raise subprocess.CalledProcessError(2, cmd)

    monkeypatch.setattr(subprocess, "run", raise_called_process_error)
    assert dev.main([subcommand]) == 1
    assert "dev.py error:" in capsys.readouterr().err


def test_ensure_compiled_ui_behavior(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Path] = []
    monkeypatch.setattr(dev, "ui_build", lambda *, repo_root: calls.append(repo_root))

    # Missing HTML + missing node_modules -> skip.
    dev._ensure_compiled_ui(tmp_path)
    assert calls == []

    # Missing HTML + present node_modules -> trigger ui_build.
    (tmp_path / "ui" / "node_modules").mkdir(parents=True)
    dev._ensure_compiled_ui(tmp_path)
    assert calls == [tmp_path]

    # Present HTML -> skip even with node_modules present.
    ui_dir = tmp_path / "src" / "skewshift" / "ui"
    ui_dir.mkdir(parents=True)
    (ui_dir / "page.html").write_text("<html></html>\n", encoding="utf-8")
    (ui_dir / "config.html").write_text("<html></html>\n", encoding="utf-8")
    calls.clear()
    dev._ensure_compiled_ui(tmp_path)
    assert calls == []
