# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""Catalog dataclasses — what the scanner emits per scene folder.

A `SceneCatalogEntry` is the classification of one scene folder. It contains:
  - Detected video variants (possibly multiple: 4K original, Topaz-upscaled, ultrawide-cropped, etc.)
  - Detected audio tracks (possibly multiple with mismatched stems)
  - Detected funscript sets (possibly multiple when a folder has edit-variants)
  - Detected subtitles
  - Detected per-scene preset JSON
  - Computed device-generation support
  - Computed ambiguity flag (true → select picker must appear)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from app.library.channels import DeviceGeneration


# Resolution preference ranks — lower is better. Used by VideoVariant
# ordering and by the ambiguity check to decide when two variants are
# "equally valid" defaults.
VIDEO_RESOLUTION_RANK: dict[str, int] = {
    "4k": 0,
    "1440p": 1,
    "1080p": 2,
    "720p": 3,
    "480p": 4,
}


@dataclass(frozen=True)
class VideoVariant:
    """One video file in a scene folder, classified by filename tags.

    Filename-tag parsing is best-effort and fast (no ffprobe). The `tags`
    field captures human-readable hints like '4k60', 'ultrawide', 'iris3'
    for UI badging and for the default-variant picker algorithm.
    """
    path: str
    tags: frozenset[str] = frozenset()
    """Lower-case normalized tags extracted from the filename: resolution
    ('1080p', '4k60'), aspect ('ultrawide', 'cropped'), upscaler ('iris3',
    'chf3', 'topaz', 'rhea')."""

    @property
    def filename(self) -> str:
        return Path(self.path).name

    @property
    def is_upscaled(self) -> bool:
        return bool(self.tags & {"iris", "iris3", "chf", "chf3", "topaz", "rhea", "proteus", "nyx"})

    @property
    def is_aspect_variant(self) -> bool:
        """True for ultrawide-cropped or otherwise aspect-remapped variants."""
        return bool(self.tags & {"ultrawide", "cropped"})

    @property
    def preference_tier(self) -> tuple[int, int, int]:
        """Tuple identifying this variant's default-pick tier (lower is
        preferred). Two variants with the same tier are genuinely
        interchangeable defaults and their coexistence is what triggers
        scene ambiguity — not mere file multiplicity.

        Order: (is_aspect_variant, is_upscaled, resolution_rank).
        """
        res_rank = 99
        for tag in self.tags:
            if tag in VIDEO_RESOLUTION_RANK:
                res_rank = min(res_rank, VIDEO_RESOLUTION_RANK[tag])
        return (int(self.is_aspect_variant), int(self.is_upscaled), res_rank)


@dataclass(frozen=True)
class AudioVariant:
    """One audio file in a scene folder. Stem-match to the scene's main video
    is recorded so the select picker can surface mismatched-stem tracks
    ('alternate audio' from a different contributor, etc.)."""
    path: str
    stem_matches_main_video: bool = False
    descriptor: str = ""
    """Human-readable hint extracted from the filename — the tail after the
    main stem, if any. Examples: '_Emily's Audio', '-beats', '-estim-audio',
    'By Fb'. Empty string if the filename is just the scene stem."""

    @property
    def filename(self) -> str:
        return Path(self.path).name


