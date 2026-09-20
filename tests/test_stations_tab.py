# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""The Stations tab: destinations, their state, and the move out of Setup.

A station here is an OUTPUT DESTINATION — somewhere part of a scene goes and
the transport it goes by — which is the same taxonomy FunscriptForge clamps
for, read from the other end of the pipe. Video is one of them: it consumes
part of the scene and has a transport (a screen and a sound device), it just
isn't in a bundle's `stations/` folder.

Two properties are load-bearing and both are asserted here:

1. **Panels are movable modules.** A panel talks to a `StationHost` and to
   nothing else, so the same panels can later be re-hosted one-per-tab by
   writing a different container. The fake host below IS that test: if a panel
   ever reaches for `ControlWindow`, it stops working here.
2. **One control, one home.** While Stations and Setup are both live, no
   setting may have a widget on each — that is two sources of truth and a
   guaranteed divergence (`feedback_forgeplayer_reporting_must_match_actual`).
"""

from __future__ import annotations

import sys

import pytest
from PySide6.QtWidgets import QComboBox, QGroupBox, QHBoxLayout, QLabel

from app.library.catalog import FunscriptSet, SceneCatalogEntry, VideoVariant
from app.stations.base import StationHost, StationPanel, StationState
from app.stations.estim import EstimStationPanel
from app.stations.pending import PendingStationPanel
from app.stations.tab import (
    STATION_ORDER, StationsTab, planned_stations_selectable,
)
from app.stations.video import VideoStationPanel


class FakeHost:
    """Everything a panel is allowed to assume, and nothing more.

    Hand-written rather than a mock so the protocol stays small: anything a
    panel needs has to be added here deliberately.
    """

    def __init__(self, *, scene=None, ports=None, boxes=True):
        self._scene = scene
        self._combos = {
            role: self._combo(ports.get(role) if ports else None)
            for role in ("scene", "scene2", "haptic1", "haptic2")
        }
        self._boxes = (
            {"synth": QGroupBox("Audio synthesis"),
             "content_preference": QGroupBox("Content preference")}
            if boxes else {}
        )
        self.rows_built: list[str] = []

    @staticmethod
    def _combo(device):
        c = QComboBox()
        c.addItem("— not set —", "")
        if device:
            c.addItem(device, device)
            c.setCurrentIndex(1)
        return c

    # ── StationHost ──
    def station_prefs(self):
        return self

    def station_take_box(self, key):
        return self._boxes.get(key)

    def station_audio_combo(self, role):
        return self._combos.get(role)

    def station_audio_row(self, label, combo, help_text, *, is_haptic):
        self.rows_built.append(label)
        row = QHBoxLayout()
        row.addWidget(QLabel(label))
        row.addWidget(combo)
        return row

    def station_scene_loaded(self):
        return self._scene is not None

    def station_scene_has(self, station_id):
        if self._scene is None:
            return False
        if station_id == "video":
            return bool(self._scene.videos)
        return any(f.station == station_id for f in self._scene.funscript_sets)


def _scene(*stations, video=True):
    return SceneCatalogEntry(
        folder_path="/b", name="Scene",
        videos=[VideoVariant(path="/b/Scene.mp4")] if video else [],
        funscript_sets=[
            FunscriptSet(base_stem="Scene", station=s,
                         channels={"alpha": f"/b/stations/{s}/Scene.alpha.funscript"})
            for s in stations
        ],
    )


# ── The host contract ────────────────────────────────────────────────────────

def test_the_fake_host_satisfies_the_protocol(qapp):
    """If this fails, the protocol grew a method and the panels quietly
    started depending on something a different container might not provide.

    Takes `qapp` because the host builds real combos, and constructing a Qt
    widget with no QApplication does not raise — it takes the interpreter
    down."""
    assert isinstance(FakeHost(), StationHost)


def test_a_panel_needs_only_its_host(qapp):
    """The movable-module property, asserted directly: built against a host
    that is not a ControlWindow and knows nothing about Qt tabs."""
    host = FakeHost(ports={"haptic1": "dongle"})
    panel = EstimStationPanel(host)
    assert isinstance(panel, StationPanel)
    assert panel.status().state is StationState.NO_DATA  # no scene loaded


# ── Station state ────────────────────────────────────────────────────────────

def test_an_unset_output_asks_for_the_thing_it_needs(qapp):
    panel = EstimStationPanel(FakeHost())
    status = panel.status()
    assert status.state is StationState.NOT_CONFIGURED
    assert "electrode" in status.detail


def test_no_scene_and_no_data_are_different_sentences(qapp):
    """They send the user to two different places. Collapsing them has them
    hunting a fault that isn't there (`feedback_user_actionable_errors`)."""
    nothing_loaded = EstimStationPanel(
        FakeHost(ports={"haptic1": "dongle"})).status()
    wrong_scene = EstimStationPanel(
        FakeHost(ports={"haptic1": "dongle"}, scene=_scene())).status()

    assert nothing_loaded.state is wrong_scene.state is StationState.NO_DATA
    assert nothing_loaded.detail != wrong_scene.detail
    assert "Load a scene" in nothing_loaded.detail
    assert "no e-stim channels" in wrong_scene.detail


