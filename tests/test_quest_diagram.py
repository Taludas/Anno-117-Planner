"""Questline Explorer diagram: the scene keeps its edges and labels. Clicking a line or label looks it up with
``itemAt``; without a kept reference PySide made a temporary wrapper for it and deleted the item with the wrapper,
so lines and labels vanished while clicking around."""

import gc
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QGraphicsPathItem, QGraphicsRectItem, QGraphicsSimpleTextItem

from paxplanner.model import quests as Q
from paxplanner.paths import GAME_DATA_DIR
from paxplanner.ui.quest_view import NODE_H, NODE_W, NodeItem, QuestDiagram

pytestmark = pytest.mark.skipif(not Q.QuestData.available(GAME_DATA_DIR), reason="no quest export")


def test_edges_and_labels_survive_garbage_collection() -> None:
    app = QApplication.instance() or QApplication([])
    data = Q.QuestData(GAME_DATA_DIR)
    quest = data.by_guid[99564]  # Potion Seller
    level = Q.build_tree(quest, data.nodes(quest), simplify=True)
    placed = Q.layout(level, NODE_W, NODE_H)
    items = [NodeItem(guid, "sequence", "", str(guid), None, []) for guid in [quest["guid"], *level.nodes]]
    edges = [(edge, edge.kind) for edge in level.edges]
    view = QuestDiagram()
    view.resize(1400, 2400)
    view.show()
    view.show_level(items, placed, edges)
    del items, edges
    for item in list(view.scene().items()):  # click every line and label
        if isinstance(item, NodeItem):
            continue
        point = view.mapFromScene(item.sceneBoundingRect().center())
        if view.viewport().rect().contains(point):
            QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
    gc.collect()
    app.processEvents()
    scene_items = view.scene().items()
    paths = [i for i in scene_items if isinstance(i, QGraphicsPathItem)]
    boxes = [i for i in scene_items if isinstance(i, QGraphicsRectItem)]
    captions = [i for i in scene_items if isinstance(i, QGraphicsSimpleTextItem)]
    assert paths and boxes
    assert len(captions) == len(boxes)  # every label box still has its text
    assert len(paths) % 2 == 0  # each line with its arrow head
    view.close()
    view.deleteLater()
    app.processEvents()


def test_path_highlight_and_image() -> None:
    app = QApplication.instance() or QApplication([])
    data = Q.QuestData(GAME_DATA_DIR)
    quest = data.by_guid[82828]  # Neptune's Salvation
    level = Q.build_tree(quest, data.nodes(quest), simplify=True)
    placed = Q.layout(level, NODE_W, NODE_H)
    items = [NodeItem(guid, "sequence", "", str(guid), None, []) for guid in [quest["guid"], *level.nodes]]
    view = QuestDiagram()
    view.show_level(items, placed, [(edge, "") for edge in level.edges])
    view.select(82970)  # the ship becomes yours: the storyline is on the way to it, the declining exit is not
    assert view.items_by_guid[quest["guid"]].opacity() == 1.0
    assert view.items_by_guid[82970].opacity() == 1.0
    assert any(item.opacity() < 1.0 for item in view.items_by_guid.values())
    # a right click asks for the whole tree again
    resets: list[bool] = []
    view.resetRequested.connect(lambda: resets.append(True))
    QTest.mouseClick(view.viewport(), Qt.MouseButton.RightButton)
    assert resets == [True]
    view.select(None)
    assert all(item.opacity() == 1.0 for item in view.items_by_guid.values())
    image = view.image()
    assert image.width() > 500 and image.height() > 500
    view.deleteLater()
    app.processEvents()
