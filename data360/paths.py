"""Central file locations. Override the store location with DATA360_DB."""
from __future__ import annotations

import os
from pathlib import Path

# We compute every path from this file's location, so the app works no matter which folder it is
# started from.
ROOT = Path(__file__).resolve().parents[1]
# Real public data, synthetic learners and the SQLite store each get their own folder.
DATA = ROOT / "data"
REAL = DATA / "real"
SYNTH = DATA / "synthetic"
STORE_DIR = DATA / "store"
# Lab 9 student files (handout, starter, our Lab 3 code) shown on the Lab page.
LAB9 = ROOT / "lab9"
LOGO_FILE = ROOT / "assets" / "data360_logo.png"


# A missing logo file must not break page config, so we fall back to a Streamlit icon.
def logo() -> str:
    return str(LOGO_FILE) if LOGO_FILE.exists() else ":material/school:"


# Here we decide where the memory database lives. DATA360_DB lets the tests and the lab use a throwaway
# file instead of the real store.
def db_path() -> Path:
    p = Path(os.environ.get("DATA360_DB", STORE_DIR / "memory.db"))
    # We create the folder if it is missing, because a fresh clone from GitHub has no data/store folder
    # (it is in .gitignore).
    p.parent.mkdir(parents=True, exist_ok=True)
    return p
