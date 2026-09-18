# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""Tests for two ControlWindow behaviors added/changed 2026-08-20:

- _resolve_bundle_backed: a .forge/.output export bundle now always wins
  over loose scanned funscripts for the same scene (previously loose files
  could win even when the bundle was more complete). It never touches
  `self`, so it's called directly as ControlWindow._resolve_bundle_backed
  (self=None, entry) — no QApplication/ControlWindow instance needed.

- _on_stim_folder_scanned: the Live tab's Stim-source Browse button scans
  the picked file's folder on a worker thread now instead of blocking the
  GUI thread; this is the guard that drops a scan result if the user
  switched scenes before it returned. This DOES need a real ControlWindow
  instance (it reads self._current_entry / self._stim_scan_target_entry /
  etc.), so these tests use the `qapp` fixture and construct one directly.

IMPORTANT: never call .close() on a ControlWindow built in a test.
closeEvent's teardown path ends in a hard os._exit(0) (by design, so the
GUI thread can't hang waiting on mpv teardown on real quit) — calling it
here would silently kill the entire pytest process, not just the window.
An unshown, never-closed QMainWindow is fine to just let the garbage
collector reclaim.
"""

from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path

import pytest

# python-mpv raises OSError (not ImportError) at import time when libmpv isn't
# on the loader path, and it is reached transitively through PlayerWindow ->
# SyncEngine. Without this guard that OSError aborts collection of the WHOLE
# suite, so a runner missing the library turns 451 passing tests into a red
# build. A genuinely missing libmpv still fails the release: PyInstaller can't
# bundle without it.
try:
    from app.control_window import ControlWindow
except OSError as exc:  # pragma: no cover - runner without libmpv
    pytest.skip(f"libmpv unavailable: {exc}", allow_module_level=True)
from app.library.catalog import FunscriptSet, SceneCatalogEntry, VideoVariant
from app.select_picker import SelectionChoices


# ── _resolve_bundle_backed ───────────────────────────────────────────────────

def _touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")


def _make_bundle_tree(root: Path, stem: str = "Scene") -> Path:
    _touch(root / "motion.funscript")
    for ch in ("alpha", "beta", "alpha-prostate"):
        _touch(root / "stations" / "estim3p" / f"{stem}.{ch}.funscript")
    manifest = {
        "version": 1, "schema": "ffmeta/v1", "stem": stem,
        "created_with": "FunscriptForge", "media": {},
    }
    (root / "manifest.ffmeta").write_text(json.dumps(manifest), encoding="utf-8")
    return root


def _loose_entry(tmp_path: Path, *, bundle_path: str | None) -> SceneCatalogEntry:
    """A card as the folder scanner would build it: its own loose funscript
    set (possibly motion-only, no e-stim), plus a bundle_path if an export
    sits beside it."""
    loose_fs = FunscriptSet(
        base_stem="Scene", main_path=str(tmp_path / "Scene.funscript"),
    )
    return SceneCatalogEntry(
        folder_path=str(tmp_path),
        name="Scene",
        videos=[VideoVariant(path=str(tmp_path / "Scene.mp4"), tags=frozenset())],
        funscript_sets=[loose_fs],
        bundle_path=bundle_path,
    )


def test_resolve_bundle_backed_passthrough_when_no_bundle(tmp_path):
    entry = _loose_entry(tmp_path, bundle_path=None)
    result = ControlWindow._resolve_bundle_backed(None, entry)
    assert result is entry


def test_resolve_bundle_backed_prefers_bundle_haptics_over_loose(tmp_path):
    bundle_dir = _make_bundle_tree(tmp_path / "Scene.output")
    entry = _loose_entry(tmp_path, bundle_path=str(bundle_dir))

    result = ControlWindow._resolve_bundle_backed(None, entry)

    # The bundle's richer e-stim set wins, not the loose motion-only one.
    sets_by_stem = {s.base_stem: s for s in result.funscript_sets}
    assert "Scene" in sets_by_stem
    fset = sets_by_stem["Scene"]
    assert "alpha" in fset.channels
    assert "alpha-prostate" in fset.channels
    # The loose set (no channels) must not be what got returned.
    assert fset.channels  # i.e. it's the bundle's set, not entry.funscript_sets[0]


def test_resolve_bundle_backed_keeps_users_loose_video(tmp_path):
    """The user's own real video file (their chosen resolution/variant) is
    preserved even though the bundle wins on haptics."""
    bundle_dir = _make_bundle_tree(tmp_path / "Scene.output")
    entry = _loose_entry(tmp_path, bundle_path=str(bundle_dir))

    result = ControlWindow._resolve_bundle_backed(None, entry)

    assert result.videos == entry.videos


def test_resolve_bundle_backed_preserves_scene_identity(tmp_path):
    """name/folder_path must stay the scanned folder's, not the bundle
    cache's — pins persist against the scene folder."""
    bundle_dir = _make_bundle_tree(tmp_path / "Scene.output")
    entry = _loose_entry(tmp_path, bundle_path=str(bundle_dir))

    result = ControlWindow._resolve_bundle_backed(None, entry)

    assert result.name == entry.name
    assert result.folder_path == entry.folder_path


