"""Research Planner: "Research everything" marks the whole tree (repeatable discoveries once)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMessageBox

from paxplanner.context import AppContext
from paxplanner.ui.research_view import ResearchView
from paxplanner.ui.widgets import Icons


def test_research_everything(monkeypatch) -> None:
    QApplication.instance() or QApplication([])
    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    ctx.save_plan = lambda: None  # type: ignore[method-assign]
    view = ResearchView(ctx, Icons(ctx.data))
    ctx.plan.research_queue = [next(iter(view.tree.techs))]
    monkeypatch.setattr(QMessageBox, "question", lambda *_args, **_kw: QMessageBox.StandardButton.Yes)
    view._research_all()
    assert set(ctx.plan.techs) == set(view.tree.techs)
    repeatable = {g for g, t in view.tree.techs.items() if t.get("repeatable")}
    assert repeatable and ctx.plan.tech_counts == dict.fromkeys(repeatable, 1)
    assert ctx.plan.research_queue == []


def test_stack_repeatable() -> None:
    """Shift+click queues ten levels of a repeatable discovery with one plan change."""
    from paxplanner.ui.research_view import STACK

    QApplication.instance() or QApplication([])
    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    ctx.save_plan = lambda: None  # type: ignore[method-assign]
    view = ResearchView(ctx, Icons(ctx.data))
    tech = next(g for g, t in view.tree.techs.items() if t.get("repeatable"))
    ctx.plan.techs, ctx.plan.tech_counts, ctx.plan.research_queue = [], {}, []
    changes = []
    ctx.planChanged.connect(lambda: changes.append(1))
    view.click(tech, STACK)
    assert ctx.plan.research_queue.count(tech) == STACK
    assert len(changes) == 1
    repeats = [e.repeat for e in view.entries if e.tech == tech]
    assert repeats == list(range(STACK)), "every level costs more than the one before"
    badges = view.nodes[tech].badges
    assert [n for n, _ in badges] == [i + 1 for i, e in enumerate(view.entries) if e.tech == tech]


def test_hidden_page_refreshes_when_shown() -> None:
    from PySide6.QtWidgets import QWidget

    from paxplanner.ui.widgets import RefreshWhenShown

    QApplication.instance() or QApplication([])
    page = QWidget()
    calls = []
    lazy = RefreshWhenShown(page, lambda: calls.append(1))
    lazy.changed()
    lazy.changed()
    assert calls == [], "hidden: nothing recalculated"
    page.show()
    assert calls == [1], "shown: recalculated once"
    lazy.changed()
    assert calls == [1, 1], "visible: recalculated right away"


def test_reset_single_discovery() -> None:
    """Right click → reset: the one discovery is not researched (no levels) and out of the queue; others stay."""
    QApplication.instance() or QApplication([])
    ctx = AppContext()
    ctx.save_settings = lambda: None  # type: ignore[method-assign]
    ctx.save_plan = lambda: None  # type: ignore[method-assign]
    view = ResearchView(ctx, Icons(ctx.data))
    tech = next(g for g, t in view.tree.techs.items() if t.get("repeatable"))
    other = next(g for g in view.tree.techs if g != tech)
    ctx.plan.techs, ctx.plan.tech_counts, ctx.plan.research_queue = [tech, other], {tech: 4}, [tech, tech]
    view._level_down(tech)
    assert ctx.plan.tech_counts[tech] == 3
    view.reset_tech(tech)
    assert tech not in ctx.plan.techs and tech not in ctx.plan.tech_counts and tech not in ctx.plan.research_queue
    assert other in ctx.plan.techs
