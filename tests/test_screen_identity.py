# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""A monitor's position in Qt's screen list is not its identity.

Two bugs reported 2026-09-20, one root cause:

  * "after changing the settings where the video is chosen, it does not always
    update the displays when the user clicks Launch"
  * "occasionally the crop fails on wide screens — instead it shows a full
    screen severely letterboxed. It seems to do this on reboot of a new
    display driver."

Setup stored both settings as POSITIONS in `QGuiApplication.screens()`. A
display-driver restart, a sleep/wake or unplugging one monitor renumbers
everything after it, so the ultrawide's Crop tick ended up naming a different
screen — `fill_screen_indices` no longer contained the ultrawide's new index,
mpv opened with panscan=0, and the result is a full-screen letterbox. The
playback list moved the same way, which is the wrong-display half.

`app.screens` keys each monitor by what it reports about ITSELF (EDID model +
serial), and Preferences resolves those keys to today's positions on every
read. Same lesson as the FOC-Stim boxes and their COM ports.

Screens here are duck-typed — no display needed, so this runs on any CI host.
"""

from __future__ import annotations

from app.preferences import Preferences
from app.screens import (
    describe, indices_for_keys, keys_for_indices, screen_key, screen_keys,
)


class _Geo:
    def __init__(self, w: int, h: int):
        self._w, self._h = w, h

    def width(self) -> int:
        return self._w

    def height(self) -> int:
        return self._h


class _Screen:
    """Stands in for QScreen — same four accessors, same Qt spelling."""

    def __init__(self, name="", model="", serial="", w=1920, h=1080):
        self._name, self._model, self._serial = name, model, serial
        self._geo = _Geo(w, h)

    def name(self) -> str:
        return self._name

    def model(self) -> str:
        return self._model

    def serialNumber(self) -> str:  # noqa: N802 — Qt's spelling
        return self._serial

    def geometry(self):
        return self._geo

    def devicePixelRatio(self) -> float:  # noqa: N802 — Qt's spelling
        """Not part of the identity, but the Setup rows label themselves with
        the physical resolution, which is logical pixels x this."""
        return 1.0


# The user's actual rig, as Qt reports it (measured 2026-09-20).
def _laptop():
    return _Screen(name="ATNA40CU05-0 ", model="ATNA40CU05-0 ", w=1440, h=900)


def _ultrawide():
    return _Screen(
        name="Odyssey G95NC", model="Odyssey G95NC",
        serial="HNTY301593", w=5120, h=1440,
    )


# ── Keys ─────────────────────────────────────────────────────────────────────

def test_a_monitor_with_edid_gets_a_real_identity():
    assert screen_key(_ultrawide()) == "edid:Odyssey G95NC|HNTY301593"


def test_a_monitor_with_no_serial_still_gets_a_stable_key():
    """The laptop panel reports a model but no serial. Model alone is stable
    across reboots, which is all this needs to be."""
    assert screen_key(_laptop()) == "model:ATNA40CU05-0"


def test_padding_is_stripped_from_edid_strings():
    """Windows hands these back space- and NUL-padded; a trailing NUL renders
    as a box glyph anywhere the key is shown."""
    padded = _Screen(name="X", model="Odyssey G95NC ", serial="HNTY301593\x00")
    assert screen_key(padded) == "edid:Odyssey G95NC|HNTY301593"


def test_a_monitor_reporting_nothing_falls_back_to_name_and_size():
    bare = _Screen(name="\\\\.\\DISPLAY1", w=2560, h=1080)
    assert screen_key(bare) == "name:\\\\.\\DISPLAY1|2560x1080"


def test_two_identical_panels_do_not_share_one_key():
    """Two of the same monitor with no serial would otherwise map both Setup
    rows onto one screen — worse than the index problem, because it would be
    silent even when nothing had changed."""
    keys = screen_keys([_laptop(), _laptop()])
    assert len(set(keys)) == 2


def test_describe_is_readable_for_a_log():
    assert describe(_ultrawide()) == "Odyssey G95NC [edid:Odyssey G95NC|HNTY301593]"


# ── Resolution across a topology change ──────────────────────────────────────

def test_settings_follow_the_monitor_when_the_list_is_reordered():
    """THE regression. A driver restart brings the ultrawide up first."""
    before = [_laptop(), _ultrawide()]
    saved = keys_for_indices([1], before)        # user ticked the ultrawide

    after = [_ultrawide(), _laptop()]            # driver came back reordered
    assert indices_for_keys(saved, after) == [0]


def test_an_unplugged_monitor_drops_out_rather_than_aiming_at_a_stranger():
    """Keeping the index would put video (or a crop) on whichever screen
    inherited it — which is the bug, not a graceful degradation."""
    saved = keys_for_indices([1], [_laptop(), _ultrawide()])
    assert indices_for_keys(saved, [_laptop()]) == []


def test_the_first_checked_monitor_stays_first_across_a_reorder():
    """Slot 0 takes the first entry, mirrors the rest — so the ORDER of the
    resolved list decides which monitor is the primary video target."""
    before = [_laptop(), _ultrawide()]
    saved = keys_for_indices([1, 0], before)     # ultrawide first
    after = [_ultrawide(), _laptop()]
    assert indices_for_keys(saved, after) == [0, 1]


# ── Preferences ──────────────────────────────────────────────────────────────

def test_crop_survives_a_driver_restart():
    """Told as the reported symptom: Crop on the ultrawide, screens renumber,
    Crop must still be on the ultrawide."""
    prefs = Preferences()
    before = [_laptop(), _ultrawide()]
    prefs.set_fill_screens([1], before)

    after = [_ultrawide(), _laptop()]
    assert prefs.resolve_fill_screens(after) == [0]


def test_video_still_launches_on_the_monitor_the_user_picked():
    prefs = Preferences()
    before = [_laptop(), _ultrawide()]
    prefs.set_playback_screens([1], before)

    after = [_ultrawide(), _laptop()]
    assert prefs.resolve_playback_screens(after) == [0]


def test_old_prefs_files_are_migrated_once():
    """Everything saved before this existed is index-based. It is reinterpreted
    against whatever is attached at migration time — the only reading of an old
    index that can be made honestly."""
    prefs = Preferences(playback_screen_indices=[1], fill_screen_indices=[1])
    screens = [_laptop(), _ultrawide()]

    assert prefs.migrate_screen_keys(screens) is True
    assert prefs.playback_screen_keys == ["edid:Odyssey G95NC|HNTY301593"]
    assert prefs.fill_screen_keys == ["edid:Odyssey G95NC|HNTY301593"]

    # Once only — re-running against a different topology would re-anchor the
    # settings every launch, which is the failure it exists to end.
    assert prefs.migrate_screen_keys([_laptop()]) is False
    assert prefs.playback_screen_keys == ["edid:Odyssey G95NC|HNTY301593"]


def test_an_unmigrated_prefs_file_still_resolves_by_index():
    """Nothing may stop working between load and migration."""
    prefs = Preferences(playback_screen_indices=[1], fill_screen_indices=[0])
    screens = [_laptop(), _ultrawide()]

    assert prefs.resolve_playback_screens(screens) == [1]
    assert prefs.resolve_fill_screens(screens) == [0]


def test_index_fallback_clamps_to_what_is_attached():
    prefs = Preferences(playback_screen_indices=[0, 1, 5])
    assert prefs.resolve_playback_screens([_laptop()]) == [0]


def test_clearing_every_box_still_means_any_screen():
    """An empty playback list has always meant 'any screen is fair game'. The
    migration flag is what keeps that distinguishable from 'not migrated'."""
    prefs = Preferences()
    prefs.set_playback_screens([], [_laptop(), _ultrawide()])

    assert prefs.playback_screen_keys == []
    assert prefs.screen_keys_migrated is True
    assert prefs.migrate_screen_keys([_laptop()]) is False
    assert prefs.resolve_playback_screens([_laptop(), _ultrawide()]) == []


def test_keys_round_trip_through_a_saved_preferences_file():
    """The identities have to actually reach disk — the whole fix is that they
    outlive the session that recorded them."""
    prefs = Preferences()
    prefs.set_fill_screens([1], [_laptop(), _ultrawide()])
    prefs.save()

    reloaded = Preferences.load()
    assert reloaded.fill_screen_keys == ["edid:Odyssey G95NC|HNTY301593"]
    assert reloaded.screen_keys_migrated is True
    assert reloaded.resolve_fill_screens([_ultrawide(), _laptop()]) == [0]