def test_resolve_bundle_backed_falls_back_when_bundle_unreadable(tmp_path):
    entry = _loose_entry(tmp_path, bundle_path=str(tmp_path / "does-not-exist.output"))
    result = ControlWindow._resolve_bundle_backed(None, entry)
    assert result is entry


def test_resolve_bundle_backed_falls_back_when_bundle_has_no_haptics(tmp_path):
    # A bundle dir that exists but carries no funscripts at all.
    empty_bundle = tmp_path / "Scene.output"
    empty_bundle.mkdir()
    (empty_bundle / "manifest.ffmeta").write_text(
        json.dumps({"stem": "Scene", "media": {}}), encoding="utf-8",
    )
    entry = _loose_entry(tmp_path, bundle_path=str(empty_bundle))

    result = ControlWindow._resolve_bundle_backed(None, entry)

    assert result is entry  # unreadable/no-haptics bundle -> keep the loose card


# ── _on_stim_folder_scanned ──────────────────────────────────────────────────

@pytest.fixture
def control_window(qapp, monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    # ControlWindow.__init__ probes real hardware: list_audio_devices spins up
    # a live mpv instance to read audio_device_list. On a headless runner that
    # segfaults the interpreter — and its own `except Exception` can't catch a
    # SIGSEGV, so the whole suite dies. Nothing here tests device discovery, so
    # hand the constructor a fixed list instead of the machine's real one.
    monkeypatch.setattr(
        "app.sync_engine.SyncEngine.list_audio_devices",
        staticmethod(lambda include_hdmi=False: [
            {"name": "fake-scene", "description": "Fake Scene Output"},
            {"name": "fake-haptic", "description": "Fake Haptic Dongle"},
        ]),
    )
    win = ControlWindow()
    # The real reload re-launches players against the SyncEngine/mpv — out
    # of scope for this guard, and no scene has actually been Launched in
    # these tests. Stub it so we can assert on the state mutation alone.
    monkeypatch.setattr(win, "_reload_current_scene", lambda: None)
    yield win
    # Deliberately no win.close() — see module docstring.


def _scene(name: str) -> SceneCatalogEntry:
    return SceneCatalogEntry(folder_path=f"/scenes/{name}", name=name)


def test_stim_folder_scanned_applies_when_scene_unchanged(control_window):
    win = control_window
    entry = _scene("Scene A")
    win._current_entry = entry
    win._current_choices = SelectionChoices()
    win._stim_scan_target_entry = entry  # the scan was launched for THIS entry

    fset = FunscriptSet(base_stem="Scene A", channels={"alpha": "/x/a.funscript"})
    win._on_stim_folder_scanned("/x/a.funscript", fset)

    assert fset in win._current_entry.funscript_sets
    assert win._current_choices.funscript_set is fset
    assert win._current_choices.audio is None
    assert win._stim_browse_btn.isEnabled() is True


def test_stim_folder_scanned_drops_result_for_superseded_scene(control_window):
    win = control_window
    original_entry = _scene("Scene A")
    win._stim_scan_target_entry = original_entry  # scan was launched for Scene A

    # User picked a different scene before the scan returned.
    new_entry = _scene("Scene B")
    win._current_entry = new_entry
    original_choices = SelectionChoices()
    win._current_choices = original_choices

    fset = FunscriptSet(base_stem="Scene A", channels={"alpha": "/x/a.funscript"})
    win._on_stim_folder_scanned("/x/a.funscript", fset)

    assert fset not in new_entry.funscript_sets
    assert win._current_choices is original_choices  # untouched
    assert win._stim_browse_btn.isEnabled() is True  # still re-enables


def test_stim_folder_scanned_none_result_does_not_mutate_state(control_window):
    win = control_window
    entry = _scene("Scene A")
    win._current_entry = entry
    original_choices = SelectionChoices()
    win._current_choices = original_choices
    win._stim_scan_target_entry = entry

    win._on_stim_folder_scanned("/x/bad.funscript", None)  # scan failed to classify

    assert entry.funscript_sets == []
    assert win._current_choices is original_choices
    assert win._stim_browse_btn.isEnabled() is True


def test_stim_folder_scanned_no_current_scene_does_not_raise(control_window):
    win = control_window
    win._current_entry = None
    win._current_choices = None
    win._stim_scan_target_entry = None

    fset = FunscriptSet(base_stem="Scene A", channels={"alpha": "/x/a.funscript"})
    win._on_stim_folder_scanned("/x/a.funscript", fset)  # Close landed mid-scan

    assert win._stim_browse_btn.isEnabled() is True


def test_stim_folder_scanned_does_not_duplicate_existing_set(control_window):
    win = control_window
    existing = FunscriptSet(base_stem="Scene A", channels={"alpha": "/old.funscript"})
    entry = SceneCatalogEntry(
        folder_path="/scenes/Scene A", name="Scene A", funscript_sets=[existing],
    )
    win._current_entry = entry
    win._current_choices = SelectionChoices()
    win._stim_scan_target_entry = entry

    rescanned = FunscriptSet(base_stem="Scene A", channels={"alpha": "/x/a.funscript"})
    win._on_stim_folder_scanned("/x/a.funscript", rescanned)

    # Same base_stem already present -> not appended a second time.
    assert entry.funscript_sets == [existing]
    assert win._current_choices.funscript_set is rescanned


# ── Close tears down the stim-audio mirror ───────────────────────────────────
#
# Dogfood 2026-08-29 (sound-file scenes): after closing the players, Play was
# still enabled and pressing it resumed e-stim on the Haptic 2 dongle with no
# window open and nothing on screen saying anything was running. _close_players
# terminated every slot and the scene-audio mirror but never the stim-audio
# mirror, and that mirror counts toward the engine's active list.

class _FakeMirror:
    """Stands in for the headless mpv that mirrors H1's sound file to H2."""

    def __init__(self) -> None:
        self.terminated = False

    def terminate(self) -> None:
        self.terminated = True


def test_close_players_terminates_the_stim_audio_mirror(control_window):
    win = control_window
    mirror = _FakeMirror()
    win._engine._stim_audio_mirror = mirror

    win._close_players()

    assert mirror.terminated, "e-stim mirror survived Close"
    assert win._engine._stim_audio_mirror is None


def test_close_players_leaves_nothing_playable_behind(control_window):
    """The user-visible half: Play must go dead after Close."""
    win = control_window
    win._engine._stim_audio_mirror = _FakeMirror()
    win._engine._scene_audio_mirror = _FakeMirror()

    win._close_players()

    assert not win._engine.has_active_players()
    assert not win._btn_play.isEnabled()
    assert win._btn_play.text() == "▶  Play"


# ── Seek envelope covers mpv-backed stim ─────────────────────────────────────
#
# A scene whose stim is a pre-rendered sound file plays through mpv, not a
# StimAudioStream, so the seek envelope used to skip it entirely and the seek
# landed raw — the pop on sound-file scenes (user report 2026-08-29).

class _FakeMpv:
    def __init__(self, volume: float = 100.0) -> None:
        self.volume = volume


def _sound_file_scene(win, monkeypatch, *, mirror=True):
    """Wire the window up as if a sound-file stim scene were playing."""
    stim = _FakeMpv()
    video = _FakeMpv()
    mirror_player = _FakeMpv() if mirror else None
    win._slot_data(1)["primary_dispatch"] = "audio_file"
    monkeypatch.setattr(
        win._engine, "player_for_slot",
        lambda i: {0: video, 1: stim}.get(i),
    )
    monkeypatch.setattr(win._engine, "stim_audio_mirror", lambda: mirror_player)
    monkeypatch.setattr(win._engine, "has_active_players", lambda: True)
    monkeypatch.setattr(win._engine, "is_paused", lambda: False)
    return stim, video, mirror_player


def test_mpv_stim_players_finds_the_sound_file_outputs(control_window, monkeypatch):
    win = control_window
    stim, video, mirror = _sound_file_scene(win, monkeypatch)

    found = win._mpv_stim_players()

    assert stim in found and mirror in found
    assert video not in found, "scene audio must not be ducked on every seek"


def test_mpv_stim_players_ignores_synth_dispatch(control_window, monkeypatch):
    """A funscript scene drives StimAudioStream; mpv has no stim to fade."""
    win = control_window
    _sound_file_scene(win, monkeypatch, mirror=False)
    win._slot_data(1)["primary_dispatch"] = "funscript"

    assert win._mpv_stim_players() == []


def test_mpv_stim_players_always_include_the_mirror(control_window, monkeypatch):
    """The H2 mirror IS stim through mpv, whatever H1 happens to dispatch —
    if it exists at all it's playing a sound file to the dongle, so it fades."""
    win = control_window
    _stim, _video, mirror = _sound_file_scene(win, monkeypatch)
    win._slot_data(1)["primary_dispatch"] = "funscript"

    assert win._mpv_stim_players() == [mirror]


def test_seek_fades_mpv_stim_before_seeking(control_window, monkeypatch):
    win = control_window
    stim, _video, mirror = _sound_file_scene(win, monkeypatch)
    seeks: list[float] = []
    monkeypatch.setattr(win._engine, "seek_all", lambda pos: seeks.append(pos))

    win._seek_with_envelope(42.0)

    assert seeks == [], "the seek must wait for the fade, not fire immediately"
    for _ in range(200):                     # drive the fade to silence
        win._tick_mpv_envelope()
    assert stim.volume == 0
    assert mirror.volume == 0


def test_seek_without_any_stim_still_seeks_immediately(control_window, monkeypatch):
    """No stim of either kind → nothing to fade, so don't add latency."""
    win = control_window
    _sound_file_scene(win, monkeypatch, mirror=False)
    win._slot_data(1)["primary_dispatch"] = "funscript"
    seeks: list[float] = []
    monkeypatch.setattr(win._engine, "seek_all", lambda pos: seeks.append(pos))

    win._seek_with_envelope(7.5)

    assert seeks == [7.5]


def test_close_releases_a_fade_in_flight(control_window, monkeypatch):
    """Close mid-seek must not leave a ducked gain on a reused instance."""
    win = control_window
    stim, _video, _mirror = _sound_file_scene(win, monkeypatch)
    win._seek_with_envelope(10.0)
    for _ in range(20):
        win._tick_mpv_envelope()
    assert stim.volume < 100

    win._close_players()

    assert stim.volume == 100
    assert not win._mpv_envelope.tracks_anything()


def test_fade_resets_when_the_stim_players_disappear(control_window, monkeypatch):
    """Scene changed (or closed) between ramp-down and ramp-up: the envelope
    must reset, not stay parked at a partial gain the next seek would ramp
    from."""
    win = control_window
    stim, _video, _mirror = _sound_file_scene(win, monkeypatch)
    win._request_mpv_stim_gain([stim], 0.0)
    for _ in range(20):
        win._tick_mpv_envelope()
    assert win._mpv_envelope.gain < 1.0

    win._request_mpv_stim_gain([], 1.0)

    assert win._mpv_envelope.gain == 1.0
    assert not win._mpv_envelope.tracks_anything()
    assert stim.volume == 100


# ── Audio device role pickers (2026-09-05) ───────────────────────────────────
#
# Monitor / TV HDMI endpoints used to be filtered out of every picker on the
# theory that they're speakerless phantoms. Dogfooding on this rig proved the
# heuristic can't be made to work: an Odyssey G95NC (no speakers — Samsung
# didn't fit any) and a 12.3FHD (real, audible speakers) are INDISTINGUISHABLE
# from software. Both declare audio in EDID, both get a Windows endpoint, both
# accept an mpv stream without error; only one makes a sound. So the app stops
# guessing — it offers both, labels them, and lets the Test button settle it.

def _combo_device_ids(combo) -> list[str]:
    return [combo.itemData(i) for i in range(combo.count())]


@pytest.fixture
def control_window_with_display(qapp, monkeypatch, tmp_path):
    """A ControlWindow whose device list contains a display endpoint."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(
        "app.sync_engine.SyncEngine.list_audio_devices",
        staticmethod(lambda include_hdmi=False: [
            {"name": "auto", "description": "Autoselect device"},
            {"name": "spk", "description": "Speakers (Realtek(R) Audio)"},
            {"name": "tv", "description": "LG TV (NVIDIA High Definition Audio)"},
        ]),
    )
    win = ControlWindow()
    monkeypatch.setattr(win, "_reload_current_scene", lambda: None)
    yield win
    # No win.close() — see module docstring.


def test_scene_pickers_offer_display_outputs(control_window_with_display):
    """The feature: a TV on HDMI must be selectable for scene audio."""
    win = control_window_with_display
    for combo in (win._setup_scene_combo, win._setup_scene_secondary_combo):
        ids = _combo_device_ids(combo)
        assert "tv" in ids
        assert "spk" in ids
        assert "auto" not in ids  # mpv meta-entry never reaches a picker


def test_haptic_pickers_exclude_display_outputs(control_window_with_display):
    """A display is never e-stim hardware — those combos stay narrow."""
    win = control_window_with_display
    for combo in (win._setup_haptic1_combo, win._setup_haptic2_combo):
        ids = _combo_device_ids(combo)
        assert "spk" in ids
        assert "tv" not in ids


def test_display_outputs_are_labelled(control_window_with_display):
    """Silent phantoms still exist; the label is what makes one recognizable
    before the user picks it."""
    win = control_window_with_display
    labels = dict(win._audio_devices)
    assert "monitor / TV (HDMI)" in labels["tv"]
    assert "monitor / TV (HDMI)" not in labels["spk"]


def test_saved_display_device_still_resolves_a_label(control_window_with_display):
    """`_audio_devices` is the FULL list, so a display device chosen for scene
    audio reads as itself on the Live tab — not "(unavailable — reselect in
    Setup)", which is what a haptic-only device list would have produced."""
    win = control_window_with_display
    assert win._audio_device_label("tv") == dict(win._audio_devices)["tv"]