@dataclass
class FunscriptSet:
    """One group of funscripts sharing the same base stem AND station.

    A scene folder commonly has ONE set. Folders with edit-variants (like
    Magik's original vs `[E-Stim & Popper Edit]`) have two or more sets, and a
    `.forge` bundle has one per station it was rendered for — a current
    FunscriptForge export ships nine. Each set maps channel name → funscript
    file path.

    The `main_path` is the base `.funscript` (no channel suffix) if present.
    The `channels` dict holds every other channel variant, keyed by channel
    name (e.g. `'alpha'`, `'pulse_frequency'`, `'alpha-prostate'`).
    """
    base_stem: str
    main_path: str | None = None
    channels: dict[str, str] = field(default_factory=dict)
    """Channel name → file path. Channel name is the suffix without the
    leading dot, e.g. 'alpha', 'beta', 'pulse_frequency', 'alpha-prostate'."""
    station: str = ""
    """Which device station rendered this set — `'estim3p'`, `'focstim'`,
    `'tcode'`, … (see `app.library.channels.STATIONS`), or `''` for a loose
    folder of funscripts that names no station.

    A set belongs to ONE station because a channel NAME stopped identifying a
    file: `estim3p`, `focstim` and `focstim4p` all emit `alpha`/`beta`/`volume`/
    `frequency`/`pulse_*` with different clamping. Grouping on the stem alone
    let them overwrite each other — a current bundle's 39 funscripts read as
    18, and the experimental station won by alphabetical accident
    (`project_forgeplayer_station_collapse`)."""

    @property
    def key(self) -> str:
        """Stable identity for this set — what pickers and pins key on.

        The stem alone is NOT identity: three e-stim stations share it. `':'`
        is illegal in a Windows filename, so a key can never be mistaken for
        one of the paths it groups."""
        return f"{self.station}:{self.base_stem}" if self.station else self.base_stem

    @property
    def station_label(self) -> str:
        """`'FOC-Stim · 4-phase (experimental)'`, or `''` when no station."""
        from app.library.channels import station_display
        return station_display(self.station) if self.station else ""

    @property
    def display_label(self) -> str:
        """What a picker shows: the stem, qualified by the station when there
        is one. The station is never hidden — which set is playing decides
        which clamping reaches the user's rig."""
        label = self.station_label
        return f"{self.base_stem}  —  {label}" if label else self.base_stem

    @property
    def is_experimental_station(self) -> bool:
        """True when FunscriptForge marks this station's device limits
        unverified. Drives the picker's warning styling."""
        from app.library.channels import station_info
        info = station_info(self.station) if self.station else None
        return bool(info and info.experimental)

    @property
    def is_stim_playable(self) -> bool:
        """True when ForgePlayer can actually DELIVER this set to hardware.

        Two conditions, and the second is the one that bites: the station has
        to be an e-stim set the synth understands, AND its transport has to be
        one this app owns. Only the audio transport is wired, so of the three
        e-stim stations a bundle ships, only `estim3p` can leave the machine —
        FOC-Stim speaks serial. Offering the other two would not silently fail;
        it would play their hotter-clamped channels out of the audio dongle.

        A station-less set (every loose funscript ForgePlayer has ever played)
        is playable by definition: it came from the audio path to begin with.
        """
        from app.library.channels import is_estim_station, station_is_deliverable
        if not self.station:
            return True
        return is_estim_station(self.station) and station_is_deliverable(self.station)

    @property
    def representative_path(self) -> str | None:
        """One concrete file that identifies this set — for reporting where
        the stim came from, and for rebuilding the set from a pin.

        A set is several files sharing a folder, and the FOLDER is the part
        that identifies it. For a station's set that means a CHANNEL file:
        `main_path` may be the bundle's shared top-level `motion.funscript`,
        which every station's set borrows as its L0 track, so reporting it
        would name the same file for all nine stations and tell the user
        nothing about which one is playing. A station-less set has no channel
        folder to point at, so its own main track is the better answer — and
        an e-stim export browsed in from elsewhere is often all channels and
        no main, which is why the fallback runs both ways.
        """
        chan = next(
            (self.channels[c] for c in sorted(self.channels) if self.channels[c]),
            None,
        )
        if self.station:
            return chan or self.main_path
        return self.main_path or chan

    @property
    def has_prostate(self) -> bool:
        return any(ch.endswith("-prostate") for ch in self.channels)

    @property
    def has_generation_variants(self) -> bool:
        """True when the set contains generation-modifier-suffixed channels
        (-2b / -stereostim / -foc-stim). These mark the scripter's explicit
        per-generation variants and trigger scene ambiguity — the user may
        need to pick which generation's encoding to use at select time."""
        from app.library.channels import has_generation_variants
        return has_generation_variants(set(self.channels))

    @property
    def all_channels(self) -> set[str]:
        """Every channel name present, including '' for the main funscript."""
        out: set[str] = set(self.channels)
        if self.main_path is not None:
            out.add("")
        return out

    @property
    def supported_generations(self) -> set[DeviceGeneration]:
        from app.library.channels import device_generations_for_set
        return device_generations_for_set(self.all_channels)


