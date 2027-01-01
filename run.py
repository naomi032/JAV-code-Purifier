#!/usr/bin/env python3
r"""Zero-install launcher: run the app straight from the source tree.

    python run.py                 # start the local web app
    python run.py plan D:\Media   # CLI subcommands work as well

Requires Python 3.9+ and nothing else.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from javpurifier.__main__ import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