def test_refresh_preserves_the_per_role_split(control_window_with_display):
    """Refresh rebuilds both lists; the haptic combos must not silently gain
    display devices on the rebuild path."""
    win = control_window_with_display
    win._on_refresh_audio_devices()
    assert "tv" in _combo_device_ids(win._setup_scene_combo)
    assert "tv" not in _combo_device_ids(win._setup_haptic1_combo)
    assert "tv" not in _combo_device_ids(win._setup_haptic2_combo)


# ── Haptics leave only by a haptic port (2026-09-05) ─────────────────────────
#
# Dogfood: with NO haptic device selected, e-stim was audible through an HDMI
# monitor. Two independent defects fed it, and _launch_stim_synth's gate closes
# both:
#
#   1. Unset device → StimAudioStream opened with device=None → sounddevice
#      used the SYSTEM DEFAULT output.
#   2. Wrong slot → the synth branch runs for ANY slot holding a funscript, but
#      the device comes from _audio_device_for_slot(i), which returns
#      scene_audio_device for the "video" role (slot 0). A funscript landing on
#      slot 0 synthesized raw e-stim DIRECTLY onto the scene output. No
#      default-device fallback needed — the device resolved fine, it was just
#      the wrong one, which is why the StimAudioStream backstop cannot catch it.

