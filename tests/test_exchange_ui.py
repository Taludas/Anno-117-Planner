"""Exchange format in the app: reading without touching the open plan, replacing it, export, the report text (R1-R4);
the plan file version gate; game island links in the plan (R30); duplicating and deleting islands (R14, PD8)."""

import json
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from paxplanner.context import AppContext
from paxplanner.model.exchange import FORMAT, ExchangeError
from paxplanner.model.game_island import ALL_AREAS, link_mode, migrate_live_links
from paxplanner.model.project import PLAN_VERSION, IslandPlan, Plan, PlanVersionError, RouteSettings

LATIUM, LIBERTI = 3245, 1499


@pytest.fixture
def ctx() -> AppContext:
    _app = QApplication.instance() or QApplication([])
    context = AppContext()
    context.save_settings = lambda: None  # type: ignore[method-assign]
    context.save_plan = lambda: None  # type: ignore[method-assign]
    return context


def test_read_apply_and_export(ctx: AppContext, tmp_path: Path) -> None:
    from paxplanner.ui.exchange_report import report_html

    path = tmp_path / "in.json"
    path.write_text(
        json.dumps({"format": FORMAT, "formatVersion": "1.0", "generator": {"name": "x"}, "islands": [{"id": "a", "session": LATIUM}]}),
        encoding="utf-8",
    )
    before = ctx.plan
    plan, report = ctx.read_exchange(path)
    assert ctx.plan is before  # nothing replaced before the confirmation (R2)
    html = report_html(ctx, report)
    assert ctx.t("exchange.notProvided") in html and "fertilities" in html
    ctx.apply_import(plan)
    assert ctx.plan is plan and ctx.plan.islands[0].id == "a"
    out = tmp_path / "out.json"
    ctx.export_exchange(out)
    written = json.loads(out.read_text(encoding="utf-8"))
    assert written["islands"][0]["id"] == "a" and written["settings"]["dlcs"]
    newer = tmp_path / "newer.json"
    newer.write_text(json.dumps({"format": FORMAT, "formatVersion": "2.0", "generator": {"name": "x"}}), encoding="utf-8")
    with pytest.raises(ExchangeError) as error:
        ctx.read_exchange(newer)
    assert "2.0" in ctx.t(f"exchange.error.{error.value.code}", **error.value.params)


def test_menu_has_the_exchange_entries(ctx: AppContext) -> None:
    from paxplanner.ui.main_window import MainWindow

    window = MainWindow(ctx)
    texts = [a.text() for a in window.menu.actions()]
    assert any(ctx.t("exchange.import") in t for t in texts) and any(ctx.t("exchange.export") in t for t in texts)
    # the title names the open plan file and follows a plan opened from another file
    assert window.windowTitle().endswith(ctx.plan_path.stem)
    ctx.plan_path = ctx.plan_path.with_name("Imperium Romanum.json")
    ctx.planChanged.emit()
    assert window.windowTitle().endswith("– Imperium Romanum")
    window.close()
    window.deleteLater()  # other tests count the open windows
    QApplication.processEvents()


def test_plan_version_gate(tmp_path: Path) -> None:
    plan = Plan(islands=[IslandPlan("A", LATIUM, game_name="Juliana", ext={"raw": {"notes": {"x": 1}}})])
    path = tmp_path / "plan.json"
    plan.save(path)
    loaded = Plan.load(path)
    assert loaded.islands[0].ext == {"raw": {"notes": {"x": 1}}} and loaded.islands[0].game_name == "Juliana"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == PLAN_VERSION
    data["version"] = PLAN_VERSION + 1
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(PlanVersionError):
        Plan.load(path)
    # a version 1 plan (no ext, no game name) loads
    old = {"version": 1, "islands": [{"name": "B", "session": LATIUM}]}
    assert Plan.from_json(old).islands[0].ext == {}


def test_live_links_move_into_the_plan() -> None:
    a, b, c = IslandPlan("A", LATIUM, id="a"), IslandPlan("B", LATIUM, id="b"), IslandPlan("C", LATIUM, id="c")
    settings = {"live_links": {"a": "Juliana", "b": ALL_AREAS, "other": "Tiberia"}}
    assert migrate_live_links(Plan(islands=[a, b, c]), settings)
    assert a.game_name == "Juliana" and link_mode(b) == ALL_AREAS and link_mode(c) == ""
    assert settings == {"live_links": {"other": "Tiberia"}}  # links of other plan files wait for their plan


def test_duplicate_and_delete(ctx: AppContext) -> None:
    from paxplanner.ui.calculator_tab import CalculatorTab
    from paxplanner.ui.widgets import Icons

    island = IslandPlan(
        "Roma", LATIUM, id="roma", game_key=8513, game_name="Juliana", ext={"raw": {"notes": {"n": 1}}, "planner": {"liveLink": "*"}}
    )
    other = IslandPlan("Ostia", LATIUM, id="ostia", supplied_by={2088: {"roma": -1.0}})
    ctx.plan = Plan(islands=[island, other], routes={"roma>ostia": RouteSettings(ships=1)})
    tab = CalculatorTab(ctx, Icons(ctx.data))
    tab._duplicate_island(island)
    clone = ctx.plan.islands[-1]
    # the copy keeps the preserved data (notes) but is no game island (PD8)
    assert clone.ext["raw"] == {"notes": {"n": 1}} and clone.game_key is None and clone.game_name is None and link_mode(clone) == ""
    ctx.plan.remove_island(island)
    assert "roma>ostia" not in ctx.plan.routes and other.supplied_by == {}
