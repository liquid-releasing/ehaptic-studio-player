# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""The station dimension: which DEVICE a channel set was rendered for.

A funscript used to be identified by its channel name alone, and that was
correct while a name named one file. FOC-Stim ended it: `estim3p`, `focstim`
and `focstim4p` all write `alpha`, `beta`, `volume`, `frequency`,
`pulse_frequency`, `pulse_rise_time` and the `-prostate` set — same names,
different content, different clamping. Read the name and ignore the folder and
the last one walked wins, silently, and it wins by alphabetical accident.

Measured cost before the fix (`project_forgeplayer_station_collapse`): a real
current FunscriptForge export's 39 funscripts read as 18 channels, and the
surviving `alpha`/`beta` were `focstim`'s — a station FunscriptForge marks
EXPERIMENTAL, clamping at rateLimit 0.65 against verified estim3p's 0.55 —
while estim3p contributed nothing and nothing on screen said so.
"""

from __future__ import annotations

from app.library.catalog import FunscriptSet, SceneCatalogEntry
from app.library.channels import (
    STATIONS,
    StationKind,
    is_estim_station,
    station_is_deliverable,
    station_display,
    station_from_folder,
    station_kind,
    station_sort_key,
)
from app.select_picker import _is_device_target


# ── Folder → station ─────────────────────────────────────────────────────────

def test_the_zip_layouts_lowercase_slugs_resolve():
    """`.forge` bundles nest channels under `stations/<id>/`."""
    for sid in STATIONS:
        assert station_from_folder(sid) == sid


def test_the_loose_trees_device_folders_resolve():
    """The loose `<stem>.output/` tree names the same stations by DEVICE
    (FunscriptForge's `cli.py::_STATION_FOLDER`). Supporting only the zip's
    spelling would leave every loose export collapsing."""
    assert station_from_folder("E-Stim") == "estim3p"
    assert station_from_folder("FOC-Stim") == "focstim"
    assert station_from_folder("FOC-Stim 4-phase") == "focstim4p"
    assert station_from_folder("MultiFunPlayer") == "tcode"
    assert station_from_folder("Bass Shaker") == "shaker"
    assert station_from_folder("OSSM") == "ossm"


def test_folder_matching_ignores_case_and_padding():
    assert station_from_folder("  foc-stim 4-PHASE  ") == "focstim4p"


def test_an_unrelated_folder_names_no_station():
    """`audio/`, `thumbnails/` and a user's own subfolder are not stations."""
    for name in ("audio", "thumbnails", "media", "My Edits", ""):
        assert station_from_folder(name) == ""


# ── Kinds and labels ─────────────────────────────────────────────────────────

def test_the_three_estim_stations_are_the_playable_ones():
    for sid in ("estim3p", "focstim", "focstim4p"):
        assert station_kind(sid) is StationKind.ESTIM
        assert is_estim_station(sid)


def test_per_toy_stations_are_not_stim_sources():
    """ForgePlayer synthesises e-stim audio; a Handy stroke file is not
    something the synth can play, so it must not be offered as one."""
    for sid in ("handy", "ossm", "lovense", "vacuglide", "shaker", "tcode"):
        assert not is_estim_station(sid)


def test_an_unknown_station_is_treated_as_playable():
    """A station this build has never heard of is far likelier to be a new
    e-stim station than a new toy. Hiding it would repeat the silent-discard
    bug in a new place, so the unknown case fails OPEN and stays visible."""
    assert is_estim_station("some_future_estim")
    assert station_kind("some_future_estim") is None
    # …and it is still nameable rather than blank.
    assert station_display("some_future_estim") == "some_future_estim"


def test_experimental_stations_say_so_in_their_label():
    """The label is the only place the user can learn that the clamping about
    to drive their rig is unverified."""
    assert station_display("estim3p") == "E-Stim · 3-phase"
    assert station_display("focstim4p") == "FOC-Stim · 4-phase (experimental)"
    assert "(experimental)" in station_display("focstim")


def test_the_experimental_flag_matches_funscriptforge():
    """Mirrors `forge/polish.py::STATIONS`. estim3p is the verified station
    restim consumes; both FOC-Stim stations carry "limits unverified"."""
    assert STATIONS["estim3p"].experimental is False
    assert STATIONS["focstim"].experimental is True
    assert STATIONS["focstim4p"].experimental is True


# ── Default-pick order ───────────────────────────────────────────────────────

def test_a_verified_estim_station_outranks_an_experimental_one():
    """This ordering IS the default pick. Getting it wrong is what made an
    experimental station drive the rig with nobody choosing it."""
    ordered = sorted(
        ["focstim4p", "shaker", "", "handy", "focstim", "tcode", "estim3p"],
        key=station_sort_key,
    )
    assert ordered == [
        "estim3p",      # verified e-stim — what restim consumes
        "focstim",      # experimental e-stim
        "focstim4p",
        "tcode",        # multi-axis: L0 duplicates motion.funscript
        "",             # a station-less set (plain scanned folder)
        "handy",        # per-toy renders the synth can't play
        "shaker",
    ]


def test_the_order_is_total_so_the_default_never_wobbles():
    """Equal keys would let dict order decide which station plays, which is
    exactly the accident being fixed."""
    keys = [station_sort_key(s) for s in list(STATIONS) + [""]]
    assert len(set(keys)) == len(keys)


# ── Set identity ─────────────────────────────────────────────────────────────

def _estim_set(station: str) -> FunscriptSet:
    return FunscriptSet(
        base_stem="Scene", station=station,
        channels={"alpha": f"/b/stations/{station}/Scene.alpha.funscript"},
    )


def test_three_stations_of_one_stem_are_three_identities():
    keys = {_estim_set(s).key for s in ("estim3p", "focstim", "focstim4p")}
    assert len(keys) == 3


def test_a_station_less_set_is_keyed_by_its_stem_alone():
    """Every funscript ForgePlayer played before stations existed. Those pins
    and pickers must keep resolving unchanged."""
    fset = FunscriptSet(base_stem="Scene", channels={"alpha": "/x/a.funscript"})
    assert fset.key == "Scene"
    assert fset.display_label == "Scene"
    assert fset.station_label == ""
    assert fset.is_experimental_station is False


def test_a_key_can_never_be_mistaken_for_a_path():
    """`:` is illegal in a Windows filename, so a key leaking into a path
    fails loudly instead of quietly opening the wrong file."""
    assert ":" in _estim_set("focstim").key


def test_the_display_label_names_the_station():
    assert _estim_set("estim3p").display_label == "Scene  —  E-Stim · 3-phase"
    assert _estim_set("focstim").is_experimental_station is True


# ── What the picker offers ───────────────────────────────────────────────────

def test_only_a_station_with_a_transport_is_offered():
    """A station is a channel set AND a transport. All three of these are
    e-stim sets the synth understands, but ForgePlayer owns exactly one
    transport — audio out a sound device — and FOC-Stim speaks serial. An
    offered-but-undeliverable station would not fail quietly; it would play
    its hotter-clamped channels out of the AUDIO dongle."""
    assert not _is_device_target(_estim_set("estim3p"))
    assert _is_device_target(_estim_set("focstim"))
    assert _is_device_target(_estim_set("focstim4p"))


def test_the_estim_kind_and_the_transport_are_separate_questions():
    """Keep the two axes apart. All three remain e-stim sets — that is what
    makes them candidates at all — and only the transport is missing, which
    is what the Stations tab will supply."""
    for sid in ("estim3p", "focstim", "focstim4p"):
        assert is_estim_station(sid)
    assert station_is_deliverable("estim3p")
    assert not station_is_deliverable("focstim")
    assert not station_is_deliverable("focstim4p")


def test_an_unknown_station_is_assumed_deliverable():
    """Same fail-open rule as `is_estim_station`: a dead picker row is a much
    cheaper mistake than silently dropping a station."""
    assert station_is_deliverable("some_future_estim")


def test_the_picker_hides_per_toy_stations():
    """Branch on the station's KIND, not on a name in the stem
    (`feedback_branch_on_capability_not_id`)."""
    for sid in ("handy", "lovense", "ossm", "vacuglide", "shaker"):
        fset = FunscriptSet(base_stem="Scene", station=sid,
                            main_path=f"/b/stations/{sid}/Scene.{sid}.funscript")
        assert _is_device_target(fset)


def test_the_picker_still_hides_a_pre_station_toy_render():
    """An older export baked the device word into the STEM
    (`Scene.handy.funscript`) with no station folder to read."""
    assert _is_device_target(FunscriptSet(base_stem="Scene.handy"))
    assert not _is_device_target(FunscriptSet(base_stem="Scene"))


def test_a_scene_asks_only_when_there_is_a_real_choice():
    """One answer is not a question. With a single transport wired, a bundle
    carrying estim3p + FOC-Stim has exactly one playable set, so activation
    must not raise a modal with one radio button in it. The moment a second
    transport lands this flips back by itself."""
    entry = SceneCatalogEntry(
        folder_path="/b", name="Scene",
        funscript_sets=[_estim_set("estim3p"), _estim_set("focstim")],
    )
    assert entry.needs_funscript_set_choice is False


def test_two_playable_sets_still_ask():
    """The Magik case: station-less edit-variants, both on the audio path.
    Narrowing to deliverable sets must not swallow the question it was
    written to ask."""
    entry = SceneCatalogEntry(
        folder_path="/m", name="Magik",
        funscript_sets=[
            FunscriptSet(base_stem="Magik", channels={"alpha": "/m/a.funscript"}),
            FunscriptSet(base_stem="Magik [E-Stim Edit]",
                         channels={"alpha": "/m/b.funscript"}),
        ],
    )
    assert entry.needs_funscript_set_choice is True
    assert entry.is_ambiguous is True
