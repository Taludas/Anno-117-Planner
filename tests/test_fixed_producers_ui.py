"""Fixed buildings of a producer type in the calculator: the dialog sets a number per type, the Production column
shows them next to the producer's buildings."""

import pytest
from PySide6.QtWidgets import QApplication, QDialog

from paxplanner.context import AppContext
from paxplanner.model.project import IslandPlan, Plan

LATIUM = 3245
WASHER, MINE = 31753, 50280


@pytest.fixture
def ctx() -> AppContext:
    _app = QApplication.instance() or QApplication([])
    context = AppContext()
    context.save_settings = lambda: None  # type: ignore[method-assign]
    context.save_plan = lambda: None  # type: ignore[method-assign]
    return context


def test_fixed_buildings_dialog_and_row(ctx: AppContext) -> None:
    from paxplanner.ui.calculator_tab import COL_BUILDINGS, CalculatorTab, FixedProducersDialog
    from paxplanner.ui.widgets import Icons

    if not all(g in ctx.data.factories for g in (WASHER, MINE)):
        pytest.skip("game data without the gold producers")
    gold_ore = ctx.data.factories[MINE].output
    island = IslandPlan("Cinis", LATIUM, id="c", extra_demand={gold_ore: 5.0}, existing={WASHER: 9})
    ctx.plan = Plan(islands=[island])
    icons = Icons(ctx.data)
    dialog = FixedProducersDialog(ctx, icons, island, gold_ore, "Roman", 5.0)
    assert set(dialog.spins) >= {WASHER, MINE}  # every type the island can build
    dialog.spins[WASHER][0].setValue(9)
    dialog.apply()
    assert island.fixed_producers == {WASHER: 9}
    dialog.spins[WASHER][0].setValue(0)
    dialog.apply()
    assert island.fixed_producers == {}
    island.fixed_producers = {WASHER: 9}
    tab = CalculatorTab(ctx, icons)
    tab.current = island.id
    tab.refresh()
    texts = []
    stack = [tab.tree.topLevelItem(i) for i in range(tab.tree.topLevelItemCount())]
    while stack:
        item = stack.pop()
        if item is None:
            continue
        texts.append(item.text(COL_BUILDINGS))
        stack.extend(item.child(i) for i in range(item.childCount()))
    suffix = ctx.t("calc.fixedSuffix", count="9")
    assert any(suffix in text for text in texts), texts
    assert isinstance(dialog, QDialog)
