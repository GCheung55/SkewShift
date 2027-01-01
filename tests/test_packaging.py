"""Packaging, version single-source, and PEP 561 metadata tests."""

from __future__ import annotations

import re
import tomllib
from importlib import resources
from pathlib import Path

import skewshift
from skewshift._version import __version__ as version_attr

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_version_single_source_of_truth() -> None:
    assert skewshift.__version__ == version_attr
    assert re.fullmatch(r"\d+\.\d+\.\d+", version_attr)


def test_pep561_py_typed_marker_present() -> None:
    # Requires compiled UI bundles (`python scripts/dev.py ui-build`).
    assert resources.files("skewshift").joinpath("py.typed").is_file()
    assert resources.files("skewshift").joinpath("ui", "config.html").is_file()
    assert resources.files("skewshift").joinpath("ui", "page.html").is_file()


def test_pyproject_uses_hatchling_dynamic_version_and_dependency_groups() -> None:
    with (REPO_ROOT / "pyproject.toml").open("rb") as f:
        data = tomllib.load(f)

    build_system = data["build-system"]
    assert build_system["requires"] == ["hatchling>=1.27"]
    assert build_system["build-backend"] == "hatchling.build"

    assert "setuptools" not in data["tool"]
    assert data["tool"]["hatch"]["version"] == {"path": "src/skewshift/_version.py"}
    assert "custom" in data["tool"]["hatch"]["build"]["hooks"]

    wheel_cfg = data["tool"]["hatch"]["build"]["targets"]["wheel"]
    assert wheel_cfg["packages"] == ["src/skewshift"]
    assert wheel_cfg["artifacts"] == [
        "src/skewshift/ui/page.html",
        "src/skewshift/ui/config.html",
    ]

    project = data["project"]
    assert "version" not in project
    assert "version" in project.get("dynamic", [])
    assert "optional-dependencies" not in project

    dep_groups = data["dependency-groups"]
    assert "hatchling>=1.27" in dep_groups["dev"]
    assert "build>=1.2" in dep_groups["dev"]
    assert "ui" in dep_groups

    ini_opts = data["tool"]["pytest"]["ini_options"]
    assert "--strict-markers" in ini_opts["addopts"]
    assert "--strict-config" in ini_opts["addopts"]
