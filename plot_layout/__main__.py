"""Launch the GUI: ``python -m plot_layout [layout.json]``."""

import sys

from .gui.app import main

if __name__ == '__main__':
    sys.exit(main())
