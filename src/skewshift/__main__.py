"""Module entrypoint enabling `python -m skewshift ...`."""

from __future__ import annotations

from skewshift.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
