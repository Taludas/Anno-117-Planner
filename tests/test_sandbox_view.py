# pyright: reportOptionalMemberAccess=false, reportOptionalSubscript=false, reportOptionalIterable=false, reportArgumentType=false, reportAttributeAccessIssue=false
"""Production sandbox page: building cards must not open stray windows (a widget made visible before it had a parent
popped up as a window of its own each time a chain was chosen)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from paxplanner.context import AppContext
from paxplanner.model.gamedata import GameData
from paxplanner.model.sandbox import patrons_for
from paxplanner.ui.sandbox_view import ProductionSandbox
from paxplanner.ui.widgets import Icons

SARDINES = 2955  # Neptune raises its productivity, Epona only gives it Population and Prestige
NEPTUNE = 27899
EPONA = 80861


def test_choosing_chains_opens_no_windows() -> None:
    app = QApplication.instance() or QApplication([])
    ctx = AppContext()
    ctx.settings.pop("hub_production", None)
    ctx.save_settings = lambda: None  # type: ignore[method-assign]  # keep the user's settings untouched
    sandbox = ProductionSandbox(ctx, Icons(ctx.data))
    sandbox.state.devotion[EPONA] = 8000.0  # cards with a patron choice
    sandbox.show()
    app.processEvents()
    page = sandbox.factories
    chains = [i for i in page._items() if i.childCount() and i.parent() is not None and i.parent().parent() is not None][:8]
    for chain in chains:
        page.tree.setCurrentItem(chain)
        app.processEvents()
        windows = [w for w in app.topLevelWidgets() if w.isVisible() and w is not sandbox]
        assert not windows, f"{chain.text(0)}: stray windows {[type(w).__name__ for w in windows]}"
    sandbox.close()


def test_factory_patrons_only_raise_productivity() -> None:
    data = GameData()
    assert set(patrons_for(data, SARDINES)) == {NEPTUNE, EPONA}
    assert patrons_for(data, SARDINES, productivity=True) == [NEPTUNE]


def test_stale_suggestions_are_made_anew() -> None:
    from paxplanner.model.project import ItemSlot
    from paxplanner.model.sandbox import SUGGESTION_VERSION, Setup
    from paxplanner.ui.sandbox_view import FactoryCard

    app = QApplication.instance() or QApplication([])
    ctx = AppContext()
    ctx.settings.pop("hub_production", None)
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    sandbox = ProductionSandbox(ctx, Icons(ctx.data))
    setups = sandbox.state.factory(2786)
    # rows of an older version: hand-filled rows, an outdated suggestion
    some = list(ctx.data.items)[:3]
    setups.setups = [Setup([ItemSlot(some[0])]), Setup([ItemSlot(some[1]), ItemSlot(some[2])]), Setup([], "productivity")]
    setups.suggested = 1
    card = FactoryCard(sandbox.factories, ctx.data.factories[2786], "Roman")
    app.processEvents()
    assert setups.suggested == SUGGESTION_VERSION
    assert setups.setups[0].items == [] and [s.name for s in setups.setups[1:]] == ["productivity", "maintenance", "extra"]
    card.deleteLater()


def test_fertility_texts_show_the_share() -> None:
    from paxplanner.ui.describe import effect_lines

    ctx = AppContext()
    buff = next(g for g, b in ctx.data.buffs.items() if (b.get("calc") or {}).get("fertilityPercent") == 50.0)
    assert any("50 %" in line for line in effect_lines(ctx, [buff]))


def test_in_range_groups_one_line_per_building() -> None:
    from paxplanner.ui.residence_options import AreaEffectsDialog
    from paxplanner.ui.sandbox_view import ResidenceCard

    app = QApplication.instance() or QApplication([])
    ctx = AppContext()
    ctx.settings.pop("hub_production", None)
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    sandbox = ProductionSandbox(ctx, Icons(ctx.data))
    card = ResidenceCard(sandbox.residences, 1496, "Roman")  # Plebeians
    groups = card._area_groups()
    bakery = next(g for g in groups if g.name == "Bakery")
    assert len(bakery.effects) == 2  # its good and its bad effect together
    assert {good for _, good in bakery.lines} == {True, False}
    assert not any(g.name.replace(",", "").replace(" ", "").isdigit() for g in groups)  # no bare GUIDs
    card.setups.effects = list(bakery.effects)
    dialog = AreaEffectsDialog(ctx, Icons(ctx.data), card.title, groups, card.setups.effects, card.setups.public_buildings)
    app.processEvents()
    effects, public = dialog.chosen()
    assert sorted(effects) == sorted(bakery.effects) and public == []
    # effects granted by a festival / research are lines of their own, named after what grants them (Cerealia: +1
    # income around bakeries, vintners and breweries is not the Bakery's own effect)
    granted = [g for g in groups if g.category == "granted"]
    assert not any(set(g.effects) & set(bakery.effects) for g in granted)
    cerealia = next(g for g in granted if "Cerealia" in g.name)
    assert "Bakery" in cerealia.detail
    # public buildings the tier has no need for (Temple: +2 residents for Plebeians) are offered as well
    temple = next(g for g in groups if g.category == "public" and g.public and "Temple" in g.name)
    assert any("+2" in line for line, _ in temple.lines)
    dialog.deleteLater()
    card.deleteLater()


def test_calculator_in_range_shares() -> None:
    """The calculator uses the sandbox's dialog with the share of the residences in range per building."""
    from paxplanner.ui.residence_options import AreaEffectsDialog, area_groups

    QApplication.instance() or QApplication([])
    ctx = AppContext()
    residence = ctx.data.residence_by_level[1496]
    groups = area_groups(ctx, residence, "Roman", set(ctx.data.residence_area_effects), set())
    bakery = next(g for g in groups if g.name == "Bakery")
    shares = {guid: 40.0 for guid in bakery.effects}
    dialog = AreaEffectsDialog(ctx, Icons(ctx.data), "Plebeians", groups, set(shares), shares=shares)
    assert dialog.shares() == shares
    dialog.deleteLater()
