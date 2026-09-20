# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""Left / Right arrow seeking, and the preference that says by how much.

Requested 2026-09-20: "implement right arrow and left arrow keys to back or
forward view, the preference is to move ahead 5 sec, 10 sec, chapters… we
should support all those in the live panel".

The steps mirror the skip buttons already on Live, and both arrows go through
the SAME handlers those buttons call — `_skip` for a time jump, the chapter
handlers for chapter nav. That is what stops the keyboard and the buttons
drifting apart, and it is what lets a chapter jump keep its debounce and its
keyframe-target memory (without which the second press re-targets the chapter
the first one landed in).

IMPORTANT: never call .close() on a ControlWindow built in a test — see the
note at the top of test_control_window.py. closeEvent ends in os._exit(0).
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QLineEdit, QListView, QPushButton, QSlider

from app.preferences import ARROW_SEEK_CHOICES, Preferences, arrow_seek_seconds

try:
    from app.control_window import ControlWindow, _ArrowKeyFilter
except OSError as exc:  # pragma: no cover — runner without libmpv
    pytest.skip(f"libmpv unavailable: {exc}", allow_module_level=True)


# ── The preference ───────────────────────────────────────────────────────────

def test_the_offered_steps_match_the_skip_buttons_on_live():
    """Live has −30/−10/−5 and +5/+10/+30. An arrow offering a step no button
    offers would be a second, disagreeing idea of what a skip is."""
    assert [c[0] for c in ARROW_SEEK_CHOICES] == ["5s", "10s", "30s", "chapter"]
    assert arrow_seek_seconds("5s") == 5.0
    assert arrow_seek_seconds("30s") == 30.0


def test_chapters_are_not_a_number_of_seconds():
    """None is the signal to take the chapter path instead of seeking by
    hand — chapter nav carries debounce and target memory that a raw seek
    would throw away."""
    assert arrow_seek_seconds("chapter") is None


def test_an_unknown_step_falls_back_rather_than_doing_nothing():
    assert arrow_seek_seconds("banana") == 10.0


def test_a_hand_edited_preferences_file_falls_back_to_the_default():
    prefs = Preferences()
    prefs.arrow_key_seek = "twelve parsecs"  # type: ignore[assignment]
    prefs.save()
    assert Preferences.load().arrow_key_seek == "10s"


def test_the_choice_persists():
    prefs = Preferences()
    prefs.arrow_key_seek = "chapter"  # type: ignore[assignment]
    prefs.save()
    assert Preferences.load().arrow_key_seek == "chapter"


# ── The seek ─────────────────────────────────────────────────────────────────

@pytest.fixture
def win(qapp):
    w = ControlWindow()
    w._skipped = []
    w._skip = lambda s: w._skipped.append(s)
    w._chapter_calls = []
    w._on_next_chapter = lambda: w._chapter_calls.append("next")
    w._on_prev_chapter = lambda: w._chapter_calls.append("prev")
    return w


def test_right_jumps_forward_by_the_chosen_step(win):
    win._prefs.arrow_key_seek = "30s"
    win._arrow_seek(1)
    assert win._skipped == [30.0]


def test_left_jumps_back_by_the_chosen_step(win):
    win._prefs.arrow_key_seek = "5s"
    win._arrow_seek(-1)
    assert win._skipped == [-5.0]


def test_chapter_mode_uses_the_chapter_handlers(win):
    """Not a seek to the chapter's timestamp — the handlers, so the debounce
    and the keyframe-target memory come with it."""
    win._prefs.arrow_key_seek = "chapter"
    win._arrow_seek(1)
    win._arrow_seek(-1)
    assert win._chapter_calls == ["next", "prev"]
    assert win._skipped == []


def test_every_offered_choice_actually_does_something(win):
    """A radio button that silently does nothing is worse than not offering
    it. Walks the real list rather than a copy of it."""
    for value, _label, _seconds in ARROW_SEEK_CHOICES:
        win._skipped.clear()
        win._chapter_calls.clear()
        win._prefs.arrow_key_seek = value  # type: ignore[assignment]
        win._arrow_seek(1)
        assert win._skipped or win._chapter_calls, f"{value} did nothing"


def test_the_radio_row_offers_exactly_the_supported_choices(win):
    assert set(win._arrow_seek_radios) == {c[0] for c in ARROW_SEEK_CHOICES}


def test_picking_a_radio_saves_it(win):
    win._arrow_seek_radios["chapter"].setChecked(True)
    assert win._prefs.arrow_key_seek == "chapter"
    assert Preferences.load().arrow_key_seek == "chapter"


# ── Who gets the key ─────────────────────────────────────────────────────────

def _press(key):
    return QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier)


def _filter_for(win):
    f = _ArrowKeyFilter.attach(win)
    assert f is not None
    return f


def test_an_arrow_seeks_when_focus_is_on_a_button(qapp, win):
    """Qt's own arrow handling on a focused button moves FOCUS, which is why
    this is an application filter and not a window keyPressEvent — after
    clicking Launch the arrows would otherwise silently do nothing."""
    f = _filter_for(win)
    button = QPushButton()
    button.setFocus()

    assert f.eventFilter(button, _press(Qt.Key.Key_Right)) is True
    assert win._skipped == [10.0]


def test_typing_an_arrow_in_a_text_box_does_not_seek(qapp, win):
    """The library's search field. A QShortcut would have failed this — they
    are matched before the focused widget ever sees the key."""
    f = _filter_for(win)
    field = QLineEdit()
    field.show()
    field.setFocus()
    qapp.processEvents()

    assert f.eventFilter(field, _press(Qt.Key.Key_Left)) is False
    assert win._skipped == []
    field.hide()


def test_arrows_still_move_between_library_cards(qapp, win):
    f = _filter_for(win)
    view = QListView()
    view.show()
    view.setFocus()
    qapp.processEvents()

    assert f.eventFilter(view, _press(Qt.Key.Key_Right)) is False
    assert win._skipped == []
    view.hide()


def test_arrows_still_nudge_a_focused_slider(qapp, win):
    """The seek bar and the volume slider. Both are sliders the user may well
    be holding when they press an arrow."""
    f = _filter_for(win)
    slider = QSlider()
    slider.show()
    slider.setFocus()
    qapp.processEvents()

    assert f.eventFilter(slider, _press(Qt.Key.Key_Left)) is False
    assert win._skipped == []
    slider.hide()


def test_other_keys_are_left_alone(qapp, win):
    f = _filter_for(win)
    assert f.eventFilter(None, _press(Qt.Key.Key_Space)) is False
    assert win._skipped == []


def test_only_one_filter_is_ever_installed(qapp, win):
    """An application filter is on the path of every event Qt delivers, so a
    second one is a cost paid forever — and the suite noticed: one per
    ControlWindow doubled its runtime."""
    first = _ArrowKeyFilter.attach(win)
    second = _ArrowKeyFilter.attach(ControlWindow())
    assert first is second
