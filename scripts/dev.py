"""Cross-platform local development workflow for SkewShift."""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
_VERSION_RE = re.compile(r'^(__version__\s*=\s*)"([^"]+)"', re.MULTILINE)
_WHEEL_VERSION_RE = re.compile(r"^skewshift-(\d+\.\d+\.\d+)-")
_README_WHEEL_RE = re.compile(r"skewshift-\d+\.\d+\.\d+-py3-none-any\.whl")
_FENCED_CODE_RE = re.compile(r"(```.*?```|~~~.*?~~~)", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"(``.*?``|`[^`\n]*`)")
_MD_LINK_RE = re.compile(
    r"(!?)\[([^\[\]]*)\]\((<[^>]+>|(?:[^()\s]|\([^()]*\))+)(?:\s+[\"'][^\"']*[\"'])?\)"
)
_MD_REF_DEF_RE = re.compile(r"^\s*\[([^\]]+)\]:\s*(\S+)", re.MULTILINE)
_ARC_CMD_RE = re.compile(r"(?:^|\s)G0*[23](?![\d.])", re.IGNORECASE)
_HTML_SRC_RE = re.compile(
    r"""\b(src|srcset)\s*=\s*(?:"([^"]*)"|'([^']*)')""",
    re.IGNORECASE,
)
_ROOT_DOC_NAMES = (
    "README.md",
    "CONTRIBUTING.md",
    "RELEASE.md",
    "SECURITY.md",
    "CHANGELOG.md",
    "CODE_OF_CONDUCT.md",
)
_IGNORED_SCHEMES = ("http://", "https://", "mailto:", "tel:", "data:", "javascript:")
UI_CHECK_SCRIPTS: tuple[str, ...] = (
    "lint",
    "format:check",
    "typecheck",
    "test:coverage",
    "build",
)


def _venv_python(venv_dir: Path) -> Path | None:
    """Return the Python interpreter inside `venv_dir` if present."""
    for candidate in (
        venv_dir / "Scripts" / "python.exe",
        venv_dir / "bin" / "python",
    ):
        if candidate.is_file():
            return candidate
    return None


