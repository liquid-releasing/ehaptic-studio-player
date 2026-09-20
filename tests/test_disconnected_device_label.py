# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""A role whose device is unplugged must still say WHICH device.

The row stays — that part is settled and load-bearing. Dropping an absent
device back to "— not set —" was a data-loss bug fixed in v0.1.23:
`_on_setup_changed` rewrites all four role prefs from `currentData()`, so an
absent device read back as "" and the user's choice was destroyed the moment
they touched any other setting (see `_populate_role_combo`'s docstring).

What was wrong is the LABEL. An mpv WASAPI id is a raw endpoint GUID, so the
row read:

    wasapi/{f52993a9-e6ac-4db7-bc60-16c44b3505ca}  — not connected

which is honest and useless — it does not tell the user which dongle to plug
back in. Preferences now caches the description a device had while it was
present, and the row uses that. The id stays on the tooltip, where it is still
available for a bug report.

IMPORTANT: never call .close() on a ControlWindow built in a test — see the
note at the top of test_control_window.py. closeEvent ends in os._exit(0).
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox

from app.preferences import Preferences

try:
    from app.control_window import ControlWindow
except OSError as exc:  # pragma: no cover — runner without libmpv
    pytest.skip(f"libmpv unavailable: {exc}", allow_module_level=True)


DONGLE = "wasapi/{f52993a9-e6ac-4db7-bc60-16c44b3505ca}"
DONGLE_LABEL = "Speakers (Sound BlasterX G6)"
PRESENT = [("wasapi/{aaaa}", "Realtek High Definition Audio")]


# ── The label cache ──────────────────────────────────────────────────────────

def test_a_label_is_remembered_while_the_device_is_present():
    prefs = Preferences(haptic1_audio_device=DONGLE)
    prefs.remember_device_labels({DONGLE: DONGLE_LABEL})
    assert prefs.label_for_device(DONGLE) == DONGLE_LABEL


def test_the_label_survives_the_device_being_unplugged():
    """The whole point. The cache has to outlive the thing it describes."""
    prefs = Preferences(haptic1_audio_device=DONGLE)
    prefs.remember_device_labels({DONGLE: DONGLE_LABEL})

    prefs.remember_device_labels(dict(PRESENT))   # dongle gone

    assert prefs.label_for_device(DONGLE) == DONGLE_LABEL


def test_the_cache_does_not_grow_past_the_configured_roles():
    """It is a cache, never a source of truth — an entry for a device no role
    uses is one more thing to go stale."""
    prefs = Preferences(haptic1_audio_device=DONGLE)
    prefs.remember_device_labels({
        DONGLE: DONGLE_LABEL,
        "wasapi/{bbbb}": "Some other output",
        "wasapi/{cccc}": "And another",
    })
    assert list(prefs.audio_device_labels) == [DONGLE]


def test_clearing_a_role_drops_its_label():
    prefs = Preferences(haptic1_audio_device=DONGLE)
    prefs.remember_device_labels({DONGLE: DONGLE_LABEL})

    prefs.haptic1_audio_device = ""
    prefs.remember_device_labels({})

    assert prefs.audio_device_labels == {}


def test_the_cache_round_trips_to_disk():
    prefs = Preferences(haptic1_audio_device=DONGLE)
    prefs.remember_device_labels({DONGLE: DONGLE_LABEL})
    prefs.save()
    assert Preferences.load().label_for_device(DONGLE) == DONGLE_LABEL


def test_a_junk_cache_is_dropped_rather_than_shown():
    """Hand-edited or stale — this reaches the UI, so it is not trusted."""
    import json
    Preferences.path().parent.mkdir(parents=True, exist_ok=True)
    Preferences.path().write_text(
        json.dumps({"audio_device_labels": ["not", "a", "mapping"]}),
        encoding="utf-8",
    )
    assert Preferences.load().audio_device_labels == {}


def test_non_string_entries_are_filtered_out():
    import json
    Preferences.path().parent.mkdir(parents=True, exist_ok=True)
    Preferences.path().write_text(
        json.dumps({"audio_device_labels": {DONGLE: DONGLE_LABEL, "x": 7}}),
        encoding="utf-8",
    )
    assert Preferences.load().audio_device_labels == {DONGLE: DONGLE_LABEL}


# ── The combo row ────────────────────────────────────────────────────────────

def _disconnected_row(saved, label=""):
    combo = QComboBox()
    ControlWindow._populate_role_combo(combo, saved, PRESENT, label)
    return combo


def test_an_absent_device_keeps_its_row_and_its_id(qapp):
    """The v0.1.23 fix, re-guarded: the id must survive, because
    _on_setup_changed writes every role back from currentData()."""
    combo = _disconnected_row(DONGLE)
    assert combo.currentData() == DONGLE
    assert "not connected" in combo.currentText()


def test_the_row_names_the_device_when_we_remember_it(qapp):
    combo = _disconnected_row(DONGLE, DONGLE_LABEL)
    assert combo.currentText() == f"{DONGLE_LABEL}  —  not connected"
    assert DONGLE not in combo.currentText()


def test_the_raw_id_stays_reachable_on_the_tooltip(qapp):
    """A GUID is the wrong thing to lead with and the right thing to keep —
    a bug report needs it."""
    combo = _disconnected_row(DONGLE, DONGLE_LABEL)
    tip = combo.itemData(combo.currentIndex(), Qt.ItemDataRole.ToolTipRole)
    assert DONGLE in tip
    assert "Refresh devices" in tip


def test_a_device_never_seen_still_shows_its_id(qapp):
    """Nothing remembered — a prefs file hand-written, or carried over from a
    build before the cache existed. The id is worse than a name and much
    better than nothing."""
    combo = _disconnected_row(DONGLE)
    assert combo.currentText() == f"{DONGLE}  —  not connected"


def test_a_connected_device_is_unaffected(qapp):
    combo = _disconnected_row("wasapi/{aaaa}", "stale label")
    assert combo.currentText() == "Realtek High Definition Audio"


def test_an_unset_role_is_still_unset(qapp):
    combo = _disconnected_row("")
    assert combo.currentData() == ""
    assert combo.currentText() == "— not set —"
