#!/usr/bin/env python3
"""Launcher used by PyInstaller and for plain `python run.py`."""

import sys

from mocktest_tracker.main import main

if __name__ == "__main__":
    sys.exit(main())