class _FakeFunscriptSet:
    base_stem = "scene"


@pytest.fixture
def debug_events(monkeypatch):
    from app.debug_log import DebugLog
    # Set the flag directly rather than via set_enabled() so no on-disk
    # stream is opened for a unit test.
    monkeypatch.setattr(DebugLog, "enabled", True)
    DebugLog.reset()
    yield DebugLog._events
    DebugLog.reset()


def _refusals(events):
    return [e for e in events
            if e["kind"] == "stim.synth_refused_non_haptic_device"]


def test_stim_synth_refused_when_no_haptic_device_selected(
    control_window_with_display, debug_events,
):
    """Defect 1. Nothing may open on the default output."""
    win = control_window_with_display
    win._prefs.haptic1_audio_device = ""
    win._prefs.haptic2_audio_device = ""
    win._prefs.scene_audio_device = "tv"
    data: dict = {}

    assert win._launch_stim_synth(1, data, _FakeFunscriptSet(), "") is False

    refused = _refusals(debug_events)
    assert refused, "expected the gate to refuse and log"
    assert refused[0]["reason"] == "no haptic device is selected in Setup"
    assert data["primary_dispatch"] == "none"


def test_stim_synth_refused_on_the_scene_audio_device(
    control_window_with_display, debug_events,
):
    """Defect 2 — the path that actually put haptics through the TV.

    Slot 0 is the "video" role, so its device IS scene_audio_device. That
    resolves perfectly well, so only a routing rule can reject it.
    """
    win = control_window_with_display
    win._prefs.haptic1_audio_device = "spk"
    win._prefs.haptic2_audio_device = ""
    win._prefs.scene_audio_device = "tv"
    data: dict = {}

    assert win._launch_stim_synth(0, data, _FakeFunscriptSet(), "tv") is False

    refused = _refusals(debug_events)
    assert refused, "e-stim must never be routed to the scene-audio output"
    assert refused[0]["is_scene_audio"] is True
    assert refused[0]["device"] == "tv"


