"""Custom Hatchling build hook that compiles offline UI HTML bundles for wheels."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from hatchling.builders.hooks.plugin.interface import BuildHookInterface

PLUGIN_NAME = "custom"


def _resolve_npm() -> str:
    """Return the path to the `npm` executable on `PATH`."""
    candidates = ("npm.cmd", "npm") if sys.platform == "win32" else ("npm",)
    for name in candidates:
        found = shutil.which(name)
        if found is not None:
            return found
    raise RuntimeError(
        "npm executable not found on PATH; install Node.js 22+ to build SkewShift UI bundles."
    )


class CustomBuildHook(BuildHookInterface):
    """Compile Vite UI bundles into `src/skewshift/ui/*.html` during wheel builds."""

    def initialize(self, version: str, build_data: dict[str, Any]) -> None:
        if version == "editable" or self.target_name != "wheel":
            return

        root = Path(self.root)
        required_html = (
            root / "src" / "skewshift" / "ui" / "page.html",
            root / "src" / "skewshift" / "ui" / "config.html",
        )

        if os.environ.get("SKEWSHIFT_SKIP_UI_BUILD") == "1":
            missing = [p.relative_to(root).as_posix() for p in required_html if not p.is_file()]
            if not missing:
                return
            missing_list = ", ".join(missing)
            raise RuntimeError(
                f"SKEWSHIFT_SKIP_UI_BUILD=1 is set, but required UI artifact(s) are missing: "
                f"{missing_list}. Run `python scripts/dev.py ui-build` or unset "
                f"SKEWSHIFT_SKIP_UI_BUILD."
            )

        if not (root / "ui" / "node_modules").is_dir():
            raise RuntimeError(
                "UI dependencies are missing (ui/node_modules not found). "
                "Run `python scripts/dev.py ui-install` (or `npm --prefix ui ci`) first."
            )

        npm = _resolve_npm()
        subprocess.run([npm, "--prefix", "ui", "run", "build"], cwd=root, check=True)

        missing_after = [p.relative_to(root).as_posix() for p in required_html if not p.is_file()]
        if missing_after:
            missing_list = ", ".join(missing_after)
            raise RuntimeError(
                f"UI build completed, but expected artifact(s) are still missing: {missing_list}."
            )