def test_a_configured_station_with_matching_data_is_ready(qapp):
    panel = EstimStationPanel(
        FakeHost(ports={"haptic1": "dongle"}, scene=_scene("estim3p")))
    assert panel.status().is_live


def test_a_station_with_no_transport_says_so_rather_than_offering_settings(qapp):
    """FOC-Stim's channels are read and kept; there is simply no serial
    output to send them by. The panel must not imply the user forgot
    something."""
    panel = PendingStationPanel(FakeHost(scene=_scene("focstim")), "focstim")
    status = panel.status()
    assert status.state is StationState.NO_TRANSPORT
    assert "No output" in status.detail


def test_a_pending_station_still_reports_what_the_scene_carries(qapp):
    """The half of "can it play?" that IS answerable today — and the half
    that tells a user their forge output was not thrown away."""
    has = PendingStationPanel(FakeHost(scene=_scene("focstim")), "focstim")
    hasnt = PendingStationPanel(FakeHost(scene=_scene("estim3p")), "focstim")
    assert "carries" in has._scene_text()
    assert "nothing" in hasnt._scene_text()


def test_video_is_a_station_like_any_other(qapp):
    panel = VideoStationPanel(
        FakeHost(ports={"scene": "speakers"}, scene=_scene()))
    assert panel.status().is_live
    assert panel.title() == "Video"


# ── The row ──────────────────────────────────────────────────────────────────

@pytest.fixture
def tab(qapp):
    host = FakeHost(
        ports={"haptic1": "dongle", "scene": "speakers"},
        scene=_scene("estim3p", "focstim", "focstim4p"),
    )
    return StationsTab(host), host


def test_video_shares_the_row_with_the_rigs(tab):
    """A deliberate divergence from FunscriptForge's nine: ForgePlayer plays
    the whole scene, so its destinations include the screen."""
    widget, _ = tab
    assert STATION_ORDER[0] == "video"
    assert "video" in widget._chips


def test_one_chip_per_device_not_per_spelling(tab):
    """`osr2` and `sr6` are spellings of `tcode`. Three chips for one device
    would be three ways to ask the same question."""
    assert "tcode" in STATION_ORDER
    assert "osr2" not in STATION_ORDER
    assert "sr6" not in STATION_ORDER


def test_every_station_in_the_row_has_a_panel(tab):
    widget, _ = tab
    assert set(widget._panels) == set(STATION_ORDER)
    assert widget._stack.count() == len(STATION_ORDER)


def test_undeliverable_stations_stay_visible(tab):
    """Hiding them would read as "FunscriptForge made something ForgePlayer
    threw away" — the exact impression the collapse bug left."""
    widget, _ = tab
    for sid in ("focstim", "focstim4p", "handy", "shaker"):
        assert sid in widget._chips
        assert widget._panels[sid].status().state is StationState.NO_TRANSPORT


def test_selecting_a_chip_shows_that_station(tab):
    widget, _ = tab
    index = STATION_ORDER.index("estim3p")
    widget._select(index)
    assert widget.current_station_id() == "estim3p"
    assert widget._chips["estim3p"].isChecked()


def test_the_footer_reads_as_one_sentence(tab):
    """It used to prefix the state word onto a sentence that already said it:
    "not in this scene — Ready — no video…"."""
    widget, _ = tab
    widget._select(STATION_ORDER.index("estim3p"))
    assert widget._status_line.text() == "Ready to play this scene."