def test_stim_synth_refused_on_an_unrelated_device(
    control_window_with_display, debug_events,
):
    """Any device that isn't a configured haptic port is rejected — this is
    the general rule, not a pair of special cases."""
    win = control_window_with_display
    win._prefs.haptic1_audio_device = "spk"
    win._prefs.haptic2_audio_device = ""
    win._prefs.scene_audio_device = "tv"
    data: dict = {}

    assert win._launch_stim_synth(1, data, _FakeFunscriptSet(), "some-other") is False
    assert _refusals(debug_events)


def test_stim_synth_proceeds_on_a_configured_haptic_device(
    control_window_with_display, debug_events, monkeypatch,
):
    """The gate must not block the legitimate path.

    Channel loading is stubbed to fail immediately, so reaching
    `stim.load_failed` proves execution got PAST the gate without dragging the
    real synth/audio stack into a unit test.
    """
    win = control_window_with_display
    win._prefs.haptic1_audio_device = "spk"
    win._prefs.scene_audio_device = "tv"

    def _boom(*_a, **_k):
        raise ValueError("stubbed — we only need to get past the gate")

    monkeypatch.setattr("app.funscript_loader.load_stim_channels", _boom)

    assert win._launch_stim_synth(1, {}, _FakeFunscriptSet(), "spk") is False
    assert not _refusals(debug_events), "gate wrongly rejected a haptic device"
    assert any(e["kind"] == "stim.load_failed" for e in debug_events)


