"""New releases of the planner on GitHub: the latest release, whether it is newer than this one, and its download.

The check asks GitHub's API for the latest release (no account, no data of the user is sent besides the planner's
name as User-Agent). Pre-releases and drafts are not returned by ``releases/latest``. The release archive is saved
into the user's Downloads folder; unpacking it replaces nothing of the running planner."""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from paxplanner import __version__
from paxplanner.paths import user_dir

REPOSITORY = "Taludas/Anno-117-Planner"
RELEASES_API = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPOSITORY}/releases/latest"
USER_AGENT = "Anno117Planner"


def version_tuple(text: str | None) -> tuple[int, ...] | None:
    """``v1.6.0``, ``1.6`` or ``Anno117Planner 1.6.0-beta`` -> (1, 6, 0); None without a version number."""
    match = re.search(r"(\d+(?:\.\d+)*)", text or "")
    if not match:
        return None
    parts = [int(part) for part in match.group(1).split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()  # 1.6 == 1.6.0
    return tuple(parts)


def is_newer(candidate: str | None, current: str = __version__) -> bool:
    new, old = version_tuple(candidate), version_tuple(current)
    return new is not None and old is not None and new > old


@dataclass
class Release:
    version: str
    page: str
    notes: str = ""
    download: str | None = None  # the archive for this system
    file_name: str | None = None
    size: int = 0


def pick_asset(assets: list[dict[str, Any]], platform: str = sys.platform) -> dict[str, Any] | None:
    """The release archive for the system: a name with "linux" on Linux, else the archive without it."""
    archives = [a for a in assets if str(a.get("name", "")).lower().endswith((".zip", ".7z", ".tar.gz", ".tar.xz"))]
    linux = [a for a in archives if "linux" in str(a.get("name", "")).lower()]
    if platform.startswith("linux"):
        return linux[0] if linux else None
    others = [a for a in archives if a not in linux]
    return next((a for a in others if str(a.get("name", "")).lower().endswith(".zip")), others[0] if others else None)


def parse_release(data: dict[str, Any], platform: str = sys.platform) -> Release | None:
    """The release of GitHub's answer; None for drafts, pre-releases and tags without a version number."""
    if data.get("draft") or data.get("prerelease"):
        return None
    version = data.get("tag_name") or data.get("name")
    if version_tuple(version) is None:
        return None
    asset = pick_asset(data.get("assets") or [], platform)
    return Release(
        version=str(version).lstrip("vV"),
        page=str(data.get("html_url") or RELEASES_PAGE),
        notes=str(data.get("body") or ""),
        download=asset.get("browser_download_url") if asset else None,
        file_name=asset.get("name") if asset else None,
        size=int(asset.get("size") or 0) if asset else 0,
    )


def latest_release(timeout: float = 10) -> Release | None:
    """The latest release on GitHub. Raises OSError (or a subclass) when GitHub can't be reached."""
    request = urllib.request.Request(RELEASES_API, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        try:
            data = json.loads(response.read())
        except ValueError as e:
            raise OSError(f"unreadable answer of GitHub: {e}") from e
    return parse_release(data) if isinstance(data, dict) else None


def downloads_dir() -> Path:
    """The user's Downloads folder, else the planner's own folder."""
    folder = Path.home() / "Downloads"
    return folder if folder.is_dir() else user_dir()


def download_release(release: Release, folder: Path | None = None, progress: Callable[[int, int], None] | None = None) -> Path:
    """Save the release archive, named with its version (the releases' ``Anno117Planner.zip`` has none); a file of
    that name is not overwritten (a number is added). Raises OSError."""
    if not release.download or not release.file_name:
        raise OSError("the release has no archive for this system")
    folder = folder or downloads_dir()
    folder.mkdir(parents=True, exist_ok=True)
    name = Path(release.file_name).name
    suffix = next((s for s in (".tar.gz", ".tar.xz") if name.lower().endswith(s)), Path(name).suffix)
    stem = name[: len(name) - len(suffix)]
    if release.version not in stem:
        stem = f"{stem}_v{release.version}"
    target = folder / f"{stem}{suffix}"
    number = 1
    while target.exists():
        target = folder / f"{stem} ({number}){suffix}"
        number += 1
    partial = target.with_name(target.name + ".part")
    request = urllib.request.Request(release.download, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=60) as response, open(partial, "wb") as handle:
            total = int(response.headers.get("Content-Length") or release.size or 0)
            done = 0
            while block := response.read(65536):
                handle.write(block)
                done += len(block)
                if progress:
                    progress(done, total)
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    return target
