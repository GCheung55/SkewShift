"""SkewShift OrcaSlicer skew calibration and G-code compensation package."""

from __future__ import annotations

from typing import Any

from skewshift._version import __version__

orca: Any = None
try:
    import orca as _orca

    orca = _orca
except ModuleNotFoundError:  # pragma: no cover - standalone CLI/library use
    orca = None

if orca is not None:
    from skewshift.calibration_page import SkewShiftPage
    from skewshift.skew_pipeline import SkewShiftPipeline

    @orca.plugin
    class SkewShiftPlugin(orca.base):
        """Main OrcaSlicer plugin entrypoint registering SkewShift capabilities."""

        def register_capabilities(self) -> None:
            orca.register_capability(SkewShiftPage)
            orca.register_capability(SkewShiftPipeline)

    __all__ = ["SkewShiftPage", "SkewShiftPipeline", "SkewShiftPlugin", "__version__"]
else:
    __all__ = ["__version__"]