def test_haptic2_device_also_counts_as_a_haptic_port(
    control_window_with_display, debug_events, monkeypatch,
):
    """H2 is a legitimate stim destination — the gate accepts either port."""
    win = control_window_with_display
    win._prefs.haptic1_audio_device = ""
    win._prefs.haptic2_audio_device = "dongle2"

    def _boom(*_a, **_k):
        raise ValueError("stubbed")

    monkeypatch.setattr("app.funscript_loader.load_stim_channels", _boom)

    assert win._launch_stim_synth(1, {}, _FakeFunscriptSet(), "dongle2") is False
    assert not _refusals(debug_events)


# ── The Debug toggle says what it does (2026-09-13, revised 2026-09-16) ──────
#
# History worth keeping, because both failure modes are easy to reintroduce.
# From the cluster being added until 2026-09-13 the comment and tooltip both
# claimed "on by default in beta" while nothing ever called setChecked: capture
# was OFF for every tester who didn't notice the control, the UI implied
# otherwise, and bug reports arrived with no logs for two weeks. It was then
# defaulted ON for v0.1.20-v0.1.22 to chase specific reports.
#
# As of v0.1.23 it defaults OFF again (owner's call): those reports are fixed
# and always-on capture writes a log per session for every user.
#
# The invariant across all three states is the one to protect: **the checkbox
# and DebugLog must never disagree**. Checked-and-inert is the bug. So these
# tests assert the default, and then assert that ticking it really arms
# capture — because the toggled handler is what calls DebugLog.set_enabled(),
# which opens the on-disk stream.

