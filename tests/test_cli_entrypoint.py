"""Tests for the standalone `skewshift` console script and `python -m skewshift`."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from skewshift import __version__
from skewshift.gcode_processor import main

REPO_ROOT = Path(__file__).resolve().parents[1]
MARLIN_FIXTURE = REPO_ROOT / "tests" / "fixtures" / "marlin.gcode"


def _src_env() -> dict[str, str]:
    env = os.environ.copy()
    src_dir = str(REPO_ROOT / "src")
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = f"{src_dir}{os.pathsep}{existing}" if existing else src_dir
    return env


def test_pyproject_declares_skewshift_script_entrypoint() -> None:
    with (REPO_ROOT / "pyproject.toml").open("rb") as f:
        data = tomllib.load(f)
    assert data["project"]["scripts"]["skewshift"] == "skewshift.gcode_processor:main"


def test_python_m_skewshift_version_and_gcode_processing(tmp_path: Path) -> None:
    ver_proc = subprocess.run(
        [sys.executable, "-m", "skewshift", "--version"],
        cwd=REPO_ROOT,
        env=_src_env(),
        capture_output=True,
        text=True,
        check=True,
    )
    assert ver_proc.stdout.strip() == f"skewshift {__version__}"

    out_gcode = tmp_path / "marlin_out.gcode"
    run_proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "skewshift",
            "--input",
            str(MARLIN_FIXTURE),
            "--output",
            str(out_gcode),
            "--s-xy",
            "0.002",
            "--verify-idempotent",
        ],
        cwd=REPO_ROOT,
        env=_src_env(),
        capture_output=True,
        text=True,
        check=True,
    )
    assert "SliceStats(" in run_proc.stdout

    lines = out_gcode.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith('; SKEWSHIFT_APPLIED profile="cli"')
    for line in lines:
        code = line.split(";", 1)[0].strip()
        assert not re.search(r"(?:^|\s)G0*[23](?![\d.])", code, re.IGNORECASE)

    # Re-running against already-compensated output exits cleanly with code 1.
    rc_dup = main(
        [
            "--input",
            str(out_gcode),
            "--output",
            str(tmp_path / "marlin_out_2.gcode"),
            "--s-xy",
            "0.002",
        ]
    )
    assert rc_dup == 1


def test_cli_rejects_bgcode_missing_file_and_bad_bounds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bgcode = tmp_path / "part.bgcode"
    bgcode.write_bytes(b"GCDE\x01\x00\x00\x00binary")
    rc_bg = main(["--input", str(bgcode), "--output", str(tmp_path / "out.gcode")])
    assert rc_bg == 1
    assert "binary G-code" in capsys.readouterr().err

    rc_missing = main(
        ["--input", str(tmp_path / "nope.gcode"), "--output", str(tmp_path / "out.gcode")]
    )
    assert rc_missing == 1
    assert "unable to read input" in capsys.readouterr().err

    with pytest.raises(SystemExit) as exc_info:
        main(
            [
                "--input",
                str(MARLIN_FIXTURE),
                "--output",
                str(tmp_path / "out.gcode"),
                "--bounds",
                "0,256,0",
            ]
        )
    assert exc_info.value.code == 2


def test_cli_rejects_profile_name_with_newline_injection(tmp_path: Path) -> None:
    out_gcode = tmp_path / "injected_out.gcode"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "skewshift.gcode_processor",
            "--input",
            str(MARLIN_FIXTURE),
            "--output",
            str(out_gcode),
            "--profile",
            "cli-a\nM117 INERT_CLI_MARKER",
            "--s-xy",
            "0.001",
        ],
        cwd=REPO_ROOT,
        env=_src_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1
    assert "control characters" in proc.stderr
    assert not out_gcode.exists()


def test_cli_in_place_atomic_rewrite_and_error_cleanup(tmp_path: Path) -> None:
    import stat

    # Same-file --input == --output succeeds atomically and preserves POSIX mode bits.
    in_place = tmp_path / "inplace.gcode"
    in_place.write_text(MARLIN_FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    if sys.platform != "win32":
        in_place.chmod(0o644)

    rc = main(
        [
            "--input",
            str(in_place),
            "--output",
            str(in_place),
            "--s-xy",
            "0.002",
            "--verify-idempotent",
        ]
    )
    assert rc == 0
    lines = in_place.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith('; SKEWSHIFT_APPLIED profile="cli"')
    if sys.platform != "win32":
        assert stat.S_IMODE(in_place.stat().st_mode) == 0o644

    # Mid-stream error leaves no partial output file or temp artifacts.
    oob_in = tmp_path / "oob.gcode"
    oob_in.write_text("; LAYER_CHANGE\nG1 X255.9 Y255.0 Z0.2\n", encoding="utf-8")
    oob_out = tmp_path / "oob_out.gcode"
    rc_oob = main(
        [
            "--input",
            str(oob_in),
            "--output",
            str(oob_out),
            "--s-xy",
            "-0.02",
            "--policy",
            "error",
        ]
    )
    assert rc_oob == 1
    assert not oob_out.exists()
    assert list(tmp_path.glob(".*.skew.tmp")) == []


def test_cli_applied_marker_is_line_anchored_and_handles_bom(tmp_path: Path) -> None:
    # Mid-comment mention must not abort CLI.
    commented = tmp_path / "commented.gcode"
    commented.write_text(
        "; note: checks for ; SKEWSHIFT_APPLIED\n; LAYER_CHANGE\nG1 X100 Y100 Z0.2\n",
        encoding="utf-8",
    )
    out = tmp_path / "commented_out.gcode"
    assert main(["--input", str(commented), "--output", str(out), "--s-xy", "0.002"]) == 0
    assert out.read_text(encoding="utf-8").startswith("; SKEWSHIFT_APPLIED ")

    # BOM-prefixed line-1 marker must abort CLI as already applied.
    bom_applied = tmp_path / "bom_applied.gcode"
    bom_applied.write_bytes(b'\xef\xbb\xbf; SKEWSHIFT_APPLIED profile="cli"\n')
    bom_out = tmp_path / "bom_out.gcode"
    assert main(["--input", str(bom_applied), "--output", str(bom_out), "--s-xy", "0.002"]) == 1
    assert not bom_out.exists()
