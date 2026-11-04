# PyInstaller spec for Anno 117 Planner (Windows and Linux).
# Build: uv run --extra build pyinstaller paxplanner.spec --noconfirm
# Output: dist/Anno117Planner/ (folder build, starts fast and avoids antivirus false positives of one-file builds)
import sys

block_cipher = None

a = Analysis(
    ["paxplanner/__main__.py"],
    pathex=["."],
    datas=[("paxplanner/data", "paxplanner/data")],
    hiddenimports=[],
    excludes=[
        "tkinter",
        "PySide6.QtNetwork",
        "PySide6.QtQml",
        "PySide6.QtQuick",
        "PySide6.QtWebEngineCore",
        "PySide6.QtMultimedia",
        "PySide6.Qt3DCore",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Anno117Planner",
    icon="paxplanner/data/app_icon.ico" if sys.platform == "win32" else None,
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, strip=False, upx=False, name="Anno117Planner")
