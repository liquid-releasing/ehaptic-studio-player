# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""The Stations tab: an icon row of destinations, one panel behind each.

This is a HOST, not a design. It arranges panels; it never reaches into one.
That separation is the point: the same panels can later be re-hosted as one
tab each — which may well read better once there are nine of them — by writing
a different container, with no edit to any panel.

The row is ordered by how likely a user is to touch it, not alphabetically:
Video first because every scene has one, then the e-stim stations (the
flagship, then the two FOC-Stim variants), then multi-axis, then the toys.
Stations ForgePlayer cannot yet drive stay in the row, greyed rather than
hidden — see `pending.py` for why absence would read as data loss.
"""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QLabel, QScrollArea, QStackedWidget,
    QToolButton, QVBoxLayout, QWidget,
)

from app.stations.base import StationHost, StationPanel, StationState
from app.stations.estim import EstimStationPanel
from app.stations.focstim import FocStimStationPanel
from app.stations.pending import PendingStationPanel
from app.stations.video import VideoStationPanel

# ForgePlayer's destinations, in row order. `osr2`/`sr6` are deliberately
# absent: they are spellings of `tcode`, and three chips for one device would
# be three ways to ask the same question.
STATION_ORDER: tuple[str, ...] = (
    "video",
    "estim3p", "focstim", "focstim4p",
    "tcode",
    "handy", "ossm", "lovense", "vacuglide",
    "shaker",
)


def planned_stations_selectable() -> bool:
    """Whether a station with no transport can be opened.

    A shipped build must not offer a page that leads nowhere — a button for a
    feature that doesn't exist reads as a fault the user should be able to
    fix. Running from source it stays open, because that is where the work
    happens.

    The chips themselves are NEVER hidden, in either build. A `.forge` carries
    nine stations and ForgePlayer plays one; a row that showed only the
    playable one would read as "FunscriptForge made something ForgePlayer
    threw away", which is exactly the impression the collapse bug left
    (`project_forgeplayer_station_collapse`). Visible-but-disabled says the
    true thing: it exists, it is coming, it is not your setup that's wrong.

    `FORGEPLAYER_SHOW_PLANNED=1` forces them open, for dogfooding a frozen
    build before a station's transport ships.
    """
    override = os.environ.get("FORGEPLAYER_SHOW_PLANNED", "").strip()
    if override:
        return override not in ("0", "false", "no")
    return not getattr(sys, "frozen", False)


# A dot per state, in the icon row. Colour carries the same information as the
# word beneath it — never colour alone.
_STATE_DOT = {
    StationState.READY:          ("#5ad17a", "ready"),
    StationState.NO_DATA:        ("#9ba3c4", "not in this scene"),
    StationState.NOT_CONFIGURED: ("#eab308", "needs setup"),
    StationState.DISABLED:       ("#6b7280", "off"),
    StationState.NO_TRANSPORT:   ("#4b5563", "no output yet"),
}


class StationsTab(QWidget):
    """Icon row + the selected station's panel."""

    def __init__(self, host: StationHost, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._host = host
        self._panels: dict[str, StationPanel] = {}
        self._chips: dict[str, QToolButton] = {}
        self._build()

    # ── Construction ──

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        lead = QLabel(
            "Each station is one place a scene can go, and how it gets "
            "there. Pick one to set up its output."
        )
        lead.setStyleSheet("color: #9ba3c4;")
        lead.setWordWrap(True)
        root.addWidget(lead)

        # Panels first: both the row and the stack need them, and a station
        # asked to describe itself twice is a station that can disagree with
        # itself.
        for station_id in STATION_ORDER:
            self._panels[station_id] = self._make_panel(station_id)

        root.addWidget(self._build_row())

        self._stack = QStackedWidget()
        for station_id in STATION_ORDER:
            panel = self._panels[station_id]
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setWidget(panel)
            self._stack.addWidget(scroll)
        root.addWidget(self._stack, 1)

        self._status_line = QLabel("")
        self._status_line.setWordWrap(True)
        self._status_line.setStyleSheet("color: #9ba3c4; font-size: 11px;")
        root.addWidget(self._status_line)

        first = next(
            (i for i, sid in enumerate(STATION_ORDER)
             if self._chips[sid].isEnabled()),
            0,
        )
        self._select(first)

    def _make_panel(self, station_id: str) -> StationPanel:
        """One line per station. Adding a real transport means swapping the
        class here and nothing else."""
        if station_id == "video":
            return VideoStationPanel(self._host)
        if station_id == "estim3p":
            return EstimStationPanel(self._host)
        if station_id == "focstim":
            return FocStimStationPanel(self._host)
        return PendingStationPanel(self._host, station_id)

    def _build_row(self) -> QWidget:
        holder = QScrollArea()
        holder.setWidgetResizable(True)
        holder.setFrameShape(QFrame.NoFrame)
        holder.setFixedHeight(92)
        holder.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        strip = QWidget()
        row = QHBoxLayout(strip)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        for i, station_id in enumerate(STATION_ORDER):
            chip = self._make_chip(station_id)
            self._group.addButton(chip, i)
            self._chips[station_id] = chip
            row.addWidget(chip)
        row.addStretch(1)
        self._group.idClicked.connect(self._select)

        holder.setWidget(strip)
        return holder

    def _make_chip(self, station_id: str) -> QToolButton:
        """One destination in the row. The panel supplies its own name and
        colour, so a chip never has to know which station it is."""
        panel = self._panels[station_id]
        chip = QToolButton()
        chip.setCheckable(True)
        chip.setAutoRaise(True)
        chip.setMinimumWidth(104)
        chip.setMinimumHeight(64)
        chip.setText(f"{panel.title()}\n{panel.subtitle()}")
        chip.setStyleSheet(self._chip_style(panel.ember()))
        if (panel.status().state is StationState.NO_TRANSPORT
                and not planned_stations_selectable()):
            chip.setEnabled(False)
        chip.setToolTip(self._chip_tooltip(panel))
        return chip

    def _chip_tooltip(self, panel: StationPanel) -> str:
        """The one place a chip's tooltip is decided.

        It was set here AND again on every refresh, and refresh won — so a
        disabled chip's explanation was written and immediately overwritten
        by the generic status line, which is the only text that would have
        told the user their channels are not being discarded.
        """
        status = panel.status()
        if (status.state is StationState.NO_TRANSPORT
                and not planned_stations_selectable()):
            return (
                f"{panel.title()} isn't playable from ForgePlayer yet. "
                "Your scene's channels for it are read and kept — there is "
                "no output to send them by."
            )
        _, word = _STATE_DOT.get(status.state, ("#6b7280", ""))
        return status.detail or word

    @staticmethod
    def _chip_style(ember: str) -> str:
        return (
            "QToolButton {"
            "  color: #cbd5e1; background: #171a24;"
            "  border: 1px solid #2a2f3d; border-radius: 6px; padding: 6px;"
            "  font-size: 11px;"
            "}"
            "QToolButton:hover { border-color: %(e)s; }"
            "QToolButton:checked {"
            "  border: 2px solid %(e)s; color: #ffffff; background: #1f2430;"
            "}"
        ) % {"e": ember}

    # ── Selection + refresh ──

    def _select(self, index: int) -> None:
        self._stack.setCurrentIndex(index)
        btn = self._group.button(index)
        if btn is not None and not btn.isChecked():
            btn.setChecked(True)
        self.refresh()

    def current_station_id(self) -> str:
        return STATION_ORDER[self._stack.currentIndex()]

    def refresh(self) -> None:
        """Re-read every panel's state. Cheap, and called whenever the scene
        or a device changes — a station's status has no stable value to cache,
        since every input to it lives outside the panel."""
        for station_id, panel in self._panels.items():
            panel.refresh()
            status = panel.status()
            chip = self._chips.get(station_id)
            if chip is not None:
                colour, _word = _STATE_DOT.get(
                    status.state, ("#6b7280", ""))
                chip.setToolTip(self._chip_tooltip(panel))
                chip.setStyleSheet(
                    self._chip_style(panel.ember())
                    + f"QToolButton {{ border-left: 3px solid {colour}; }}"
                )
        current = self._panels.get(self.current_station_id())
        if current is not None:
            status = current.status()
            _, word = _STATE_DOT.get(status.state, ("#6b7280", ""))
            # The detail is already a sentence; prefixing the state word made
            # it read "not in this scene — Ready — no video…". Use the word
            # only when a station has nothing more specific to say.
            self._status_line.setText(status.detail or word)