@dataclass(frozen=True)
class SubtitleTrack:
    """One subtitle file alongside the scene."""
    path: str
    language: str = "unknown"
    """Language tag extracted from filename pattern `{stem}.{lang}.srt`,
    e.g. 'en', 'es', 'fr'. Defaults to 'unknown' when no tag is parseable
    (e.g. plain `{stem}.srt`)."""

    @property
    def filename(self) -> str:
        return Path(self.path).name


@dataclass
class SceneCatalogEntry:
    """A classified scene folder — the scanner's per-folder output.

    This is the library's source of truth for one scene until the user pins
    choices via the select picker, at which point the pinned choices are
    written to `~/.forgeplayer/pins/` (see `app.library.pins`).
    """
    folder_path: str
    """Absolute path to the scene folder."""
    name: str
    """Display name for the Library card — derived from the folder name."""

    videos: list[VideoVariant] = field(default_factory=list)
    """All video files in the folder, ordered by default-pick preference
    (scanner's heuristic: highest-resolution non-upscaled non-aspect-variant
    first, then fallbacks)."""

    audio_tracks: list[AudioVariant] = field(default_factory=list)
    """All audio files in the folder. Stem-matched ones first, then
    mismatched-stem 'alternate' tracks."""

    funscript_sets: list[FunscriptSet] = field(default_factory=list)
    """All funscript groups. One set in the common case; 2+ when the folder
    has edit-variants."""

    subtitles: list[SubtitleTrack] = field(default_factory=list)

    archives: list[str] = field(default_factory=list)
    """Paths to `.zip` / `.7z` archives found in the folder (typically
    `{stem}.funscript.zip`). Scanner does not auto-extract in alpha; the
    UI can offer a one-click extract."""

    preset_path: str | None = None
    """Path to a legacy `{base_stem}.forgeplayer.json` sidecar if one is still
    present in the folder. Detection only — nothing writes these any more
    (pins moved to `~/.forgeplayer/pins/`); recording it keeps the scanner from
    mistaking a leftover sidecar for media."""

    bundle_path: str | None = None
    """Path to a FunscriptForge export bundle (`<stem>.forge` zip / dir, or
    `<stem>.output/` folder) sitting in this scene folder. The scanner skips a
    bundle's *contents* (they're packaged, not loose), so a folder that only
    carries its haptics inside a bundle scans as video-only. When set AND the
    folder has no loose funscript sets, activation imports the bundle via
    `bundle_importer.load_bundle` so the card plays WITH its e-stim channels —
    grafted onto the user's own loose video variants."""

    is_video_only: bool = False
    """True for a STANDALONE-VIDEO card: a video (or same-name render group)
    with no funscript / bundle / e-stim sound. These are hidden from the curated
    'Videos with Funscripts' view and surface only under the 'Videos' / 'All'
    library filters — the player can still play them, they just aren't haptic
    scenes. See `has_haptics`."""

    @property
    def has_haptics(self) -> bool:
        """True when this scene carries something to play on a device — a
        funscript set, an export bundle, or a pre-rendered e-stim sound. The
        inverse of a pure standalone-video card."""
        if self.funscript_sets or self.bundle_path:
            return True
        # An e-stim sound that formed the card counts; plain music on a
        # video-only card does not (that card is flagged is_video_only).
        return bool(self.audio_tracks) and not self.is_video_only

    @property
    def default_video(self) -> VideoVariant | None:
        """First entry in self.videos — the scanner's default-pick."""
        return self.videos[0] if self.videos else None

    @property
    def thumbnail_video(self) -> VideoVariant | None:
        """Video to grab the card THUMBNAIL from. Prefers a standard-aspect
        render — an ultrawide/cropped frame makes a poor, letterboxed thumbnail —
        falling back to the default pick when only aspect variants exist."""
        for v in self.videos:
            if not v.is_aspect_variant:
                return v
        return self.default_video

    @property
    def default_audio(self) -> AudioVariant | None:
        return self.audio_tracks[0] if self.audio_tracks else None

    @property
    def default_funscript_set(self) -> FunscriptSet | None:
        return self.funscript_sets[0] if self.funscript_sets else None

    @property
    def supported_generations(self) -> set[DeviceGeneration]:
        """Union of generations supported by any funscript set in this scene."""
        out: set[DeviceGeneration] = set()
        for fset in self.funscript_sets:
            out |= fset.supported_generations
        return out

    @property
    def has_prostate(self) -> bool:
        return any(fset.has_prostate for fset in self.funscript_sets)

    # ── Per-group "needs user choice" flags ──────────────────────────────────
    #
    # These drive the select picker. The rule is: ask the user only when the
    # scene contains genuinely different content that the player can't
    # disambiguate from device/wall configuration alone. Mere size differences
    # (resolution tags) are wall-automatic and don't warrant a picker.

    @property
    def needs_funscript_set_choice(self) -> bool:
        """True when the user must pick between funscript sets ForgePlayer can
        actually PLAY — edit-variants (Magik-style), or, once more than one
        transport exists, which device station drives the rig.

        Counts only `is_stim_playable` sets, because a question with one
        possible answer is not a question. A current `.forge` carries nine
        stations and exactly one of them (estim3p, the audio-driven set) has
        a transport this app owns, so asking would mean opening a modal with
        a single radio button on every activation. The other stations are not
        hidden — they are what the Stations tab is being built to configure,
        and this reopens by itself the moment a second transport lands."""
        return len([f for f in self.funscript_sets if f.is_stim_playable]) > 1

    @property
    def needs_generation_variant_choice(self) -> bool:
        """True when at least one funscript set contains generation-modifier
        suffixed channels (-stereostim, -2b, -foc-stim). The user must pick
        which encoding to route to their device."""
        return any(fset.has_generation_variants for fset in self.funscript_sets)

    @property
    def needs_audio_choice(self) -> bool:
        """True when there are 2+ audio files — the player can't pick one
        automatically without user input (mismatched stems, alt contributors,
        hard/soft variants, etc.)."""
        return len(self.audio_tracks) > 1

    @property
    def needs_video_choice(self) -> bool:
        """True whenever the scene has 2+ video variants — the user picks the
        one to play on the Library page (user decision 2026-07-07: "let me
        select the best available"). The picker pre-selects the scanner's
        best-pick (videos[0]), so it's a one-click confirm in the common case,
        and the choice pins so it won't re-prompt for that scene.

        Previously this only fired when upscaler states differed, treating
        resolution-only differences (4K vs 1080p) as wall-automatic — but the
        user wants to choose the source quality explicitly, so any multi-variant
        scene now prompts.
        """
        return len(self.videos) >= 2

    @property
    def needs_subtitle_choice(self) -> bool:
        """True when there are 2+ subtitle tracks (multiple languages).
        Picker lets user pick language or None."""
        return len(self.subtitles) > 1

    @property
    def is_ambiguous(self) -> bool:
        """True when the select picker must be shown at tap time — union of
        all per-group 'needs choice' flags."""
        return (
            self.needs_funscript_set_choice
            or self.needs_generation_variant_choice
            or self.needs_audio_choice
            or self.needs_video_choice
            or self.needs_subtitle_choice
        )

    @property
    def is_playable(self) -> bool:
        """True when the folder has playable media — a video or an audio file.

        Funscript sets are not required: a folder with an estim-audio mp3
        (pre-rendered) is playable even if no `.funscript` is present.

        Archives (`.funscript.zip`) do NOT count. Zipped funscripts are
        inert from ForgePlayer's perspective — the user is expected to
        unzip them before adding to the library. ForgePlayer is a player,
        not an unzip utility.

        A FunscriptForge export bundle (`bundle_path`) also makes a folder
        playable on its own: even with no loose media, the bundle carries a
        relinkable video + e-stim channels (loaded lazily on activation).
        """
        return bool(self.videos) or bool(self.audio_tracks) or bool(self.bundle_path)
