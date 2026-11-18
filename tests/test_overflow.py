"""Goods overflow and rats (Aegyptus): the calculation against the game and the wiki page's sandbox."""

import pytest

from paxplanner.model import overflow as ov
from paxplanner.model.gamedata import GameData
from paxplanner.model.wiki import WikiData

# a granary of the game: 8 Capacious Granaries + 1 depot next to a Grand River Post (250 t), on Easy
STOCKS = [280, 0, 294, 381, 1067, 308, 500, 280, 434, 2274, 280, 280, 280, 280]
EASY = [ov.Level(500, 10), ov.Level(800, 25), ov.Level(1000, 50)]


def test_overflow_and_risk_match_the_game() -> None:
    groups = [ov.StorageGroup(0.2, 8, storage=300), ov.StorageGroup(1.0, 1, storage=100)]
    result = ov.evaluate(STOCKS, 250, groups, EASY)
    assert result.base == 3688
    assert result.factor == pytest.approx(2.6 / 9)
    assert round(result.overflow) == 1065  # the granary's "Current Overflow"
    assert result.level == 3 and result.chance == 50
    assert round(result.risk) == 14  # "Risk of Rats"
    assert result.over_capacity == []


def test_mixed_storages_take_the_mean() -> None:
    # the measurements of the community: T3 + T2 -> 52.5 % reduction, T3 + T1 or a depot -> 40 %, T3 + 3 T1 -> 20 %
    assert ov.storage_factor([ov.StorageGroup(0.2, 1), ov.StorageGroup(0.75, 1)]) == pytest.approx(1 - 0.525)
    assert ov.storage_factor([ov.StorageGroup(0.2, 1), ov.StorageGroup(1.0, 1)]) == pytest.approx(0.6)
    assert ov.storage_factor([ov.StorageGroup(0.2, 1), ov.StorageGroup(1.0, 3)]) == pytest.approx(0.8)
    assert ov.storage_factor([]) == 1.0


def test_research_lowers_granaries_but_not_depots() -> None:
    # one Granary and one depot: half of the research counts; a Capacious Granary and a depot: a sixth
    research = 10.0
    plain = [ov.StorageGroup(1.0, 1, research), ov.StorageGroup(1.0, 1)]
    assert 1 - ov.storage_factor(plain) == pytest.approx(research / 100 / 2)
    capacious = [ov.StorageGroup(0.2, 1, research), ov.StorageGroup(1.0, 1)]
    without = ov.storage_factor([ov.StorageGroup(0.2, 1), ov.StorageGroup(1.0, 1)])
    assert 1 - ov.storage_factor(capacious) / without == pytest.approx(research / 100 / 6)
    # Miut boosted (-100 %) silences a granary, never below 0
    assert ov.StorageGroup(0.75, 1, 130).effective == 0.0


def test_advice_helpers() -> None:
    assert ov.base_until(500, 0.25) == 2000
    groups = [ov.StorageGroup(0.2, 8), ov.StorageGroup(1.0, 1)]
    # Capacious Granaries bring the weight towards 20 %: 3,688 t can't drop below 738
    assert ov.extra_needed(3688, groups, ov.StorageGroup(0.2, 0), 500) is None
    needed = ov.extra_needed(3688, groups, ov.StorageGroup(0.2, 0), 800)
    assert needed is not None
    assert 3688 * ov.storage_factor([*groups, ov.StorageGroup(0.2, needed)]) < 800
    assert 3688 * ov.storage_factor([*groups, ov.StorageGroup(0.2, needed - 1)]) >= 800


