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
    assert resources.files("skewshift").joinpath("py.typed").is_file()
    assert resources.files("skewshift").joinpath("ui", "config.html").is_file()
    assert resources.files("skewshift").joinpath("ui", "page.html").is_file()


def test_pyproject_uses_dynamic_version_and_dependency_groups() -> None:
    with (REPO_ROOT / "pyproject.toml").open("rb") as f:
        data = tomllib.load(f)

    project = data["project"]
    assert "version" not in project
    assert "version" in project.get("dynamic", [])
    assert "optional-dependencies" not in project

    dep_groups = data["dependency-groups"]
    assert "dev" in dep_groups
    assert "ui" in dep_groups

    ini_opts = data["tool"]["pytest"]["ini_options"]
    assert "--strict-markers" in ini_opts["addopts"]
    assert "--strict-config" in ini_opts["addopts"]
