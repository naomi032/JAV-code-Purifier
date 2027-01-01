"""Entry point for the windowed Windows desktop executable.

PyInstaller builds this file with the ``src`` directory on its import path and
the bundled ``javpurifier.web.static`` resources.  The runtime then starts the
same PyQt5 application as ``python run.py gui``.
"""

import sys

from javpurifier.gui.app import main

if __name__ == "__main__":
    sys.exit(main())
