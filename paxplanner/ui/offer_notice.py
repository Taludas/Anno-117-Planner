"""Notices for starred items on offer: a bar in the main window and a Windows notification.

``OfferNotifier`` compares each ItemOffers message with the last one (``OfferWatch``) and emits a notice for the
starred items a trader newly offers, and once per trader for those already on offer when the trader is first seen.
``NoticeBar`` shows the last notice above the tabs until it is closed; its button (like a click on the Windows
notification) opens the offer in Statistics → Item offers.
"""

from __future__ import annotations

import html
from collections.abc import Iterable

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QToolButton

from paxplanner.context import AppContext
from paxplanner.live.offer_watch import OfferHits, OfferWatch, Pair
from paxplanner.live.protocol import ItemOffer
from paxplanner.ui import theme
from paxplanner.ui.live_trade import STAR, offer_name
from paxplanner.ui.wiki_common import rich


class OfferNotifier(QObject):
    notice = Signal(str, str, int, int)  # title, text (one offer per line), the first offer's trader and item

    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        self.watch = OfferWatch()

    def reset(self) -> None:
        self.watch.reset()

    def handle(self, offers: Iterable[ItemOffer]) -> OfferHits:
        hits = self.watch.update(offers, self.ctx.starred_items())
        if hits:
            title, text = self.texts(hits)
            trader, item = (hits.new or hits.present)[0]
            self.notice.emit(title, text, trader, item)
        return hits

    def line(self, pair: Pair) -> str:
        trader, item = pair
        return self.ctx.t("offers.noticeLine", item=offer_name(self.ctx, item), trader=offer_name(self.ctx, trader))

    def texts(self, hits: OfferHits) -> tuple[str, str]:
        t = self.ctx.t
        if hits.new:
            lines = [self.line(p) for p in hits.new]
            if hits.present:
                lines.append(t("offers.alsoOnOffer", items=", ".join(self.line(p) for p in hits.present)))
            return t("offers.noticeNew", count=len(hits.new)), "\n".join(lines)
        return t("offers.noticePresent", count=len(hits.present)), "\n".join(self.line(p) for p in hits.present)


class NoticeBar(QFrame):
    """The last notice above the tabs: star, title, offers, Show and close."""

    showRequested = Signal(int, int)  # trader, item

    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        self.offer: Pair = (0, 0)
        self.setObjectName("offerNotice")
        self.setStyleSheet(f"QFrame#offerNotice {{ background: {theme.BG_SECTION}; border: 1px solid {theme.GOLD}; border-radius: 4px; }}")
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 4, 6, 4)
        self.text = rich("")
        self.text.setWordWrap(True)
        row.addWidget(self.text, 1)
        self.show_button = QPushButton()
        self.show_button.clicked.connect(lambda: self.showRequested.emit(*self.offer))
        row.addWidget(self.show_button)
        close = QToolButton()
        close.setText("✕")
        close.setAutoRaise(True)
        close.clicked.connect(self.hide)
        row.addWidget(close)
        self.hide()
        ctx.languageChanged.connect(self.retranslate)
        self.retranslate()

    def retranslate(self) -> None:
        self.show_button.setText(self.ctx.t("offers.show"))

    def show_notice(self, title: str, text: str, trader: int, item: int) -> None:
        self.offer = (trader, item)
        body = " · ".join(html.escape(line) for line in text.splitlines())
        self.text.setText(f"<span style='color:{theme.GOLD}'>{STAR} <b>{html.escape(title)}</b></span>&nbsp;&nbsp;{body}")
        self.show()