def test_debug_capture_is_off_by_default(control_window):
    """The default as shipped. A tester is told to tick it (see
    internal/beta_debug_request_template.md)."""
    assert control_window._debug_toggle.isChecked() is False


def test_ticking_debug_actually_arms_capture(control_window):
    """The box being ticked is not enough — the handler must run and enable
    capture. This is the wiring that was missing for two weeks."""
    from app.debug_log import DebugLog
    win = control_window
    win._debug_toggle.setChecked(False)
    win._debug_toggle.setChecked(True)
    try:
        assert DebugLog.enabled is True
    finally:
        win._debug_toggle.setChecked(False)


def test_ticking_debug_opens_a_stream_file(control_window):
    """Armed means a stream on disk, not just a boolean. A force-quit has to
    leave a recoverable log behind — the whole point of streaming rather than
    only exporting on demand."""
    from app.debug_log import DebugLog
    win = control_window
    win._debug_toggle.setChecked(False)
    win._debug_toggle.setChecked(True)
    try:
        path = DebugLog.stream_path()
        assert path, "no stream path - set_enabled never opened one"
        assert Path(path).exists(), f"stream path {path} was never created"
    finally:
        win._debug_toggle.setChecked(False)


def test_events_reach_the_stream_once_armed(control_window):
    """End to end: record an event and confirm it lands in the file."""
    from app.debug_log import DebugLog
    win = control_window
    win._debug_toggle.setChecked(False)
    win._debug_toggle.setChecked(True)
    try:
        DebugLog.record("test.probe", marker="startup-armed")
        text = Path(DebugLog.stream_path()).read_text(encoding="utf-8")
        assert "startup-armed" in text
    finally:
        win._debug_toggle.setChecked(False)


