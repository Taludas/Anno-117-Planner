"""The two external tools the savegame import needs, found or downloaded as in the Anno 117 Layout Tool
(``tool_manager.py``):

- RdaConsole (anno-mods): extracts the files of the .a8s archive. The Layout Tool downloads it from
  lysanntranvouez/RDAExplorer, whose releases only hold the GUI; the console comes from anno-mods/RdaConsole.
- FileDBReader (anno-mods): turns the game's FileDB binaries into XML

Both are small .NET programs and need the .NET runtime (6 or newer). The paths are kept in the app's settings; the
setup only runs once a savegame is about to be imported.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from paxplanner.paths import user_dir

DOTNET_URL = "https://dotnet.microsoft.com/en-us/download/dotnet/8.0"
MIN_DOTNET = 6
USER_AGENT = "Anno117Planner"

# key -> setting with the chosen path, GitHub release, asset (None: the first .zip), program names, folder below tools
TOOLS: dict[str, dict[str, Any]] = {
    "RdaConsole": {
        "setting": "savegame_rda_console",
        "api": "https://api.github.com/repos/anno-mods/RdaConsole/releases/latest",
        "asset": "RdaConsole.zip",
        "exes": ["RdaConsole.exe", "RDAConsole.exe", "RdaConsole"],
        "subdir": "RdaConsole",
    },
    "FileDBReader": {
        "setting": "savegame_filedb_reader",
        "api": "https://api.github.com/repos/anno-mods/FileDBReader/releases/latest",
        "asset": "FileDBReader.zip" if sys.platform == "win32" else "FileDBReader-Linux.zip",
        "exes": ["FileDBReader.exe", "FileDBReader"],
        "subdir": "FileDBReader",
    },
}


def tools_dir() -> Path:
    """Where downloaded tools go."""
    return user_dir() / "tools"


def _search_dirs() -> list[Path]:
    """Our tools folder, then where the Layout Tool or a manual install keeps them."""
    appdata = Path(os.environ.get("APPDATA") or Path.home())
    layout = appdata / "Anno 117 Layout Tool" / "tools"
    # RDAExplorer: where the Layout Tool and older manual installs keep RdaConsole
    subdirs = [info["subdir"] for info in TOOLS.values()] + ["RDAExplorer"]
    # the release zips keep the programs one folder deeper: RdaConsole/build/, FileDBReader/FileDBReader/
    nested = [tools_dir() / "RdaConsole" / "build", tools_dir() / "FileDBReader" / "FileDBReader"]
    dirs = [tools_dir() / subdir for subdir in subdirs] + nested + [tools_dir()]
    dirs += [layout / subdir for subdir in subdirs] + [layout]
    dirs += [Path("C:/tools"), Path("C:/tools/RDAExplorer"), Path("C:/tools/FileDBReader")]
    program_files = os.environ.get("PROGRAMFILES")
    if program_files:
        dirs.append(Path(program_files) / "RDAExplorer")
    return dirs


def find_tool(key: str, settings: dict[str, Any]) -> Path | None:
    """The tool's path: the one set in the settings, else the first found in the known folders and on PATH."""
    info = TOOLS[key]
    chosen = settings.get(info["setting"])
    if chosen and Path(chosen).is_file():
        return Path(chosen)
    for name in info["exes"]:
        for folder in _search_dirs():
            candidate = folder / name
            if candidate.is_file():
                return candidate
        found = shutil.which(name)
        if found:
            return Path(found)
    return None


def tool_paths(settings: dict[str, Any]) -> dict[str, Path | None]:
    return {key: find_tool(key, settings) for key in TOOLS}


def dotnet_ok() -> bool:
    """Is a .NET runtime (6 or newer) installed?"""
    base = Path(os.environ.get("PROGRAMFILES") or "C:/Program Files") / "dotnet" / "shared" / "Microsoft.NETCore.App"
    if base.is_dir():
        for entry in base.iterdir():
            if entry.name.split(".")[0].isdigit() and int(entry.name.split(".")[0]) >= MIN_DOTNET:
                return True
    try:
        result = subprocess.run(
            ["dotnet", "--list-runtimes"],
            capture_output=True,
            check=False,
            timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return False
    for line in result.stdout.decode("utf-8", errors="ignore").splitlines():
        parts = line.split()
        major = parts[1].split(".")[0] if len(parts) > 1 and parts[0] == "Microsoft.NETCore.App" else ""
        if major.isdigit() and int(major) >= MIN_DOTNET:
            return True
    return False


def tool_env() -> dict[str, str]:
    """The environment to start the tools in. FileDBReader is built for .NET 6 and by default only rolls forward to a
    newer 6.x, so with only .NET 8 or 11 installed it asks for 6.0; Major lets it run on the next newer major runtime
    (6 is still preferred when installed). A roll-forward the user set is kept."""
    env = dict(os.environ)
    env.setdefault("DOTNET_ROLL_FORWARD", "Major")
    return env


def _download_url(info: dict[str, Any]) -> str | None:
    request = urllib.request.Request(info["api"], headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=15) as response:
        release = json.loads(response.read())
    assets = release.get("assets", [])
    if info["asset"]:
        named = next((a for a in assets if a.get("name") == info["asset"]), None)
        if named:
            return named["browser_download_url"]
    return next((a["browser_download_url"] for a in assets if str(a.get("name", "")).endswith(".zip")), None)


def download_tool(key: str, settings: dict[str, Any], progress: Callable[[int, int], None] | None = None) -> Path:
    """Download the tool's latest release from GitHub into the tools folder and remember its path. Raises OSError (or a
    subclass) when it fails."""
    info = TOOLS[key]
    url = _download_url(info)
    if not url:
        raise OSError(f"{key}: no download in the latest release")
    target = tools_dir() / info["subdir"]
    target.mkdir(parents=True, exist_ok=True)
    archive = target / "_download.zip"
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response, open(archive, "wb") as handle:
        total = int(response.headers.get("Content-Length", 0))
        done = 0
        while block := response.read(65536):
            handle.write(block)
            done += len(block)
            if progress:
                progress(done, total)
    with zipfile.ZipFile(archive) as zipped:
        zipped.extractall(target)
    archive.unlink(missing_ok=True)
    found = next((p for name in info["exes"] for p in target.rglob(name) if p.is_file()), None)
    if found is None:
        shutil.rmtree(target, ignore_errors=True)
        raise OSError(f"{key}: the download holds no {info['exes'][0]}")
    if sys.platform != "win32":
        found.chmod(found.stat().st_mode | 0o111)
    settings[info["setting"]] = str(found)
    return found
