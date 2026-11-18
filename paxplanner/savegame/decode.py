"""Decoding an Anno 117 savegame (.a8s) into XML: the tool wrappers of the Anno 117 Layout Tool's ``savegame_parser.py``
(same author), unchanged, plus the decode chain and the session GUIDs of the converter (see ``convert.py``).

Pipeline: RdaConsole extracts ``data.a7s`` from the .a8s archive -> zlib -> FileDBReader turns the FileDB into the
outer XML -> the session ``BinaryData`` blobs of ``MetaGameManager/GameSessions`` -> FileDBReader again -> one XML per
session. The XML files are large (about 230 MB outer, 50-120 MB per session); they go to a work folder.
"""

from __future__ import annotations

import re
import subprocess
import zlib
from collections.abc import Callable
from pathlib import Path

from paxplanner.savegame.tools import tool_env


class ParseError(Exception):
    """A savegame could not be decoded (tool failure, missing data)."""


# ---------------------------------------------------------------------- tool wrappers (Layout Tool)


def _rda_extract(rda_exe: Path, a8s_path: Path, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [str(rda_exe), "extract", "-f", str(a8s_path), "-o", str(out_dir), "-y", "-n"],
        capture_output=True,
        check=False,
        text=True,
        timeout=90,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),  # no console window from the windowed exe
        env=tool_env(),  # FileDBReader (.NET 6) also runs on a newer .NET
    )
    if result.returncode != 0:
        raise ParseError(f"RdaConsole failed (exit {result.returncode}):\n{result.stderr[:500]}")


def _filedb_to_xml(fdb_exe: Path, input_path: Path, timeout: int = 300) -> Path:
    result = subprocess.run(
        [str(fdb_exe), "decompress", "-f", input_path.name, "-y"],
        capture_output=True,
        check=False,
        text=True,
        timeout=timeout,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),  # no console window from the windowed exe
        env=tool_env(),  # FileDBReader (.NET 6) also runs on a newer .NET
        cwd=str(input_path.parent),
    )
    xml_path = input_path.with_suffix(".xml")
    if not xml_path.exists() or xml_path.stat().st_size == 0:
        raise ParseError(
            f"FileDBReader produced no XML for '{input_path.name}'.\n"
            f"Exit {result.returncode}\n"
            f"stdout: {(result.stdout or '').strip()[:300]}\n"
            f"stderr: {(result.stderr or '').strip()[:300]}"
        )
    return xml_path


def _zlib_decompress(src: Path, dst: Path) -> None:
    data = src.read_bytes()
    try:
        dst.write_bytes(zlib.decompress(data))
    except zlib.error as exc:
        raise ParseError(f"zlib decompression of '{src.name}' failed: {exc}") from exc


def _find_file(search_dir: Path, patterns: tuple[str, ...]) -> Path | None:
    for pat in patterns:
        matches = [p for p in search_dir.rglob(pat) if p.is_file()]
        if matches:
            return max(matches, key=lambda p: p.stat().st_size)
    return None


def _extract_all_session_binaries(outer_xml_path: Path, work_dir: Path, progress_cb: Callable[[str], None] | None) -> list[Path]:
    """Stream the outer XML and collect ALL BinaryData blobs found under MetaGameManager/GameSessions (one per game-world
    session, e.g. Latium + Albion). Returns a list of Paths to the extracted binary files."""
    if progress_cb:
        progress_cb("Locating session BinaryData in outer XML…")
    binary = re.compile(r"<BinaryData>([0-9A-Fa-f]+)</BinaryData>")
    in_game_sessions = False
    results: list[Path] = []
    with open(outer_xml_path, encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if "<GameSessions>" in s:
                in_game_sessions = True
            elif "</GameSessions>" in s:
                break
            if in_game_sessions:
                m = binary.search(s)
                if m:
                    bin_path = work_dir / f"session_{len(results)}.bin"
                    bin_path.write_bytes(bytes.fromhex(m.group(1)))
                    results.append(bin_path)
    return results


# ---------------------------------------------------------------------- decode chain (converter)


def decode_save(save: Path, rda: Path, fdb: Path, work: Path, say: Callable[[str], None]) -> tuple[Path, list[Path]]:
    """.a8s -> data.a7s -> zlib -> outer XML + one decoded XML per session. Returns (outer xml, session xmls)."""
    outer_dir = work / "outer"
    say("extract")
    _rda_extract(rda, save, outer_dir)
    a7s = _find_file(outer_dir, ("data.a7s", "*.a7s"))
    if a7s is None:
        raise ParseError("no data.a7s in the savegame archive")
    raw = work / "data_raw.bin"
    _zlib_decompress(a7s, raw)
    say("outer")
    outer_xml = _filedb_to_xml(fdb, raw, timeout=600)
    blobs = _extract_all_session_binaries(outer_xml, work, None)
    sessions = []
    for index, blob in enumerate(blobs):
        say(f"session:{index + 1}:{len(blobs)}")
        sessions.append(_filedb_to_xml(fdb, blob, timeout=900))
    return outer_xml, sessions


def session_guids(outer_xml: Path) -> list[int]:
    """The GUIDs of the sessions in the order of their blobs."""
    guids: list[int] = []
    inside = False
    with open(outer_xml, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            text = line.strip()
            if text == "<GameSessions>":
                inside = True
            elif text == "</GameSessions>":
                break
            elif inside:
                match = re.match(r"<SessionGUID>([0-9A-Fa-f]+)</SessionGUID>", text)
                if match:
                    guids.append(int.from_bytes(bytes.fromhex(match.group(1)), "little"))
    return guids
