"""File system locations (works from source and from a PyInstaller bundle)."""

import os
import shutil
import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    PACKAGE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "paxplanner"
else:
    PACKAGE_DIR = Path(__file__).resolve().parent

DATA_DIR = PACKAGE_DIR / "data"
GAME_DATA_DIR = DATA_DIR / "game"
I18N_DIR = DATA_DIR / "i18n"
FONT_DIR = DATA_DIR / "fonts"
REPLAY_DIR = DATA_DIR / "replay"


def user_dir() -> Path:
    """Per-user folder for settings and saved plans."""
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    path = base / "Anno117Planner"
    old = base / "PaxPlanner"  # the app's former name: take over its settings and plans once
    if not path.exists() and old.is_dir():
        shutil.copytree(old, path)
    path.mkdir(parents=True, exist_ok=True)
    return path
