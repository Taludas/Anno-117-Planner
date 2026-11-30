"""The update notice: version comparison, the release archive per system, the download (served locally) and the top
bar button with "skip this version"; nothing here asks GitHub."""

import io
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from paxplanner import __version__, update
from paxplanner.context import AppContext
from paxplanner.update import Release, download_release, is_newer, parse_release, pick_asset, version_tuple

ASSETS = [
    {"name": "Anno117Planner_v9.0.0.zip", "browser_download_url": "https://x/win.zip", "size": 10},
    {"name": "Anno117Planner_v9.0.0_linux.tar.gz", "browser_download_url": "https://x/linux.tar.gz", "size": 20},
    {"name": "checksums.txt", "browser_download_url": "https://x/sums"},
]


def test_versions() -> None:
    assert version_tuple("v1.6.0") == (1, 6) == version_tuple("1.6") and version_tuple("latest") is None
    assert is_newer("v1.10.0", "1.9.3") and is_newer("1.6.1", "1.6.0") and not is_newer("1.6", "1.6.0")
    assert not is_newer("v1.5.9", "1.6.0") and not is_newer(None) and not is_newer(__version__)


def test_release_and_archive_per_system() -> None:
    windows, linux = pick_asset(ASSETS, "win32"), pick_asset(ASSETS, "linux")
    assert windows is not None and windows["name"].endswith(".zip")
    assert linux is not None and linux["name"].endswith("_linux.tar.gz")
    assert pick_asset(ASSETS[:1], "linux") is None
    release = parse_release({"tag_name": "v9.0.0", "html_url": "https://x/r", "body": "## New", "assets": ASSETS}, "win32")
    assert release == Release("9.0.0", "https://x/r", "## New", "https://x/win.zip", "Anno117Planner_v9.0.0.zip", 10)
    assert parse_release({"tag_name": "v9.0.0", "prerelease": True}) is None
    assert parse_release({"tag_name": "nightly"}) is None


def test_download_keeps_existing_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class Answer:
        def __init__(self, body: bytes):
            self.body = io.BytesIO(body)
            self.headers = {"Content-Length": str(len(body))}

        def read(self, size: int = -1) -> bytes:
            return self.body.read(size)

        def __enter__(self):
            return self

        def __exit__(self, *_) -> None:
            return None

    monkeypatch.setattr(update.urllib.request, "urlopen", lambda *_a, **_k: Answer(b"abcdef"))
    release = Release("9.0.0", "p", download="https://x/win.zip", file_name="Planner_v9.0.0.zip")
    (tmp_path / "Planner_v9.0.0.zip").write_bytes(b"old")
    seen: list[tuple[int, int]] = []
    saved = download_release(release, tmp_path, lambda done, total: seen.append((done, total)))
    assert saved.name == "Planner_v9.0.0 (1).zip"
    assert saved.read_bytes() == b"abcdef" and (tmp_path / "Planner_v9.0.0.zip").read_bytes() == b"old"
    assert seen[-1] == (6, 6) and not list(tmp_path.glob("*.part"))
    plain = Release("9.0.0", "p", download="https://x/win.zip", file_name="Anno117Planner.zip")  # the releases' name
    assert download_release(plain, tmp_path).name == "Anno117Planner_v9.0.0.zip"
    with pytest.raises(OSError):
        download_release(Release("9.0.0", "p"), tmp_path)


def test_button_and_skipped_version(monkeypatch: pytest.MonkeyPatch) -> None:
    from paxplanner.ui import update_check
    from paxplanner.ui.update_check import SKIPPED_SETTING, UpdateChecker

    _app = QApplication.instance() or QApplication([])
    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    window, button = QWidget(), QPushButton()
    checker = UpdateChecker(ctx, window, button)
    newer = Release("99.0.0", "https://x/r", "notes", "https://x/win.zip", "a.zip")
    checker.found(Release(__version__, "p"), manual=False)
    assert button.isHidden() and checker.release is None
    checker.found(newer, manual=False)
    assert not button.isHidden() and "99.0.0" in button.text()
    # the dialog: skip this version hides the button and keeps it hidden at the next start
    monkeypatch.setattr(update_check.UpdateDialog, "exec", lambda self: (self._skip(), 0)[1])
    checker.show_dialog()
    assert ctx.settings[SKIPPED_SETTING] == "99.0.0" and button.isHidden()
    checker.found(newer, manual=False)
    assert button.isHidden()
    dialog = update_check.UpdateDialog(ctx, newer, window)
    assert dialog.download.isEnabled() and not update_check.UpdateDialog(ctx, Release("99.0.0", "p"), window).download.isEnabled()