# ── Browse leaves a trace in the log (2026-09-13) ────────────────────────────
#
# The Browse path recorded nothing at all, so a browsed pick was invisible in a
# debug log: you could see the launch and the stim synth, but not where the set
# came from. Found while trying to verify the Browse fix from a log and failing.
#
# Worse, _on_stim_folder_scanned has three separate early returns, and "Browse
# did nothing" is the exact user report this code path exists to answer. A silent
# return leaves the user and the log equally uninformed.

def _kinds(events):
    return [e["kind"] for e in events]


def _of_kind(events, kind):
    return [e for e in events if e["kind"] == kind]


def _FakeSet(stem="Browsed", channels=None, main=None, station=""):
    """A real `FunscriptSet`, not a stub.

    It was a hand-rolled stand-in until the set grew a `station` — half of
    its identity, and the reason a bundle's nine stations stopped overwriting
    each other (`project_forgeplayer_station_collapse`). A stub that omits
    part of the contract lets the code under test drift away from it, so this
    builds the real dataclass; it needs nothing Qt.
    """
    return FunscriptSet(
        base_stem=stem, channels=dict(channels or {}), main_path=main,
        station=station,
    )


def test_unresolvable_pick_is_logged_not_swallowed(control_window, debug_events):
    """fset=None is exactly the old bug's symptom. It must say so."""
    win = control_window
    picked = os.path.join("somewhere", "X.funscript")
    win._on_stim_folder_scanned(picked, None)
    got = _of_kind(debug_events, "browse.stim_unresolved")
    assert got, f"nothing logged; saw {_kinds(debug_events)}"
    assert got[0]["path"] == picked


def test_a_scan_landing_after_close_is_logged(control_window, debug_events):
    win = control_window
    win._current_entry = None
    win._on_stim_folder_scanned(os.path.join("a", "B.funscript"), _FakeSet())
    got = _of_kind(debug_events, "browse.stim_discarded")
    assert got and "no scene loaded" in got[0]["reason"]


def test_a_scan_landing_after_a_scene_switch_is_logged(control_window, debug_events):
    """The guard that already existed, now visible."""
    win = control_window
    win._current_entry = _scene("Scene A")
    win._current_choices = object()
    win._stim_scan_target_entry = _scene("Scene B")   # user moved on
    win._on_stim_folder_scanned(os.path.join("a", "B.funscript"), _FakeSet())
    got = _of_kind(debug_events, "browse.stim_discarded")
    assert got and "scene changed" in got[0]["reason"]


def test_a_resolved_set_logs_its_folder_and_channels(control_window, debug_events):
    """THE field that was missing. A browsed set and the scene's own set can
    share a base stem, so the stem alone cannot tell them apart in a log - which
    is precisely what went wrong when verifying this fix."""
    from dataclasses import dataclass, field as dc_field

    @dataclass
    class _Choices:
        funscript_set: object = None
        audio: object = None
        video: object = None
        subtitle: object = None

    win = control_window
    entry = _scene("Scene A")
    entry.funscript_sets = []
    win._current_entry = entry
    win._current_choices = _Choices()
    win._stim_scan_target_entry = entry

    fset = _FakeSet(
        stem="Victoriaoaks - Wet Dreams 1080p 30fps",
        channels={"alpha": os.path.join("out", "s.alpha.funscript"),
                  "beta": os.path.join("out", "s.beta.funscript")},
    )
    # os.path.join, not a hardcoded drive-letter literal: on POSIX a
    # backslash is not a separator, so os.path.dirname returned "" and this
    # assertion passed on Windows while failing on macOS and Linux.
    folder = "my_scripts_elsewhere"
    picked = os.path.join(folder, "s.alpha.funscript")
    win._on_stim_folder_scanned(picked, fset)

    got = _of_kind(debug_events, "browse.stim_resolved")
    assert got, f"nothing logged; saw {_kinds(debug_events)}"
    e = got[0]
    assert e["folder"] == folder
    assert e["channels"] == ["alpha", "beta"]
    assert e["has_main_track"] is False
    assert e["base_stem"] == "Victoriaoaks - Wet Dreams 1080p 30fps"
