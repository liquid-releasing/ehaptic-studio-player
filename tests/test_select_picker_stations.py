# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""What the picker offers for a bundle that carries several device stations.

A station is TWO things: a channel set with device-specific clamping, and a
transport to real hardware. ForgePlayer owns exactly one transport — synthesise
the channels to audio and send them out a sound device — so of the nine
stations a current `.forge` ships, only `estim3p` can actually leave the
machine. `focstim` and `focstim4p` speak serial (FunscriptForge:
"FOC-Stim speaks its own protocol and reads the channel funscripts directly").

That is why they are not offered. Offering them would not fail quietly — it
would route their hotter-clamped channels (rateLimit 0.65 against estim3p's
0.55) out of the AUDIO dongle, promising hardware this app cannot reach
(`feedback_forgeplayer_reporting_must_match_actual`). They are not lost: they
are what the Stations tab is being built to configure, and every test here
reopens by itself the moment a second transport lands.

Before the station fix these three overwrote each other into one set and the
experimental one won by alphabetical order, with no picker and nothing on
screen (`project_forgeplayer_station_collapse`).
"""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QLabel, QRadioButton

from app.library import channels as channels_mod
from app.library.catalog import FunscriptSet, SceneCatalogEntry, VideoVariant
from app.select_picker import SelectionChoices, SelectPicker


def _station_set(station: str, *, channels=("alpha", "beta", "volume")) -> FunscriptSet:
    return FunscriptSet(
        base_stem="Scene",
        station=station,
        main_path="/b/motion.funscript",
        channels={c: f"/b/stations/{station}/Scene.{c}.funscript" for c in channels},
    )


def _bundle_entry(*stations: str) -> SceneCatalogEntry:
    """A bundle-backed scene as `_resolve_bundle_backed` hands it over."""
    return SceneCatalogEntry(
        folder_path="/b",
        name="Scene",
        videos=[VideoVariant(path="/b/Scene.mp4")],
        funscript_sets=[_station_set(s) for s in stations],
        bundle_path="/b/Scene.forge",
    )


def _radio_labels(picker: SelectPicker) -> list[str]:
    group = picker._funscript_group
    return [] if group is None else [b.text() for b in group.buttons()]


def _checked(picker: SelectPicker) -> QRadioButton:
    return picker._funscript_group.checkedButton()


def _grant_transport(monkeypatch, station: str) -> None:
    """Pretend ForgePlayer has wired this station's output.

    `StationInfo` is frozen because the station vocabulary is a constant, not
    state, so this swaps the whole entry rather than poking a field. It is how
    every "once FOC-Stim is playable" test below stays honest about the fact
    that it is describing the future, not today.
    """
    import dataclasses
    monkeypatch.setitem(
        channels_mod.STATIONS, station,
        dataclasses.replace(channels_mod.STATIONS[station], audio_driven=True),
    )


@pytest.fixture
def entry():
    return _bundle_entry("estim3p", "focstim", "focstim4p")


# ── What a real bundle offers today ──────────────────────────────────────────

def test_only_the_deliverable_station_is_offered(qapp, entry):
    """Three e-stim sets in the bundle, one transport in the app."""
    playable = [f for f in entry.funscript_sets if f.is_stim_playable]
    assert [f.station for f in playable] == ["estim3p"]


def test_one_answer_is_not_a_question(qapp, entry):
    """No modal with a single radio button on every activation. The group is
    skipped, and `is_ambiguous` doesn't fire on the set dimension at all."""
    assert entry.needs_funscript_set_choice is False
    picker = SelectPicker(entry)
    assert picker._funscript_group is None


def test_the_deliverable_station_is_what_plays(qapp, entry):
    """Not merely "something sensible" — the VERIFIED, audio-driven station
    restim consumes, never one of the experimental FOC-Stim sets."""
    picker = SelectPicker(entry)
    chosen = picker.choices().funscript_set
    assert chosen.station == "estim3p"
    assert chosen.is_experimental_station is False


