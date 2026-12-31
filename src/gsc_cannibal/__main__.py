"""Allow `python -m gsc_cannibal`."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
