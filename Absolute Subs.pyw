"""Starts Absolute Subs from its source folder (needs Python and requirements.txt)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from absolutesubs.__main__ import main  # noqa: E402

sys.exit(main())
