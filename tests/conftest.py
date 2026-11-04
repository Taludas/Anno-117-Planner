"""Keep the tests away from the user's settings and plan: AppContext loads them from the per-user folder and saves the
plan there a moment after every change."""

import os
import tempfile

_folder = tempfile.mkdtemp(prefix="anno117planner-tests-")
os.environ["APPDATA"] = _folder
os.environ["XDG_CONFIG_HOME"] = _folder
os.makedirs(os.path.join(_folder, "Anno117Planner"))
with open(os.path.join(_folder, "Anno117Planner", "settings.json"), "w", encoding="utf-8") as _settings:
    _settings.write('{"language": "english"}')  # the tests compare English names, whatever the system language is
