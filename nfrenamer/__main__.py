"""Launch the desktop interface."""

from __future__ import annotations

import sys

try:
    from nfrenamer.ui.app import main
except ModuleNotFoundError as exc:
    if exc.name and exc.name.startswith("PySide6"):
        print("Instale a interface com: python -m pip install -e '.[ui]'", file=sys.stderr)
        raise SystemExit(1) from exc
    raise

raise SystemExit(main())