def test_exported_overflow_data() -> None:
    data = WikiData(GameData().directory).overflow
    storages = {s["guid"]: s for s in data["storages"]}
    granaries = [s for s in data["storages"] if not s.get("goodsList")]
    assert [s["riskMultiplier"] for s in granaries] == [1.0, 0.75, 0.2]
    assert [s["storage"] for s in granaries] == [100.0, 200.0, 300.0]
    depot = next(s for s in data["storages"] if s.get("goodsList"))
    assert depot["riskMultiplier"] == 1.0 and depot["storage"] == 100.0
    assert [k["storage"] for k in data["kontors"]] == [75.0, 150.0, 250.0]
    assert len(data["goods"]) == 17
    easy = data["difficulties"]["Easy"]
    assert [(lvl["threshold"], lvl["chance"], lvl["health"]) for lvl in easy["levels"]] == [(500, 10, -1), (800, 25, -2), (1000, 50, -4)]
    assert easy["interval"] == 180 and easy["duration"] == 15
    tech = next(r for r in data["reducers"] if r["kind"] == "tech")
    assert tech["repeatable"] and tech["value"] == -1.0 and depot["guid"] not in tech["targets"]
    items = {r["guid"]: r for r in data["reducers"] if r["kind"] == "item"}
    assert sorted(r["value"] for r in items.values()) == [-80.0, -60.0, -20.0]
    assert any(r.get("boosted") == -100.0 for r in items.values())
    assert all(set(r["targets"]) == {s["guid"] for s in granaries} for r in data["reducers"])
    assert set(storages) >= {s["guid"] for s in granaries}


def test_overflow_page_sandbox() -> None:
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    from paxplanner.context import AppContext
    from paxplanner.ui.widgets import Icons
    from paxplanner.ui.wiki_tab import WikiTab

    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    ctx.settings.pop("wiki_overflow", None)
    wiki = WikiTab(ctx, Icons(ctx.data))
    page = wiki.page("overflow")
    page.load_example()
    page.dominant_box.setChecked(False)  # the example ticks it when the plan's dominant patron is Ceres
    page.difficulty.setCurrentIndex(page.difficulty.findData("Easy"))
    page.research.setValue(0)
    result = page.evaluate()
    assert round(result.overflow) == 1065 and round(result.risk) == 14
    assert "1,065" in page.cards[2].value.text()
    # Ceres dominant ("Conditor's Grace"): the Kontor stores 300 t more of every good, less is above it
    assert page.dominant is not None and page.dominant.amount == 300 and page.dominant.patron == 43594
    stocks = [box.value() for box in page.stock.values()]
    page.dominant_box.setChecked(True)
    assert page.kontor_storage() == 250 + 300
    assert page.evaluate().base == pytest.approx(sum(max(0, s - 550) for s in stocks))
    assert "Ceres" in page.dominant_box.text()
    page.dominant_box.setChecked(False)
    # the settings keep the sandbox
    assert ctx.settings["wiki_overflow"]["depots"] == 1
    # Felinist on all granaries: their weight drops by a fifth, the depot's stays
    row = page.rows[0]
    felinist = next(item for item in page.items if item["value"] == -20.0)
    row.items[felinist["guid"]].setChecked(True)
    assert page.evaluate().factor == pytest.approx((8 * 0.2 * 0.8 + 1) / 9)
    # Pest Control adds to the item's reduction
    page.research.setValue(10)
    assert page.evaluate().factor == pytest.approx((8 * 0.2 * 0.7 + 1) / 9)
    # without a depot only the granaries count
    page.depots.setValue(0)
    assert page.evaluate().factor == pytest.approx(0.2 * 0.7)
    # a second row of Large Granaries (no items) joins the mean
    page.add_row({"storage": page.granaries[1]["guid"], "count": 2})
    assert page.evaluate().factor == pytest.approx((8 * 0.2 * 0.7 + 2 * 0.75 * 0.9) / 10)
    page.remove_row(page.rows[-1])
    assert len(page.rows) == 1
    # reference tables: one row per difficulty, the kontors, granaries and the depot
    assert page.levels_table.rowCount() == 3
    assert page.storage_table.rowCount() == len(page.kontors) + len(page.granaries) + 1
    page.clear_stock()
    assert page.evaluate().base == 0 and page.evaluate().level == 0
