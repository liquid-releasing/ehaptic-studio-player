# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""Preferences — global device-role config persisted to ~/.forgeplayer/preferences.json.

The user configures which physical audio device plays each *semantic* role
(Scene Audio / Haptic 1 / Haptic 2) once, via the Setup tab. Library clicks
then auto-route: Slot 1 gets Scene Audio, Slot 2 gets Haptic 1. This
eliminates the "pick the USB dongle every time" friction users hit in the
v0.0.1 baseline.

See `project_forgeplayer_multichannel_audio.md` for the channel model
and `feedback_forgeplayer_minimize_thinking.md` for the motivation.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List, Literal


_PREFS_PATH = Path.home() / ".forgeplayer" / "preferences.json"


# Audio synthesis algorithm. Mirrors restim's "Select generation algorithm"
# wizard: continuous is restim's own default ("Best for 312/2B"); pulse-based
# targets modern audio-based stereostim hardware ("Power-efficient
# waveform. Slower numbing"). One global setting; both haptic roles use
# the same algorithm in v0.0.2 since real users don't run mixed device
# families on one rig. ForgePlayer DEFAULTS TO pulse (below) — our content
# pipeline (FunscriptForge + modern stereostim) lives on pulse-based; 312/2B
# owners flip to Continuous once in Setup.
AudioAlgorithm = Literal["continuous", "pulse"]

# When a scene ships BOTH a pre-rendered sound file (.wav/.mp3) and a
# funscript for the same haptic destination, this preference is the
# tie-breaker. Default is "funscript" (see the field default below): the
# funscript is the authored intent, and once the DirectSound-default fix
# (v0.0.6) ended the USB-DAC pops, live synth played as cleanly as a
# pre-rendered file. The original v0.0.3 default was "sound" purely to
# dodge that synth-pop residue; that reason is gone. Public docs quote
# this default — keep them in step if it ever changes again.
# Per-port resolution: when only one form exists for a destination,
# play whichever exists regardless of preference (preference is a
# tie-breaker, never a filter).
ContentPreference = Literal["sound", "funscript"]

# When a screen crop-fills (panscan), which part of the frame to keep in the
# cropped dimension. "center" is the classic behavior; "top"/"bottom" back the
# crop off the opposite edge by ~1/8, so a subject anchored high or low in the
# frame isn't sliced at the very edge. Applies only when Crop is on for the
# screen (no overflow to position when letterboxed). See sync_engine's
# _CROP_ALIGN_Y for the mpv video-align-y mapping.
CropAlign = Literal["top", "center", "bottom"]

# What the Left / Right arrow keys jump by. The three time steps mirror the
# skip buttons already on Live, so the keyboard and the buttons never disagree
# about what a "skip" is; "chapter" reuses the Prev/Next chapter path, debounce
# and keyframe-target memory included, rather than seeking by hand.
ArrowSeek = Literal["5s", "10s", "30s", "chapter"]

# (value, button label, seconds). `None` seconds means "not a time jump" —
# chapter nav goes through the chapter handlers instead. Ordered as the radio
# row reads, shortest first.
ARROW_SEEK_CHOICES: List[tuple] = [
    ("5s", "5 seconds", 5.0),
    ("10s", "10 seconds", 10.0),
    ("30s", "30 seconds", 30.0),
    ("chapter", "Chapters", None),
]


def arrow_seek_seconds(value: str) -> "float | None":
    """Seconds one arrow press moves, or None for chapter navigation."""
    for name, _label, seconds in ARROW_SEEK_CHOICES:
        if name == value:
            return seconds
    return 10.0

def default_playback_screen_indices(
    screen_names: List[str], primary_name: str,
) -> List[int]:
    """First-run playback-screen selection: the PRIMARY monitor.

    On a laptop the primary screen is the built-in panel, which is the right
    place to send video by default — the user asked for exactly that. Index 0
    is only a proxy for it: Qt does not guarantee `screens()` lists the
    primary first, so matching by name is the honest way to "figure out which
    one that is".

    Falls back to `[0]` when the primary can't be identified (no name match,
    empty name), and to `[]` when there are no screens at all — an empty list
    still means "any screen", which is the safe reading with nothing to pick
    from.

    Pure and name-based so it is testable without a Qt display; the caller
    passes `QGuiApplication.primaryScreen().name()`.
    """
    if not screen_names:
        return []
    if primary_name:
        for idx, name in enumerate(screen_names):
            if name == primary_name:
                return [idx]
    return [0]


