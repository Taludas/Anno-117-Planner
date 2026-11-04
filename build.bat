@echo off
rem Build the Windows release folder dist\Anno117Planner (requires uv: https://docs.astral.sh/uv/)
rem Optional first step after a game update: refresh the game data with the Asset Extractor
rem   cd "..\Asset Extractor" && uv run python -m assetextractor.conversion.paxplanner.build_all --app-dir "..\anno117-paxplanner\paxplanner\data\game"
cd /d "%~dp0"
rem a running planner locks its files: PyInstaller would delete half of the old build and stop
tasklist /FI "IMAGENAME eq Anno117Planner.exe" | find /I "Anno117Planner.exe" >nul && (
  echo Anno117Planner.exe is still running - close it first.
  exit /b 1
)
uv sync --extra build || exit /b 1
uv run pytest -q || exit /b 1
uv run pyinstaller paxplanner.spec --noconfirm || exit /b 1
echo.
echo Built: %~dp0dist\Anno117Planner\Anno117Planner.exe
