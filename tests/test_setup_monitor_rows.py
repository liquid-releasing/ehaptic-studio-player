# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""Setup's per-monitor rows must describe the monitors that are attached NOW.

They used to be built exactly once, in `__init__`, from the screen list as it
was at startup. Nothing watched for a change, so after a display-driver
restart, a sleep/wake or a monitor being unplugged the rows on screen
described a topology that no longer existed — and every tick in them named a
position that had since moved. That is the UI half of the two bugs reported
2026-09-20 (video on the wrong display; an ultrawide opening full-screen
letterboxed); `tests/test_screen_identity.py` covers the storage half.

These call the rebuild directly rather than unplugging a real monitor. What is
worth protecting is app-specific: that the rebuild restores ticks by IDENTITY,
and that it does not write the user's configuration back to disk while it does
so. Qt's own screenAdded/screenRemoved delivery is Qt's business.

IMPORTANT: never call .close() on a ControlWindow built in a test — see the
note at the top of test_control_window.py. closeEvent ends in os._exit(0).
"""

from __future__ import annotations

import pytest

try:
    from app.control_window import ControlWindow
except OSError as exc:  # pragma: no cover — runner without libmpv
    pytest.skip(f"libmpv unavailable: {exc}", allow_module_level=True)

from tests.test_screen_identity import _laptop, _ultrawide


@pytest.fixture
def win(qapp):
    return ControlWindow()


def _row_labels(w):
    return [cb.text() for cb in w._setup_playback_checkboxes]


def _checked(boxes):
    return [i for i, cb in enumerate(boxes) if cb.isChecked()]


def test_rows_are_rebuilt_for_the_monitors_attached_now(win):
    win._screens = [_laptop(), _ultrawide()]
    win._rebuild_monitor_rows()
    assert len(win._setup_playback_checkboxes) == 2

    win._screens = [_laptop()]           # the ultrawide was unplugged
    win._rebuild_monitor_rows()

    assert len(win._setup_playback_checkboxes) == 1
    assert "ATNA40CU05-0" in _row_labels(win)[0]


def test_ticks_follow_the_monitor_across_a_reorder(win):
    """THE regression, at the UI. Crop is on the ultrawide; a driver restart
    brings it up first; the Crop box must move with it."""
    before = [_laptop(), _ultrawide()]
    win._screens = before
    win._prefs.set_fill_screens([1], before)
    win._prefs.set_playback_screens([1], before)
    win._rebuild_monitor_rows()
    assert _checked(win._setup_fill_checkboxes) == [1]

    win._screens = [_ultrawide(), _laptop()]
    win._rebuild_monitor_rows()

    assert _checked(win._setup_fill_checkboxes) == [0]
    assert _checked(win._setup_playback_checkboxes) == [0]


def test_a_rebuild_does_not_rewrite_the_users_configuration(win):
    """`setChecked` fires `toggled`, and the handler writes the whole column
    back to prefs. A rebuild while one monitor was briefly missing would save
    the configuration MINUS that monitor — turning a transient driver restart
    into permanent data loss."""
    both = [_laptop(), _ultrawide()]
    win._screens = both
    win._prefs.set_playback_screens([1], both)
    saved = list(win._prefs.playback_screen_keys)

    win._screens = [_laptop()]           # ultrawide momentarily gone
    win._rebuild_monitor_rows()

    assert win._prefs.playback_screen_keys == saved
    assert _checked(win._setup_playback_checkboxes) == []

    # ...and it comes back when the monitor does.
    win._screens = both
    win._rebuild_monitor_rows()
    assert _checked(win._setup_playback_checkboxes) == [1]


def test_no_monitors_is_a_message_not_an_empty_box(win):
    win._screens = []
    win._rebuild_monitor_rows()
    assert win._setup_playback_checkboxes == []
    assert win._setup_monitor_rows_layout.count() == 1


def test_the_control_screen_combo_is_rebuilt_too(win):
    win._screens = [_laptop(), _ultrawide()]
    win._repopulate_control_screen_combo()
    assert win._setup_control_screen_combo.count() == 3   # auto + 2

    win._screens = [_laptop()]
    win._repopulate_control_screen_combo()
    assert win._setup_control_screen_combo.count() == 2


def test_rebuilding_the_combo_does_not_move_the_window(win, monkeypatch):
    """`clear()` fires currentIndexChanged, and that handler persists the pick
    and MOVES the control window. A rebuild must not do either."""
    moved = []
    monkeypatch.setattr(win, "_move_to_screen", lambda s: moved.append(s))
    win._prefs.control_panel_screen = 1
    win._screens = [_laptop(), _ultrawide()]

    win._repopulate_control_screen_combo()

    assert moved == []
    assert win._prefs.control_panel_screen == 1


def test_a_topology_change_reapplies_crop_to_an_open_player(win):
    """The in-session half of the letterbox bug: a player already up keeps
    whatever panscan it was constructed with, so after the screens renumber it
    is left letterboxed on the ultrawide until the user relaunches."""
    applied = []
    win._engine.set_fill = lambda slot, fill, align="center": applied.append(
        (slot, fill))
    win._engine.set_crop_align = lambda slot, align: None
    win._player_windows[0] = object()    # a player is open on slot 0

    both = [_ultrawide(), _laptop()]
    win._screens = both
    win._prefs.set_playback_screens([0], both)
    win._prefs.set_fill_screens([0], both)

    win._reapply_fill_to_open_players()

    assert applied == [(0, True)]


def test_screens_changed_is_a_no_op_when_nothing_actually_changed(win):
    """Qt emits geometryChanged for things that do not matter to us. A rebuild
    per event would tear down and recreate Setup's rows under the user's
    pointer."""
    rebuilds = []
    win._rebuild_monitor_rows = lambda: rebuilds.append(1)
    win._refresh_screen_list = lambda: False

    win._on_screens_changed()

    assert rebuilds == []
