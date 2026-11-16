# pyright: reportOptionalMemberAccess=false, reportOptionalSubscript=false, reportOptionalIterable=false, reportArgumentType=false, reportAttributeAccessIssue=false
import json
import struct

from paxplanner.live.protocol import AreaStatistics, MessageType, ProductionEntry, decode_text, encode_area, parse_message
from paxplanner.live.store import StatisticsStore
from paxplanner.paths import REPLAY_DIR


def _area(name: str = "Juliana", island: int = 5, session: int = 3245) -> AreaStatistics:
    entry = ProductionEntry(2068, 23.2, 24.7, -1.5, 27.9, 24.7, 6, 24, 0.0, -24, 27.8, 464.5, {2181: 18}, {2200: 6})
    return AreaStatistics(1, island, 1, session, name, 374522200, [entry])


def test_area_roundtrip() -> None:
    raw = encode_area(_area())
    size = struct.unpack_from("<i", raw)[0]
    assert size == len(raw) - 4
    message = parse_message(raw[4:])
    assert message is not None and message.type == MessageType.AREA_PRODUCTION_STATISTICS
    area = message.area
    assert area is not None
    assert (area.session_guid, area.island_id, area.area_name) == (3245, 5, "Juliana")
    entry = area.entries[0]
    assert entry.product == 2068 and entry.buildings == 6
    assert abs(entry.generation - 23.2) < 1e-4
    assert entry.workforce == {2181: 18} and entry.buildings_by_guid == {2200: 6}


def test_version_and_session_messages() -> None:
    assert parse_message(bytes([0]) + struct.pack("<i", 2)).version == 2
    name = b"Pax"
    message = parse_message(bytes([1, len(name)]) + name)
    assert message.type == MessageType.SESSION_START and message.session_name == "Pax"
    assert parse_message(bytes([2])).type == MessageType.SESSION_END


def test_umlauts_in_both_encodings() -> None:
    for encoding in ("utf-8", "cp1252"):
        name = "Kölner Häfen".encode(encoding)
        message = parse_message(bytes([MessageType.SESSION_START, len(name)]) + name)
        assert message is not None and message.session_name == "Kölner Häfen", encoding
    raw = encode_area(_area("Großgrün"))[4:]  # without the size prefix
    utf8, single = "Großgrün".encode(), "Großgrün".encode("cp1252")
    message = parse_message(raw.replace(bytes([len(utf8)]) + utf8, bytes([len(single)]) + single))
    assert message is not None and message.area is not None and message.area.area_name == "Großgrün"
    assert decode_text('data: {"name": "Würzburg"}'.encode("cp1252")).endswith('"Würzburg"}')


def test_names_the_game_sends_without_umlauts() -> None:
    """The game sends every character outside ASCII as "_" ("K_ln"): a known name that fits restores it, an unclear
    one stays as sent."""
    from paxplanner.live.store import StatisticsStore, restore_name

    assert restore_name("K_ln", ["Köln", "Rom"]) == "Köln"
    assert restore_name("K_ln", ["Köln", "Käln"]) == "K_ln"  # two fit: not clear
    assert restore_name("K_ln", ["Kaln"]) == "K_ln"  # "_" stands only for a non-ASCII character
    assert restore_name("Gro_gr_n", ["Großgrün"]) == "Großgrün"
    assert restore_name("Rom", ["Köln"]) == "Rom"
    store = StatisticsStore()
    store.known_names = lambda: ["Köln"]
    state = store.add(_area("K_ln"))
    assert state.name == "Köln"


def test_truncated_payload_does_not_raise() -> None:
    raw = encode_area(_area())[4:]
    message = parse_message(raw[:20])
    assert message is not None


def test_replay_file_parses_and_store_keys_include_session() -> None:
    store = StatisticsStore()
    for line in (REPLAY_DIR / "test-replay-data.jsonl").read_text(encoding="utf-8").splitlines():
        store.add(AreaStatistics.from_json(json.loads(line)))
    assert len(store.areas) == 12
    assert set(store.sessions()) == {3245, 6627}
    # same island id in two sessions must stay two islands
    store.add(_area("Other", island=5, session=6627))
    assert (3245, 5, 1) in store.areas and (6627, 5, 1) in store.areas


def test_combined_sums_areas() -> None:
    store = StatisticsStore()
    store.add(_area("A", island=1))
    store.add(_area("B", island=2))
    combined = store.combined([(3245, 1, 1), (3245, 2, 1)])
    assert combined[2068].buildings == 12
    assert abs(combined[2068].generation - 46.4) < 1e-3


def test_pipe_reasons() -> None:
    """Why the pipe cannot be opened: shown in the Statistics tab instead of waiting forever."""
    from paxplanner.live.sources import PipeSource

    busy = OSError(22, "busy")
    busy.winerror = 231  # type: ignore[attr-defined]
    assert PipeSource.reason(busy) == "busy"
    assert PipeSource.reason(PermissionError(13, "denied")) == "denied"
    assert PipeSource.reason(FileNotFoundError(2, "missing")) == "missing"
