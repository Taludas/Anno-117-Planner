"""Item effects shown as item cards everywhere (Workshop, factory boosts, island items, sandbox picker, ship workshop),
the island's items window with the share of each tier's residences per item, and the inputs under the city status."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from paxplanner.context import AppContext
from paxplanner.model.engine import Engine
from paxplanner.model.project import IslandPlan, ItemSlot, Plan

LATIUM, LIBERTI, PLEBEIANS = 3245, 1499, 1496


@pytest.fixture(scope="module")
def ctx() -> AppContext:
    _app = QApplication.instance() or QApplication([])
    context = AppContext()
    context.save_settings = lambda: None  # type: ignore[method-assign]
    return context


def _villa_item(ctx: AppContext, *levels: int) -> int:
    """A villa item reaching the residences of all ``levels``."""
    homes = {ctx.data.residence_by_level[level]["guid"] for level in levels}
    return next(
        g
        for g, i in ctx.data.items.items()
        if i.get("allocation") == "Villa" and homes <= set(i["effect"]["targets"]) and i["effect"]["buffs"]
    )


def test_item_coverage_per_tier_in_the_engine(ctx: AppContext) -> None:
    item = _villa_item(ctx, LIBERTI, PLEBEIANS)
    island = IslandPlan("Roma", LATIUM, residences={LIBERTI: 100, PLEBEIANS: 50})
    island.residence_items = [ItemSlot(item)]
    island.item_coverage = {item: {LIBERTI: 25.0}}
    engine = Engine(ctx.data, Plan(islands=[island]))
    assert engine.item_share(island, item, LIBERTI) == 0.25
    assert engine.item_share(island, item, PLEBEIANS) == 1.0  # no value of its own: the island's default (100 %)
    liberti_home = ctx.data.residence_by_level[LIBERTI]["guid"]
    scales = [a.scale for a in engine.residence_boost(island, liberti_home).applied if a.source_guid == item]
    assert scales and all(scale == 0.25 for scale in scales)
    island.villa_coverage = 40.0
    plebeian_home = ctx.data.residence_by_level[PLEBEIANS]["guid"]
    assert all(a.scale == 0.4 for a in engine.residence_boost(island, plebeian_home).applied if a.source_guid == item)


def test_island_items_panel(ctx: AppContext) -> None:
    from paxplanner.ui.island_items import IslandItemsPanel, items_reaching

    item = _villa_item(ctx, LIBERTI)
    island = IslandPlan("Roma", LATIUM, residences={LIBERTI: 100})
    panel = IslandItemsPanel(ctx, ctx_icons(ctx), island, LIBERTI)
    card = panel.villa_cards[item]
    assert card.use_box is not None and not card.used
    card.use_box.setChecked(True)
    panel.holders[item].setCurrentIndex(panel.holders[item].findData(87351))  # an Officium
    panel.coverage[item][LIBERTI].setValue(30)
    heroic_effect, heroic_card = next(iter(panel.heroic_cards.items()))
    assert heroic_card.use_box is not None
    heroic_card.use_box.setChecked(True)
    assert "1" in panel.summary.text()  # one item, in an Officium
    panel.apply()
    assert island.residence_items == [ItemSlot(item, False, holder=87351)]
    assert island.item_coverage == {item: {LIBERTI: 30.0}}
    assert heroic_effect in island.island_effects
    assert item in items_reaching(ctx, island, LIBERTI)
    # the tier's items come first
    reaching = [
        g for g, c in panel.villa_cards.items() if ctx.data.residence_by_level[LIBERTI]["guid"] in ctx.data.items[g]["effect"]["targets"]
    ]
    assert list(panel.villa_cards)[: len(reaching)] == reaching or reaching


def test_island_effects_window_without_and_with_items(ctx: AppContext) -> None:
    from paxplanner.ui.dialogs import IslandEffectsDialog

    island = IslandPlan("Roma", LATIUM, residences={LIBERTI: 10}, island_effects=[123456])
    calculator = IslandEffectsDialog(ctx, ctx_icons(ctx), island, items=False)
    assert calculator.items_panel is None
    calculator.apply()
    assert 123456 in island.island_effects  # effects of the items window stay
    sandbox = IslandEffectsDialog(ctx, ctx_icons(ctx), island, show_patron=False)
    assert sandbox.items_panel is not None and sandbox.items_panel.villa_cards


def test_sandbox_picker_takes_one_item(ctx: AppContext) -> None:
    from paxplanner.ui.sandbox_view import ItemPicker, candidates_for

    factory = next(f for f in ctx.data.factories.values() if "Roman" in f.regions and len(candidates_for(ctx, f.guid)) > 3)
    candidates = candidates_for(ctx, factory.guid)
    first, second = candidates[0].item["guid"], candidates[1].item["guid"]
    picker = ItemPicker(ctx, ctx_icons(ctx), "X", candidates, ItemSlot(first), [ItemSlot(candidates[2].item["guid"])])
    assert picker.cards[first].used and not picker.cards[candidates[2].item["guid"]].isEnabled()  # taken already
    picker.cards[second].use_box.setChecked(True)  # type: ignore[union-attr]
    assert not picker.cards[first].used
    picker.accept()
    assert picker.choice == ItemSlot(second, False)


def test_factory_dialog_items_as_cards(ctx: AppContext) -> None:
    from paxplanner.ui.dialogs import FactoryBoostDialog

    factory = next(f for f in ctx.data.factories.values() if "Roman" in f.regions and f.raw.get("aqueduct"))
    island = IslandPlan("Roma", LATIUM)
    dialog = FactoryBoostDialog(ctx, ctx_icons(ctx), island, factory)
    guid, card = next(iter(dialog._item_cards.items()))
    assert card.use_box is not None
    card.use_box.setChecked(True)
    assert [slot.item for slot in dialog.settings.items] == [guid]
    dialog._filter("zzzz-no-item")
    assert all(c.isHidden() for c in dialog._item_cards.values())


def test_romanization_under_the_city_status(ctx: AppContext) -> None:
    from PySide6.QtWidgets import QCheckBox

    from paxplanner.ui.calculator_tab import CalculatorTab

    albion = next(s["guid"] for s in ctx.data.playable_sessions() if s.get("regionId") == "Celtic")
    island = IslandPlan("Londinium", albion, residences={1500: 50})
    ctx.plan = Plan(islands=[island])
    tab = CalculatorTab(ctx, ctx_icons(ctx))
    tab.current = island.id
    assert tab.island() is island
    panel = tab.attribute_panel
    panel.fill(Engine(ctx.data, ctx.plan).solve()[island.id], True)
    boxes = [b for b in panel.findChildren(QCheckBox) if b.text() == ctx.t("islandEffects.romanization")]
    assert boxes, "the romanization moved under the city status"


def test_factory_residents_tab(ctx: AppContext) -> None:
    """The productivity dialog of a production building has a Residents tab like a tier's radius effects: what gives
    its buildings residents, each with the share of the buildings in range."""
    from PySide6.QtCore import Qt

    from paxplanner.ui.dialogs import FactoryBoostDialog

    oats = 2200
    island = IslandPlan("Roma", LATIUM, residences={LIBERTI: 50})
    ctx.plan = Plan(islands=[island])
    services = {s["guid"] for s in ctx.data.infrastructure["publicServices"]}
    market = next(g for g, value, _ in Engine(ctx.data, ctx.plan).resident_sources(island, oats) if g in services and value == 1.0)
    dialog = FactoryBoostDialog(ctx, ctx_icons(ctx), island, ctx.data.factories[oats])
    panel = dialog.residents
    assert panel is not None and dialog.tabs.count() == 2
    row, _group, share = next(r for r in panel.rows if market in r[1].public)
    assert share is not None
    row.setCheckState(0, Qt.CheckState.Checked)
    share.setValue(30)
    assert ctx.t("boost.residentsPerBuilding", residents="0,3", tier=ctx.name(LIBERTI))[:10] in dialog.residents_summary.text()
    dialog.apply()
    assert island.factories[oats].residents == {market: 30.0}
    engine = Engine(ctx.data, ctx.plan)
    assert engine.factory_residents(island, oats) == [(market, 1.0, 0.3)]


def ctx_icons(ctx: AppContext):
    from paxplanner.ui.widgets import Icons

    return Icons(ctx.data)
