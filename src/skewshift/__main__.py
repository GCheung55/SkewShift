"""Module entrypoint enabling `python -m skewshift ...`."""

from __future__ import annotations

from skewshift.gcode_processor import main

if __name__ == "__main__":
    raise SystemExit(main())