def test_the_summary_names_the_station_that_will_play(qapp, entry):
    """The always-on "what will play" summary answers the dogfood report "the
    UI doesn't say which one it picked" — which the station made true again."""
    picker = SelectPicker(entry)  # held: Qt deletes the labels with the dialog
    summary = "\n".join(w.text() for w in picker.findChildren(QLabel))
    assert "E-Stim · 3-phase" in summary


def test_a_per_toy_station_is_not_offered_as_a_stim_source(qapp):
    """A Handy stroke file is not something the stim synth can play."""
    entry = _bundle_entry("estim3p")
    entry.funscript_sets.append(
        FunscriptSet(base_stem="Scene", station="handy",
                     main_path="/b/stations/handy/Scene.handy.funscript")
    )
    picker = SelectPicker(entry)
    assert picker._funscript_group is None
    assert picker.choices().funscript_set.station == "estim3p"


# ── Edit-variants still ask, because both sides are playable ─────────────────

def test_station_less_edit_variants_still_ask(qapp):
    """The Magik case — two sets from a plain folder, no station, both on the
    audio path. Narrowing to deliverable sets must not swallow this."""
    entry = SceneCatalogEntry(
        folder_path="/m", name="Magik",
        videos=[VideoVariant(path="/m/Magik.mp4")],
        funscript_sets=[
            FunscriptSet(base_stem="Magik", channels={"alpha": "/m/a.funscript"}),
            FunscriptSet(base_stem="Magik [E-Stim Edit]",
                         channels={"alpha": "/m/b.funscript"}),
        ],
    )
    assert entry.needs_funscript_set_choice is True
    assert len(_radio_labels(SelectPicker(entry))) == 2


# ── The moment a second transport lands ──────────────────────────────────────

def test_a_second_transport_reopens_the_choice(qapp, entry, monkeypatch):
    """The whole point of Phase 0 being a narrowing and not a deletion: wire
    FOC-Stim's serial output and the question comes back by itself, with no
    change to the picker."""
    _grant_transport(monkeypatch, "focstim")
    assert entry.needs_funscript_set_choice is True
    labels = "\n".join(_radio_labels(SelectPicker(entry)))
    assert "E-Stim · 3-phase" in labels
    assert "FOC-Stim · direct current control" in labels
    assert "4-phase" not in labels  # still no transport for that one


def test_a_deliverable_experimental_station_is_flagged(qapp, entry, monkeypatch):
    """The one thing a user cannot discover any other way: this station's
    limits are unverified and it clamps hotter than the verified set. The
    flagging has to already work when FOC-Stim becomes playable."""
    _grant_transport(monkeypatch, "focstim")
    picker = SelectPicker(entry)
    flagged = [b for b in picker._funscript_group.buttons()
               if "(experimental)" in b.text()]
    assert len(flagged) == 1
    assert "unverified" in flagged[0].toolTip()


def test_the_verified_station_is_preselected_over_an_experimental_one(
        qapp, entry, monkeypatch):
    """A default is unavoidable — the radio has to start somewhere."""
    _grant_transport(monkeypatch, "focstim")
    picker = SelectPicker(entry)
    assert "E-Stim · 3-phase" in _checked(picker).text()
    assert picker.choices().funscript_set.station == "estim3p"


def test_choosing_a_station_returns_that_station(qapp, entry, monkeypatch):
    _grant_transport(monkeypatch, "focstim")
    picker = SelectPicker(entry)
    for b in picker._funscript_group.buttons():
        if "direct current control" in b.text():
            b.setChecked(True)
            break
    assert picker.choices().funscript_set.station == "focstim"


def test_an_existing_pick_is_preselected_by_station(qapp, entry, monkeypatch):
    """"Change picks" reopens on what is currently playing. Preselecting by
    stem alone matched all three sets and re-checked whichever came first."""
    _grant_transport(monkeypatch, "focstim")
    picked = next(f for f in entry.funscript_sets if f.station == "focstim")
    picker = SelectPicker(entry, preselect=SelectionChoices(funscript_set=picked))
    assert "direct current control" in _checked(picker).text()
    assert picker.choices().funscript_set.station == "focstim"
