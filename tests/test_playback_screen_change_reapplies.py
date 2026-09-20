# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""Checking a second playback monitor has to re-apply the loaded scene.

Reported 2026-09-20, mid-dogfood: "setup had screen 2 not connected. The video
launched correctly. I switched to selecting screen 2 and the window does not
appear on launch on Odyssey."

WHICH SLOTS GET THE VIDEO is decided by how many playback screens are checked
— `_apply_scene_choices` fills the mirror slots only when there are 2+. But
that runs at SCENE-ACTIVATION time, and ticking a monitor in Setup only saved
the preference and re-rendered the Live panel. So the mirror slot kept the
empty `video_path` it was given when one screen was checked, the launch loop
skipped it for having no media, and no window ever appeared on the second
monitor until the user reloaded the scene.

The user's own guess was the single-monitor duplicate-window fix (a slot with
no screen is skipped rather than clamped to screen 0). That guard is not what
does it: with two screens checked the mirror slot resolves to a real screen.
It is skipped one step earlier, for having nothing to play — which is why the
test below asserts on the MEDIA, not on the screen.

IMPORTANT: never call .close() on a ControlWindow built in a test — see the
note at the top of test_control_window.py. closeEvent ends in os._exit(0).
"""

from __future__ import annotations

import pytest

try:
    from app.control_window import ControlWindow, _SLOT_ROLES
except OSError as exc:  # pragma: no cover — runner without libmpv
    pytest.skip(f"libmpv unavailable: {exc}", allow_module_level=True)

from app.library.catalog import SceneCatalogEntry, VideoVariant
from app.select_picker import SelectionChoices
from tests.test_screen_identity import _laptop, _ultrawide


VIDEO = r"C:\scenes\Clutch\Clutch.mp4"


@pytest.fixture
def win(qapp):
    w = ControlWindow()
    # Two monitors attached, only the laptop checked for playback — the state
    # the report starts from.
    w._screens = [_laptop(), _ultrawide()]
    w._prefs.set_playback_screens([0], w._screens)
    w._rebuild_monitor_rows()
    return w


def _load_scene(w):
    entry = SceneCatalogEntry(folder_path=r"C:\scenes\Clutch", name="Clutch")
    video = VideoVariant(path=VIDEO)
    entry.videos.append(video)
    w._apply_scene_choices(
        entry, SelectionChoices(video=video), switch_to_live=False)


def _mirror_slots(w):
    return [i for i, role in enumerate(_SLOT_ROLES) if role == "mirror"]


def _videos_by_slot(w):
    return [w._slot_data(i)["video_path"] for i in range(len(_SLOT_ROLES))]


def test_one_checked_screen_puts_the_video_on_one_slot(win):
    _load_scene(win)

    assert win._slot_data(0)["video_path"] == VIDEO
    assert all(win._slot_data(i)["video_path"] == "" for i in _mirror_slots(win))


def test_checking_a_second_screen_gives_its_slot_the_video(win):
    """THE regression. Without the re-apply, the mirror slot stays empty and
    the launch loop skips it — no window on the Odyssey."""
    _load_scene(win)
    assert win._slot_data(2)["video_path"] == ""

    win._setup_playback_checkboxes[1].setChecked(True)   # tick the Odyssey

    assert win._slot_data(2)["video_path"] == VIDEO, _videos_by_slot(win)


def test_the_second_screens_slot_resolves_to_the_second_monitor(win):
    """The media is the half that was missing, but the routing has to be right
    too — the mirror must land on the Odyssey, not stack on the laptop."""
    _load_scene(win)
    win._setup_playback_checkboxes[1].setChecked(True)

    assert win._screen_index_for_slot(0) == 0
    assert win._screen_index_for_slot(2) == 1


def test_unchecking_a_screen_takes_its_video_back(win):
    """The reverse has to work too, or a slot keeps media for a monitor the
    user has stopped using and a window opens where they did not ask."""
    _load_scene(win)
    win._setup_playback_checkboxes[1].setChecked(True)
    assert win._slot_data(2)["video_path"] == VIDEO

    win._setup_playback_checkboxes[1].setChecked(False)

    assert win._slot_data(2)["video_path"] == ""
    assert win._slot_data(0)["video_path"] == VIDEO


def test_playing_on_only_the_second_screen_moves_the_video_slot(win):
    """Swapping which single monitor plays: one window, on the Odyssey."""
    _load_scene(win)
    win._setup_playback_checkboxes[1].setChecked(True)
    win._setup_playback_checkboxes[0].setChecked(False)

    assert win._slot_data(0)["video_path"] == VIDEO
    assert win._screen_index_for_slot(0) == 1
    assert all(win._slot_data(i)["video_path"] == "" for i in _mirror_slots(win))


def test_nothing_loaded_is_not_an_error(win):
    """Setup is usually configured before anything is playing."""
    win._setup_playback_checkboxes[1].setChecked(True)
    assert win._slot_data(0)["video_path"] == ""
