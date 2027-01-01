"""Entry point for the console Windows WebUI / CLI executable.

Running it without arguments behaves like ``python run.py``: start the local
web app and open the browser.  Every CLI subcommand (``plan``, ``apply``,
``undo``, ``history``, ``migrate``, ``serve``) is available as well.
"""

import sys

from javpurifier.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
