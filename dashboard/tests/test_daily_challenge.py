"""The landing's "Today's challenge" reads the same progress the tool pages write.

What must hold:
  * its streak is the tool pages' streak, on the same store and the same day
    (app/progress.ts against utils/progress.py, run side by side in Node);
  * today's plays are read; a corrupt or empty store is a newcomer;
  * the landing renders it, after the live movers.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from utils.progress import progress_js

WEB = Path(__file__).resolve().parents[1] / "unstructured-alpha-web"

STORES = [
    None,
    "{bad",
    {"d": {}, "l": {"learn": 1}},
    {"d": {"2026-11-19": {"quiz": [7, 10]}, "2026-11-18": {"guess": [3, 5]}, "2026-11-17": {"quiz": [5, 10]}}, "l": {}},
    {"d": {"2026-11-18": {"quiz": [7, 10]}, "2026-11-17": {"quiz": [7, 10]}}, "l": {"quiz": 1}},   # not yet today
    {"d": {"2026-11-19": {"quiz": [9, 10], "guess": [5, 5]}, "2026-11-16": {"quiz": [1, 10]}}, "l": {}},  # a gap
]
