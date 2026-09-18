# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""The picker has to ASK which station plays, and say which one it is.

A `.forge` bundle carries the same channel names once per device station.
`estim3p` is the verified set restim consumes (rate-of-change capped at 0.55);
`focstim` and `focstim4p` clamp hotter at 0.65 and FunscriptForge marks them
experimental with their device limits unverified. Only the user knows which rig
is plugged in, and the difference is FELT, not seen — so the station cannot be
picked silently, and every option has to name itself.

Before the fix the three stations overwrote each other into one set and the
experimental one won by alphabetical order, with no picker and nothing on
screen (`project_forgeplayer_station_collapse`).
"""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QRadioButton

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
    assert group is not None, "no stim-set group was built"
    return [b.text() for b in group.buttons()]


def _checked(picker: SelectPicker) -> QRadioButton:
    return picker._funscript_group.checkedButton()


@pytest.fixture
def entry():
    return _bundle_entry("estim3p", "focstim", "focstim4p")


def test_a_multi_station_bundle_opens_the_picker(entry):
    """`is_ambiguous` is what makes activation stop and ask."""
    assert entry.is_ambiguous


def test_every_station_is_offered(qapp, entry):
    picker = SelectPicker(entry)
    assert len(_radio_labels(picker)) == 3


def test_each_option_names_its_station(qapp, entry):
    joined = "\n".join(_radio_labels(SelectPicker(entry)))
    assert "E-Stim · 3-phase" in joined
    assert "FOC-Stim · direct current control" in joined
    assert "FOC-Stim · 4-phase" in joined


def test_the_experimental_stations_are_flagged(qapp, entry):
    """The one thing the user cannot discover any other way: this station's
    device limits are unverified and it clamps hotter than the verified set."""
    picker = SelectPicker(entry)
    flagged = [b.text() for b in picker._funscript_group.buttons()
               if "(experimental)" in b.text()]
    assert len(flagged) == 2
    for b in picker._funscript_group.buttons():
        if "(experimental)" in b.text():
            assert "unverified" in b.toolTip()


def test_the_verified_station_is_preselected(qapp, entry):
    """A default is unavoidable — the radio has to start somewhere. It must be
    the station restim consumes, never an experimental one."""
    picker = SelectPicker(entry)
    assert "E-Stim · 3-phase" in _checked(picker).text()
    assert picker.choices().funscript_set.station == "estim3p"


def test_choosing_a_station_returns_that_station(qapp, entry):
    picker = SelectPicker(entry)
    for i, b in enumerate(picker._funscript_group.buttons()):
        if "4-phase" in b.text():
            b.setChecked(True)
            break
    assert picker.choices().funscript_set.station == "focstim4p"


def test_an_existing_pick_is_preselected_by_station(qapp, entry):
    """"Change picks" reopens on what is currently playing. Preselecting by
    stem alone matched all three sets and re-checked whichever came first."""
    picked = next(f for f in entry.funscript_sets if f.station == "focstim")
    picker = SelectPicker(entry, preselect=SelectionChoices(funscript_set=picked))
    assert "direct current control" in _checked(picker).text()
    assert picker.choices().funscript_set.station == "focstim"


def test_the_summary_row_names_the_station_that_will_play(qapp, entry):
    """The always-on "what will play" summary answers the dogfood report "the
    UI doesn't say which one it picked" — which the station made true again."""
    from PySide6.QtWidgets import QLabel
    picker = SelectPicker(entry)
    summary = "\n".join(w.text() for w in picker.findChildren(QLabel))
    assert "E-Stim · 3-phase" in summary


def test_a_per_toy_station_is_not_offered_as_a_stim_source(qapp):
    """A Handy stroke file is not something the stim synth can play. Offering
    it as a stim source would be a dead pick."""
    entry = _bundle_entry("estim3p")
    entry.funscript_sets.append(
        FunscriptSet(base_stem="Scene", station="handy",
                     main_path="/b/stations/handy/Scene.handy.funscript")
    )
    picker = SelectPicker(entry)
    # Two sets, but only one is a stim source — so there is nothing to choose
    # and the group is skipped entirely.
    assert picker._funscript_group is None
    assert picker.choices().funscript_set.station == "estim3p"


def test_a_single_station_bundle_asks_nothing(qapp):
    """Don't manufacture a question. One station is not a choice."""
    entry = _bundle_entry("estim3p")
    picker = SelectPicker(entry)
    assert picker._funscript_group is None
    assert picker.choices().funscript_set.station == "estim3p"