def resolve_python(repo_root: Path = REPO_ROOT) -> Path:
    """Return local or main-worktree `.venv` Python if present, else `sys.executable`."""
    local_py = _venv_python(repo_root / ".venv")
    if local_py is not None:
        return local_py

    git_bin = shutil.which("git")
    if git_bin is not None and repo_root.is_dir():
        proc = subprocess.run(
            [git_bin, "rev-parse", "--git-common-dir"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        raw_common = proc.stdout.strip()
        if proc.returncode == 0 and raw_common:
            common_dir = Path(raw_common)
            if not common_dir.is_absolute():
                common_dir = (repo_root / common_dir).resolve()
            else:
                common_dir = common_dir.resolve()
            if common_dir.name == ".git":
                main_py = _venv_python(common_dir.parent / ".venv")
                if main_py is not None:
                    return main_py

    return Path(sys.executable)


def resolve_npm() -> str:
    """Return the path to the `npm` executable on `PATH`."""
    candidates = ("npm.cmd", "npm") if sys.platform == "win32" else ("npm",)
    for name in candidates:
        found = shutil.which(name)
        if found is not None:
            return found
    raise FileNotFoundError(
        "npm executable not found on PATH; install Node.js 22+ to run UI commands."
    )


def ui_install(*, repo_root: Path = REPO_ROOT) -> None:
    """Install locked UI dependencies with `npm --prefix ui ci`."""
    subprocess.run([resolve_npm(), "--prefix", "ui", "ci"], cwd=repo_root, check=True)


def ui_build(*, repo_root: Path = REPO_ROOT) -> None:
    """Build the UI bundle with `npm --prefix ui run build`."""
    subprocess.run([resolve_npm(), "--prefix", "ui", "run", "build"], cwd=repo_root, check=True)


def ui_test(*, repo_root: Path = REPO_ROOT) -> None:
    """Run UI unit tests with `npm --prefix ui run test`."""
    subprocess.run([resolve_npm(), "--prefix", "ui", "run", "test"], cwd=repo_root, check=True)


def _ensure_compiled_ui(repo_root: Path) -> None:
    """Compile UI bundles when missing and `ui/node_modules` is available."""
    required = (
        repo_root / "src" / "skewshift" / "ui" / "page.html",
        repo_root / "src" / "skewshift" / "ui" / "config.html",
    )
    if all(p.is_file() for p in required):
        return
    if (repo_root / "ui" / "node_modules").is_dir():
        ui_build(repo_root=repo_root)


def ui_check(*, repo_root: Path = REPO_ROOT) -> None:
    """Run all UI quality gates sequentially, stopping on the first failure."""
    npm = resolve_npm()
    for script in UI_CHECK_SCRIPTS:
        subprocess.run([npm, "--prefix", "ui", "run", script], cwd=repo_root, check=True)


def _src_pythonpath_env(repo_root: Path) -> dict[str, str]:
    """Return environment copy with `<repo_root>/src` prepended to `PYTHONPATH`."""
    env = os.environ.copy()
    src_str = str(repo_root / "src")
    existing_pp = env.get("PYTHONPATH")
    env["PYTHONPATH"] = f"{src_str}{os.pathsep}{existing_pp}" if existing_pp else src_str
    return env


def read_current_version(repo_root: Path = REPO_ROOT) -> str:
    """Read `__version__` from `src/skewshift/_version.py`."""
    version_path = repo_root / "src" / "skewshift" / "_version.py"
    text = version_path.read_text(encoding="utf-8")
    match = _VERSION_RE.search(text)
    if match is None:
        raise ValueError(f"Missing __version__ assignment in {version_path}")
    return match.group(2)


def _bump_version_with_files(
    new_version: str, *, repo_root: Path = REPO_ROOT
) -> tuple[str, str, list[Path]]:
    """Bump semver across `_version.py` and versioned doc references."""
    if not _SEMVER_RE.fullmatch(new_version):
        raise ValueError(f"Version must follow MAJOR.MINOR.PATCH (e.g. 0.0.2), got {new_version!r}")

    version_path = repo_root / "src" / "skewshift" / "_version.py"
    old_version = read_current_version(repo_root)
    version_text = version_path.read_text(encoding="utf-8")

    updated_text, count = _VERSION_RE.subn(rf'\1"{new_version}"', version_text, count=1)
    if count != 1:
        raise ValueError(f"Could not locate __version__ field in {version_path}")

    version_path.write_text(updated_text, encoding="utf-8")
    updated_files: list[Path] = [version_path]

    readme_path = repo_root / "README.md"
    if readme_path.is_file():
        readme_text = readme_path.read_text(encoding="utf-8")
        new_readme = _README_WHEEL_RE.sub(f"skewshift-{new_version}-py3-none-any.whl", readme_text)
        if new_readme != readme_text:
            readme_path.write_text(new_readme, encoding="utf-8")
            updated_files.append(readme_path)

    security_path = repo_root / "SECURITY.md"
    if security_path.is_file():
        sec_text = security_path.read_text(encoding="utf-8")
        supported_re = re.compile(
            rf"^(\|\s*`){re.escape(old_version)}(`(?:\s*/\s*`main`)?\s*\|)",
            re.MULTILINE,
        )
        if old_version != new_version:
            new_sec = supported_re.sub(rf"\g<1>{new_version}\g<2>", sec_text)
            if new_sec != sec_text:
                security_path.write_text(new_sec, encoding="utf-8")
                updated_files.append(security_path)

    return (old_version, new_version, updated_files)


def bump_version(new_version: str, *, repo_root: Path = REPO_ROOT) -> tuple[str, str]:
    """Validate semver `X.Y.Z` and update `_version.py` and versioned docs."""
    old_version, updated_version, _ = _bump_version_with_files(new_version, repo_root=repo_root)
    return (old_version, updated_version)


def build_wheel(*, repo_root: Path = REPO_ROOT, no_isolation: bool = False) -> Path:
    """Build the pure-Python wheel into `dist/` and return its path."""
    py = resolve_python(repo_root)
    cmd = [str(py), "-m", "build", "--wheel"]
    if no_isolation:
        cmd.append("--no-isolation")

    subprocess.run(cmd, cwd=repo_root, check=True)

    version = read_current_version(repo_root)
    wheel_path = repo_root / "dist" / f"skewshift-{version}-py3-none-any.whl"
    if not wheel_path.is_file():
        raise FileNotFoundError(f"Expected built wheel not found: {wheel_path}")
    return wheel_path


def verify_wheel(
    *,
    repo_root: Path = REPO_ROOT,
    wheel_path: Path | None = None,
    write_sha256: bool = False,
) -> Path:
    """Validate wheel contents/METADATA and install cleanly into an offline temp venv."""
    import zipfile

    if wheel_path is None:
        version = read_current_version(repo_root)
        wheel = repo_root / "dist" / f"skewshift-{version}-py3-none-any.whl"
    elif wheel_path.is_absolute():
        wheel = wheel_path
    elif wheel_path.exists():
        wheel = wheel_path.resolve()
    else:
        wheel = (repo_root / wheel_path).resolve()

    if not wheel.is_file():
        raise FileNotFoundError(f"Expected built wheel not found: {wheel}")

    wheel_match = _WHEEL_VERSION_RE.match(wheel.name)
    expected_version = wheel_match.group(1) if wheel_match else read_current_version(repo_root)

    with zipfile.ZipFile(wheel) as zf:
        names = zf.namelist()
        dist_infos = {n.split("/")[0] for n in names if ".dist-info/" in n}
        if len(dist_infos) != 1:
            raise ValueError(f"Expected 1 .dist-info dir in {wheel.name}, got {dist_infos}")
        di = next(iter(dist_infos))
        for required in ("METADATA", "WHEEL", "RECORD"):
            if f"{di}/{required}" not in names:
                raise ValueError(f"Missing {di}/{required} in {wheel.name}")
        for pkg_file in (
            "skewshift/py.typed",
            "skewshift/_version.py",
            "skewshift/ui/config.html",
            "skewshift/ui/page.html",
            "skewshift/assets/calibration_xy_100mm.stl",
            "skewshift/assets/calibration_xz_100mm.stl",
            "skewshift/assets/calibration_yz_100mm.stl",
        ):
            if pkg_file not in names:
                raise ValueError(f"Missing {pkg_file} in {wheel.name}")

        wheel_txt = zf.read(f"{di}/WHEEL").decode("utf-8")
        if "Tag: py3-none-any" not in wheel_txt:
            raise ValueError(f"Unexpected WHEEL tags in {wheel.name}:\n{wheel_txt}")

        meta_txt = zf.read(f"{di}/METADATA").decode("utf-8")
        if "Name: SkewShift" not in meta_txt:
            raise ValueError(f"Missing Name: SkewShift in METADATA for {wheel.name}")
        if f"Version: {expected_version}" not in meta_txt:
            raise ValueError(f"Missing Version: {expected_version} in METADATA for {wheel.name}")
        for line in meta_txt.splitlines():
            if line.startswith(("Requires-Dist:", "Provides-Extra:")):
                raise ValueError(f"Unexpected dependency/extra metadata in wheel: {line}")

    base_python = resolve_python(repo_root)
    clean_env = os.environ.copy()
    clean_env.pop("PYTHONPATH", None)

    with tempfile.TemporaryDirectory(prefix="skewshift_wheel_verify_") as tmp_dir:
        venv_dir = Path(tmp_dir) / "venv"
        subprocess.run([str(base_python), "-m", "venv", str(venv_dir)], cwd=repo_root, check=True)
        vpy = _venv_python(venv_dir)
        if vpy is None:
            raise FileNotFoundError(f"Virtualenv Python interpreter not found in {venv_dir}")

        subprocess.run(
            [str(vpy), "-m", "pip", "install", "--no-deps", "--no-index", str(wheel)],
            cwd=tmp_dir,
            env=clean_env,
            check=True,
        )

        verify_expr = (
            "from importlib import resources; "
            "import skewshift; "
            "from skewshift.skew_pipeline import render_config_ui_html; "
            f"assert skewshift.__version__ == {expected_version!r}; "
            "rendered = render_config_ui_html(['Demo']); "
            "assert 'skewshift-initial-config' in rendered and 'Demo' in rendered; "
            "assert resources.files('skewshift').joinpath('ui', 'config.html').is_file(); "
            "assert resources.files('skewshift').joinpath('ui', 'page.html').is_file(); "
            "print(skewshift.__version__)"
        )
        subprocess.run(
            [str(vpy), "-c", verify_expr],
            cwd=tmp_dir,
            env=clean_env,
            check=True,
        )
        subprocess.run(
            [str(vpy), "-m", "skewshift", "--version"],
            cwd=tmp_dir,
            env=clean_env,
            check=True,
        )

    if write_sha256:
        digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
        dist_dir = repo_root / "dist"
        dist_dir.mkdir(parents=True, exist_ok=True)
        (dist_dir / "SHA256SUMS.txt").write_text(
            f"{digest}  {wheel.name}\n",
            encoding="utf-8",
        )

    return wheel


def _strip_code_spans(text: str) -> str:
    """Remove fenced code blocks and inline code spans before scanning links."""
    stripped = _FENCED_CODE_RE.sub("", text)
    return _INLINE_CODE_RE.sub("", stripped)


def _clean_md_target(raw_target: str) -> str:
    """Normalize a Markdown link target by stripping `<...>` and optional title."""
    target = raw_target.strip()
    if target.startswith("<") and ">" in target:
        return target[1 : target.index(">")].strip()
    return re.split(r'\s+(?=["\'])', target, maxsplit=1)[0].strip()


def check_docs(*, repo_root: Path = REPO_ROOT) -> int:
    """Validate relative links/assets across docs and `docs/orca-cloud.md` constraints."""
    root_resolved = repo_root.resolve()
    doc_files: list[Path] = []
    for name in _ROOT_DOC_NAMES:
        candidate = repo_root / name
        if candidate.is_file():
            doc_files.append(candidate)

    docs_dir = repo_root / "docs"
    if docs_dir.is_dir():
        doc_files.extend(sorted(docs_dir.rglob("*.md")))

    errors: list[str] = []

    def _check_relative_target(source_file: Path, raw_target: str, label: str) -> None:
        target = raw_target.strip()
        if (
            not target
            or target.startswith("#")
            or target.startswith("//")
            or target.lower().startswith(_IGNORED_SCHEMES)
        ):
            return

        rel_source = source_file.relative_to(repo_root).as_posix()
        rel_part = target.split("#", 1)[0].split("?", 1)[0]
        if not rel_part:
            return
        if rel_part.startswith("/"):
            errors.append(f"{rel_source}: non-relative {label} path: {raw_target}")
            return

        resolved = (source_file.parent / rel_part).resolve()
        if not resolved.is_relative_to(root_resolved):
            errors.append(f"{rel_source}: {label} escapes repository root: {raw_target}")
            return
        if not resolved.exists():
            errors.append(f"{rel_source}: broken {label}: {raw_target}")

    for doc_file in doc_files:
        scan_text = _strip_code_spans(doc_file.read_text(encoding="utf-8"))
        for match in _MD_LINK_RE.finditer(scan_text):
            is_img, _, raw_target = match.groups()
            target = _clean_md_target(raw_target)
            _check_relative_target(doc_file, target, "image" if is_img else "link")

        for match in _MD_REF_DEF_RE.finditer(scan_text):
            target = _clean_md_target(match.group(2))
            _check_relative_target(doc_file, target, "reference link")

        for match in _HTML_SRC_RE.finditer(scan_text):
            attr_name = match.group(1).lower()
            attr_val = match.group(2) if match.group(2) is not None else match.group(3)
            if attr_name == "src":
                _check_relative_target(doc_file, attr_val, "src")
            else:
                for entry in attr_val.split(","):
                    parts = entry.strip().split()
                    if parts:
                        _check_relative_target(doc_file, parts[0], "srcset")

    orca_cloud = docs_dir / "orca-cloud.md"
    if orca_cloud.is_file():
        oc_text = orca_cloud.read_text(encoding="utf-8")
        if not (100 <= len(oc_text) <= 10000):
            errors.append(
                f"docs/orca-cloud.md: length {len(oc_text)} must be between 100 and 10000"
            )
        oc_scan = _strip_code_spans(oc_text)
        for match in _MD_LINK_RE.finditer(oc_scan):
            is_img, _, raw_target = match.groups()
            target = _clean_md_target(raw_target)
            if is_img:
                if target.startswith(("//", "/")) or target.lower().startswith(_IGNORED_SCHEMES):
                    errors.append(
                        f"docs/orca-cloud.md: image must use a repo-relative path, got {target!r}"
                    )
            elif not target.startswith(("https://", "#")):
                errors.append(
                    "docs/orca-cloud.md: non-image link must use a full https:// URL, "
                    f"got {target!r}"
                )
        for match in _MD_REF_DEF_RE.finditer(oc_scan):
            target = _clean_md_target(match.group(2))
            if not target.startswith(("https://", "#")):
                errors.append(
                    "docs/orca-cloud.md: non-image link must use a full https:// URL, "
                    f"got {target!r}"
                )
        for match in _HTML_SRC_RE.finditer(oc_scan):
            attr_name = match.group(1).lower()
            attr_val = match.group(2) if match.group(2) is not None else match.group(3)
            candidates = (
                [attr_val.strip()]
                if attr_name == "src"
                else [e.strip().split()[0] for e in attr_val.split(",") if e.strip()]
            )
            for src_candidate in candidates:
                if src_candidate.startswith(("//", "/")) or src_candidate.lower().startswith(
                    _IGNORED_SCHEMES
                ):
                    errors.append(
                        f"docs/orca-cloud.md: HTML {attr_name} must use a repo-relative path, "
                        f"got {src_candidate!r}"
                    )

    if errors:
        formatted = "\n".join(f"  - {err}" for err in errors)
        raise ValueError(f"Documentation validation failed:\n{formatted}")

    return len(doc_files)


def _line_has_arc_command(line: str) -> bool:
    """Return True when the non-comment portion of a G-code line contains G2/G3/G02/G03."""
    code = line.split(";", 1)[0].strip()
    return _ARC_CMD_RE.search(code) is not None


def run_tests(*, repo_root: Path = REPO_ROOT) -> None:
    """Run unit tests and a standalone G-code processor smoke check."""
    _ensure_compiled_ui(repo_root)
    py = resolve_python(repo_root)
    env = _src_pythonpath_env(repo_root)
    subprocess.run(
        [str(py), "-m", "pytest", "-m", "not ui", "-q", "tests/"],
        cwd=repo_root,
        env=env,
        check=True,
    )

    fixture = repo_root / "tests" / "fixtures" / "marlin.gcode"
    if not fixture.is_file():
        raise FileNotFoundError(f"Expected test fixture not found: {fixture}")

    with tempfile.TemporaryDirectory(prefix="skewshift_smoke_") as tmp_dir:
        out_gcode = Path(tmp_dir) / "marlin_skewed.gcode"
        subprocess.run(
            [
                str(py),
                "-m",
                "skewshift.cli",
                "--input",
                str(fixture),
                "--output",
                str(out_gcode),
                "--s-xy",
                "0.002",
            ],
            cwd=repo_root,
            env=env,
            check=True,
        )
        out_lines = out_gcode.read_text(encoding="utf-8").splitlines()
        if not out_lines or not out_lines[0].startswith("; SKEWSHIFT_APPLIED"):
            raise ValueError("CLI smoke test output missing line-1 ; SKEWSHIFT_APPLIED marker")
        for line in out_lines:
            if _line_has_arc_command(line):
                raise ValueError(f"CLI smoke test output still contains arc move: {line}")


def build_parser() -> argparse.ArgumentParser:
    """Build argument parser for `scripts/dev.py`."""
    parser = argparse.ArgumentParser(
        prog="scripts/dev.py",
        description=(
            "Local development helper for testing, building, verifying, and bumping SkewShift."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("test", help="Run pytest (non-UI) and CLI G-code smoke test.")

    build_p = sub.add_parser("build", help="Build pure-Python wheel into dist/.")
    build_p.add_argument(
        "--no-isolation",
        action="store_true",
        help="Pass --no-isolation to `python -m build --wheel`.",
    )
    build_p.add_argument(
        "--verify",
        action="store_true",
        help="Verify the built wheel in an isolated offline venv immediately after building.",
    )

    bump_p = sub.add_parser("bump", help="Bump semver in _version.py and versioned docs.")
    bump_p.add_argument("version", help="New MAJOR.MINOR.PATCH version string.")

    verify_p = sub.add_parser(
        "verify-wheel",
        help="Verify built wheel metadata and offline install without orca.",
    )
    verify_p.add_argument(
        "--wheel",
        type=Path,
        default=None,
        help=(
            "Explicit path to a built .whl file "
            "(defaults to dist/skewshift-<version>-py3-none-any.whl)."
        ),
    )
    verify_p.add_argument(
        "--write-sha256",
        action="store_true",
        help="Write dist/SHA256SUMS.txt for the verified wheel.",
    )

    sub.add_parser(
        "check-docs",
        help="Validate relative documentation links/images and OrcaCloud description rules.",
    )
    sub.add_parser("ui-install", help="Install UI dependencies with `npm --prefix ui ci`.")
    sub.add_parser("ui-build", help="Build the UI bundle with `npm --prefix ui run build`.")
    sub.add_parser("ui-test", help="Run UI tests with `npm --prefix ui run test`.")
    sub.add_parser(
        "ui-check",
        help="Run UI lint, format check, typecheck, coverage tests, and build.",
    )

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for `scripts/dev.py`."""
    parser = build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else (0 if code is None else 2)

    try:
        if args.command == "test":
            run_tests(repo_root=REPO_ROOT)
            return 0
        if args.command == "build":
            wheel = build_wheel(repo_root=REPO_ROOT, no_isolation=args.no_isolation)
            print(f"Built wheel: {wheel}")
            if args.verify:
                verify_wheel(repo_root=REPO_ROOT, wheel_path=wheel)
                print(f"Verified wheel: {wheel}")
            return 0
        if args.command == "bump":
            old_ver, new_ver, updated = _bump_version_with_files(args.version, repo_root=REPO_ROOT)
            print(f"Bumped version: {old_ver} -> {new_ver}")
            for path in updated:
                try:
                    rel = path.relative_to(REPO_ROOT).as_posix()
                except ValueError:
                    rel = str(path)
                print(f"Updated: {rel}")
            return 0
        if args.command == "verify-wheel":
            wheel = verify_wheel(
                repo_root=REPO_ROOT,
                wheel_path=args.wheel,
                write_sha256=args.write_sha256,
            )
            print(f"Verified wheel: {wheel}")
            if args.write_sha256:
                print(f"Wrote checksum: {REPO_ROOT / 'dist' / 'SHA256SUMS.txt'}")
            return 0
        if args.command == "check-docs":
            checked = check_docs(repo_root=REPO_ROOT)
            print(f"Checked {checked} documentation files: all links valid.")
            return 0
        if args.command == "ui-install":
            ui_install(repo_root=REPO_ROOT)
            return 0
        if args.command == "ui-build":
            ui_build(repo_root=REPO_ROOT)
            return 0
        if args.command == "ui-test":
            ui_test(repo_root=REPO_ROOT)
            return 0
        if args.command == "ui-check":
            ui_check(repo_root=REPO_ROOT)
            return 0
    except (ValueError, FileNotFoundError, OSError, subprocess.CalledProcessError) as exc:
        print(f"dev.py error: {exc}", file=sys.stderr)
        return 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
