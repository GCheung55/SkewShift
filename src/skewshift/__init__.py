"""SkewShift OrcaSlicer skew calibration and G-code compensation package."""

from __future__ import annotations

from skewshift._version import __version__

try:
    import orca
except ModuleNotFoundError:  # pragma: no cover - standalone CLI/library use
    orca = None  # type: ignore[assignment]

if orca is not None:
    from skewshift.calibration_page import SkewShiftPage
    from skewshift.skew_pipeline import SkewShiftPipeline

    @orca.plugin
    class SkewShiftPlugin(orca.base):
        """Main OrcaSlicer plugin entrypoint registering SkewShift capabilities."""

        def register_capabilities(self) -> None:
            orca.register_capability(SkewShiftPage)
            orca.register_capability(SkewShiftPipeline)

    __all__ = ["__version__", "SkewShiftPlugin", "SkewShiftPage", "SkewShiftPipeline"]
else:
    __all__ = ["__version__"]