@dataclass
class Preferences:
    """User-configurable cross-session preferences.

    Fields are mpv `audio_device` identifiers (the same string a slot's
    audio-output combobox uses as its itemData). Empty string means the
    role is not yet configured.
    """

    scene_audio_device: str = ""
    # Optional second device that receives the SAME video audio as
    # scene_audio_device. Use case: drive a stim device from the video's
    # audio track when no funscript is available — music-driven scenes,
    # hypnotic content, library content stuck without scripts. Empty
    # string means feature off (no mirror spawned). Refused at launch
    # if it equals scene_audio_device (would open the same exclusive
    # handle twice).
    scene_audio_secondary_device: str = ""
    haptic1_audio_device: str = ""
    haptic2_audio_device: str = ""
    # Synthesis algorithm — see AudioAlgorithm above. Defaults to pulse:
    # ForgePlayer's content pipeline targets modern audio-based stereostim.
    audio_algorithm: AudioAlgorithm = "pulse"
    # Constant offset applied to the haptic stream's media-time. Positive
    # ms = stim leads video; negative = stim lags. Compensates for USB
    # dongle / driver / electrode-placement latency. Restim and CHPlayer
    # ship the same control under "offset [s]" — we use ms granularity.
    haptic_offset_ms: int = 0
    # Monitor roles. -1 = not set (ControlWindow uses Qt's default placement).
    control_panel_screen: int = -1
    # Which screen indices are usable for video playback.
    #
    # Defaults to [0] — Screen 1 — rather than the empty list it was through
    # v0.1.18-alpha. Empty still MEANS "any screen is fair game", and a user
    # can still clear every checkbox to get that; the problem was that empty
    # was also the FIRST-RUN state, so Setup showed nothing ticked while
    # `_screen_index_for_slot` fell through to `return slot_idx` and put the
    # video on Screen 1 anyway. The UI disagreed with what the app actually
    # did, which is the trust-breaking shape called out in
    # `feedback_forgeplayer_reporting_must_match_actual` — a first-time user
    # reasonably reads "no monitor is selected" as "playback isn't configured".
    #
    # This is a truthfulness fix, not a behaviour change: [] and [0] launch
    # identically. Slot 0 lands on screen 0 either way, and mirror slots need
    # 2+ checked screens before they get any media at all, so the one place
    # the two differ (a mirror slot's index on a 3-monitor rig) is a slot that
    # is skipped for having no media regardless.
    #
    # Existing users are unaffected: `load()` only applies a default when the
    # key is ABSENT from preferences.json, so anyone who deliberately cleared
    # every box keeps their empty list.
    playback_screen_indices: List[int] = field(default_factory=lambda: [0])
    # Which screen indices should mpv crop-fill (panscan=1.0) instead of
    # letterbox. Spirit: aspect-handling is per-monitor (each physical
    # screen has its own native aspect, e.g. 32:9 ultrawide vs 16:9
    # standard). Pre-redesign this lived as a per-slot Fill checkbox on
    # Live; the v0.0.4 redesign moves it to Setup so Live stays read-only.
    # Empty list = no screens fill (today's default).
    fill_screen_indices: List[int] = field(default_factory=list)
    # ── Monitor identity ────────────────────────────────────────────────
    # The two index lists above are POSITIONS in Qt's screen list, and a
    # position is not an identity: a display-driver restart, a sleep/wake or
    # unplugging one monitor renumbers everything after it. That cost two
    # reported bugs (2026-09-20) — video launching onto the wrong screen, and
    # an ultrawide silently losing its Crop tick and opening full-screen
    # letterboxed, because the index the tick was saved against had moved.
    #
    # These are the authoritative lists now. Each entry is an EDID-derived
    # key from `app.screens.screen_key`; the index lists are kept in step on
    # every save so an older build reading this file still finds what it
    # expects, and so a rig whose monitors report no usable EDID at all has
    # something to fall back to. `migrate_screen_keys` fills them in once,
    # from whatever is attached the first time a keyless prefs file loads.
    #
    # Empty means "not migrated yet" — NOT "no monitors selected". The
    # difference matters: an empty playback list already means "any screen",
    # so the two states have to be told apart by the flag below.
    playback_screen_keys: List[str] = field(default_factory=list)
    fill_screen_keys: List[str] = field(default_factory=list)
    screen_keys_migrated: bool = False
    # Windows only. ForgePlayer normally pins mpv's D3D11 context to an
    # NVIDIA adapter when it detects one, to dodge a confirmed, unfixed
    # access violation in AMD's D3D11 driver on teardown (mpv#14601). But
    # detection reads Windows' *display adapter* list, which reports an
    # NVIDIA GPU whether or not it is usable — and pinning the context also
    # disables mpv's fallback to another one. When that pick doesn't resolve,
    # video output never initialises and mpv plays AUDIO WITH NO PICTURE.
    #
    # This is the user-facing escape hatch for exactly that: tick it in Setup
    # and mpv chooses its own adapter, fallback intact. Surfaced as a
    # checkbox rather than a debug-log dive or an environment variable,
    # because the people who hit it are beta testers, not developers.
    force_default_gpu: bool = False
    # Vertical crop position for cropped screens — see CropAlign above.
    # One global choice (the rig's monitors share an aspect mismatch
    # pattern); default center matches the pre-v0.0.5 behavior.
    crop_align: CropAlign = "center"
    # Sound vs Funscript tie-breaker when both forms exist for a haptic
    # destination. See ContentPreference docstring above for rationale.
    # Default is "funscript": the funscript IS the authored intent, and live
    # restim synthesis plays cleanly now that the DirectSound-default fix
    # (v0.0.6) ended the USB-DAC pops/clicks that made pre-rendered sound the
    # safer pick. Users with 312/2B hardware can flip to "sound" in Preferences.
    content_preference: ContentPreference = "funscript"
    # Last library root folder the user scanned. Persisted so the Library
    # tab reopens on the same folder next launch (empty = none chosen yet).
    library_root: str = ""
    # Update-available tag the user already dismissed ("Not Now"), e.g.
    # "v0.0.16". Suppresses the automatic startup nag for THAT version only
    # — a newer tag still prompts. Empty = nothing dismissed yet. Does not
    # affect a manual "Check for updates" click (About tab), which always
    # reports the live status regardless of this field.
    dismissed_update_tag: str = ""
    # What Left / Right jump by. Default 10s: long enough to skip past
    # something, short enough that overshooting is one press back. Chapters
    # are the other useful answer but only for scenes that have them, which
    # is why they are not the default.
    arrow_key_seek: ArrowSeek = "10s"
    # Last-seen human label for each device id a role is set to, e.g.
    # "wasapi/{f52993a9-...}" -> "Speakers (Sound BlasterX G6)".
    #
    # A role keeps its device id when the hardware is absent — dropping it was
    # a data-loss bug (see _populate_role_combo). But an mpv WASAPI id is a
    # raw endpoint GUID, so the disconnected row read as
    # `wasapi/{f52993a9-e6ac-4db7-bc60-16c44b3505ca} - not connected`, which
    # tells the user nothing about WHICH dongle to plug back in. Remembering
    # the label the device had while it was present is what makes that row
    # answerable. Capped to the ids currently assigned to a role by
    # `remember_device_labels` — this is a cache, never a source of truth.
    audio_device_labels: dict = field(default_factory=dict)

    def remember_device_labels(self, known: "dict[str, str]") -> None:
        """Update the label cache from the devices visible right now.

        `known` maps device id -> description. Ids that are not currently
        assigned to any role are dropped, and an id that is assigned but is
        NOT in `known` (the device is unplugged) keeps whatever label it had —
        that is the whole point of the cache.
        """
        assigned = [
            self.scene_audio_device,
            self.scene_audio_secondary_device,
            self.haptic1_audio_device,
            self.haptic2_audio_device,
        ]
        kept: dict = {}
        for device_id in assigned:
            if not device_id:
                continue
            label = known.get(device_id) or self.audio_device_labels.get(device_id)
            if label:
                kept[device_id] = label
        self.audio_device_labels = kept

    def label_for_device(self, device_id: str) -> str:
        """The remembered description, or "" if the device was never seen."""
        return self.audio_device_labels.get(device_id, "")

    @classmethod
    def load(cls) -> "Preferences":
        try:
            data = json.loads(_PREFS_PATH.read_text(encoding="utf-8"))
        except Exception:
            return cls()
        fields = {k for k in cls.__dataclass_fields__}
        clean = {k: v for k, v in data.items() if k in fields}
        # Coerce algorithm enum: stale or hand-edited values should fall
        # back to default rather than crash the synth at launch time.
        if clean.get("audio_algorithm") not in ("continuous", "pulse"):
            clean.pop("audio_algorithm", None)
        # Same coercion for content_preference. Default is "funscript".
        if clean.get("content_preference") not in ("sound", "funscript"):
            clean.pop("content_preference", None)
        # Coerce crop_align enum. Default is "center".
        if clean.get("crop_align") not in ("top", "center", "bottom"):
            clean.pop("crop_align", None)
        # Same for the arrow-key step. A hand-edited or stale value must fall
        # back to the default rather than make every arrow press a no-op.
        if clean.get("arrow_key_seek") not in (
            c[0] for c in ARROW_SEEK_CHOICES
        ):
            clean.pop("arrow_key_seek", None)
        # The label cache is a cache — anything but a str->str mapping is
        # dropped rather than trusted into the UI.
        labels = clean.get("audio_device_labels")
        if not isinstance(labels, dict):
            clean.pop("audio_device_labels", None)
        else:
            clean["audio_device_labels"] = {
                k: v for k, v in labels.items()
                if isinstance(k, str) and isinstance(v, str)
            }
        # Stale `haptic2_fallback` keys from pre-cascade prefs files are
        # silently dropped — the cascade is now policy, no user pick.
        clean.pop("haptic2_fallback", None)
        # Coerce offset to int and clamp to safety range.
        if "haptic_offset_ms" in clean:
            try:
                clean["haptic_offset_ms"] = max(-500, min(500, int(clean["haptic_offset_ms"])))
            except (TypeError, ValueError):
                clean.pop("haptic_offset_ms", None)
        return cls(**clean)

    def migrate_screen_keys(self, screens) -> bool:
        """Capture monitor identities for index lists saved before keys.

        Runs once, against whatever is attached at that moment — which is the
        only interpretation of an old index that can be made honestly. A
        monitor the user configured but has since unplugged loses its tick;
        guessing which physical screen an old index meant would be worse.

        Returns True if anything changed (caller decides whether to save).
        """
        from app.screens import keys_for_indices  # noqa: PLC0415 — avoid Qt at import

        if self.screen_keys_migrated:
            return False
        self.playback_screen_keys = keys_for_indices(
            self.playback_screen_indices, screens)
        self.fill_screen_keys = keys_for_indices(
            self.fill_screen_indices, screens)
        self.screen_keys_migrated = True
        return True

    def set_playback_screens(self, indices, screens) -> None:
        """Record a Setup pick as both an identity and a position."""
        from app.screens import keys_for_indices  # noqa: PLC0415

        self.playback_screen_indices = list(indices)
        self.playback_screen_keys = keys_for_indices(indices, screens)
        self.screen_keys_migrated = True

    def set_fill_screens(self, indices, screens) -> None:
        """Record a Setup Crop pick as both an identity and a position."""
        from app.screens import keys_for_indices  # noqa: PLC0415

        self.fill_screen_indices = list(indices)
        self.fill_screen_keys = keys_for_indices(indices, screens)
        self.screen_keys_migrated = True

    def resolve_playback_screens(self, screens) -> List[int]:
        """Which positions in TODAY's screen list should play video."""
        return self._resolve(
            self.playback_screen_keys, self.playback_screen_indices, screens)

    def resolve_fill_screens(self, screens) -> List[int]:
        """Which positions in TODAY's screen list should crop-fill."""
        return self._resolve(
            self.fill_screen_keys, self.fill_screen_indices, screens)

    @staticmethod
    def _resolve(keys, indices, screens) -> List[int]:
        from app.screens import indices_for_keys  # noqa: PLC0415

        if keys:
            return indices_for_keys(keys, screens)
        # Not migrated (or every saved monitor reported no usable identity).
        # Fall back to the stored positions, clamped to what is attached.
        return [i for i in indices if 0 <= i < len(screens)]

    def save(self) -> None:
        """Write preferences to disk. Best-effort — a failure here should
        never break the app (the in-memory copy still works for this
        session)."""
        try:
            _PREFS_PATH.parent.mkdir(parents=True, exist_ok=True)
            _PREFS_PATH.write_text(
                json.dumps(asdict(self), indent=2), encoding="utf-8"
            )
        except Exception:
            pass

    @staticmethod
    def path() -> Path:
        return _PREFS_PATH