def test_the_row_tracks_a_scene_change(tab):
    """A station's readiness has no stable value to cache — every input to it
    lives outside the panel."""
    widget, host = tab
    assert widget._panels["estim3p"].status().is_live
    host._scene = _scene()  # same scene, no e-stim channels any more
    widget.refresh()
    status = widget._panels["estim3p"].status()
    assert not status.is_live
    assert "no e-stim channels" in status.detail


# ── The migration invariant ──────────────────────────────────────────────────

def test_a_panel_reuses_the_hosts_widgets_rather_than_building_its_own(qapp):
    """THE thing that makes this step a pure UI move. The window's handlers —
    device exclusions, the refresh-devices rebuild, save-on-change — are wired
    to these exact objects, so re-parenting them cannot change routing, while
    rebuilding them would silently create a second source of truth."""
    host = FakeHost(ports={"haptic1": "dongle", "haptic2": "second"})
    panel = EstimStationPanel(host)

    for role in ("haptic1", "haptic2"):
        combo = host.station_audio_combo(role)
        assert panel.isAncestorOf(combo), f"{role} combo was not re-parented"
    # …and it used the host's standard row, so it looks like every other one.
    assert host.rows_built == ["Main electrodes", "Prostate side-chain"]


def test_the_moved_preference_boxes_are_taken_not_rebuilt(qapp):
    host = FakeHost(ports={"haptic1": "dongle"})
    panel = EstimStationPanel(host)
    for key in ("synth", "content_preference"):
        assert panel.isAncestorOf(host.station_take_box(key))


def test_a_panel_copes_with_a_host_that_offers_nothing(qapp):
    """A different container may not provide every widget. A panel must
    degrade rather than crash — that is what makes it re-hostable."""
    host = FakeHost(boxes=False)
    host._combos = {}
    panel = EstimStationPanel(host)
    assert panel.status().state is StationState.NOT_CONFIGURED


# ── What a shipped build offers ──────────────────────────────────────────────
#
# "In our shipping version, we should either hide or disable the buttons for
# the planned features." Disable, not hide — and the distinction is the whole
# argument (see `planned_stations_selectable`).

def test_planned_stations_are_selectable_from_source(tab):
    """Running from source is where the work on them happens."""
    widget, _ = tab
    assert planned_stations_selectable()
    assert widget._chips["focstim"].isEnabled()


def test_a_shipped_build_disables_a_station_it_cannot_play(qapp, monkeypatch):
    """A button for a feature that doesn't exist reads as a fault the user
    should be able to fix. Disabled says otherwise."""
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.delenv("FORGEPLAYER_SHOW_PLANNED", raising=False)
    assert not planned_stations_selectable()

    widget = StationsTab(FakeHost(ports={"haptic1": "dongle"}))
    assert not widget._chips["focstim"].isEnabled()
    assert not widget._chips["handy"].isEnabled()
    # The ones it CAN play stay live.
    assert widget._chips["estim3p"].isEnabled()
    assert widget._chips["video"].isEnabled()


def test_a_shipped_build_still_shows_every_station(qapp, monkeypatch):
    """Hidden would read as "FunscriptForge made something ForgePlayer threw
    away" — the exact impression the collapse bug left. The chip stays, and
    its tooltip says the channels are read and kept."""
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.delenv("FORGEPLAYER_SHOW_PLANNED", raising=False)

    widget = StationsTab(FakeHost(ports={"haptic1": "dongle"}))
    assert set(widget._chips) == set(STATION_ORDER)
    tip = widget._chips["focstim"].toolTip()
    assert "read and kept" in tip


def test_a_shipped_build_opens_on_a_station_it_can_play(qapp, monkeypatch):
    """Landing on a disabled page would be a dead end on first open."""
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.delenv("FORGEPLAYER_SHOW_PLANNED", raising=False)

    widget = StationsTab(FakeHost(ports={"haptic1": "dongle"}))
    assert widget._chips[widget.current_station_id()].isEnabled()


def test_the_override_opens_them_in_a_frozen_build(qapp, monkeypatch):
    """For dogfooding a real build before a transport ships."""
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setenv("FORGEPLAYER_SHOW_PLANNED", "1")
    assert planned_stations_selectable()
