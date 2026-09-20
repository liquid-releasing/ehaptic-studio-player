# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""Funscript channel taxonomy and device-generation classification.

ForgePlayer at its core plays funscripts (see `project_forgeplayer_core_model.md`).
Each funscript file carries one channel of intent for one device generation. This
module defines the taxonomy used everywhere: which filename suffixes map to which
channels, which channels belong to which device generation, and how to classify
a funscript filename into (base_stem, channel, generation, is_prostate).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum


class DeviceGeneration(str, Enum):
    """Broad categories of haptic devices the user might own.

    A scene is 'ready for' a generation if the folder contains the funscripts
    that generation needs. Stored as strings for clean JSON serialization.
    """

    MECHANICAL = "mechanical"
    """Linear actuators / strokers — OSR2, Keon, Handy, Launch. Uses the main
    `.funscript` file (and optionally multi-axis `.roll/.pitch/.twist/...`)."""

    SIMPLE_2B = "2b"
    """Legacy 2-pad simple estim. Uses the main `.funscript` as intensity."""

    STEREOSTIM = "stereostim"
    """2-channel estim (alpha + beta). Needs `.alpha.funscript` + `.beta.funscript`."""

    FOC_STIM = "foc_stim"
    """3-phase FOC-stim (newest). Needs `.alpha` + `.beta` + `.pulse_frequency`
    at minimum. Full parameter set also includes pulse_rise_time, pulse_width,
    volume, frequency."""

    MULTI_AXIS = "multi_axis"
    """Orthogonal to haptic generations — multi-axis motion data (pitch, roll,
    twist, surge, sway) for SR6-style devices or VR alignment."""


# ── Channel suffix definitions ────────────────────────────────────────────────
#
# Filename pattern:  {base_stem}.{channel_suffix}.funscript
#  - Main (no suffix): {base_stem}.funscript
#  - Channel suffix examples:
#      .alpha, .beta                                 (stereostim)
#      .pulse_frequency, .pulse_rise_time, .pulse_width,
#      .volume, .frequency                           (FOC-stim parameters)
#      .roll, .pitch, .twist, .surge, .sway          (multi-axis)
#      .alpha-prostate, .beta-prostate, .volume-prostate  (prostate side-chain)


# Canonical channel sets, aligned with restim's recognized filenames
# (see docs/architecture/restim-channels.md and memory
# reference_restim_canonical_channels.md for the authoritative list).

# Channels that signal stereostim (2-channel position-driven estim)
STEREOSTIM_CHANNELS = frozenset({"alpha", "beta"})

# Channels that are specifically FOC-stim parameters (indicate the newer
# full FOC-stim parameter set is present — includes 3-phase gamma position
# and all four pulse parameters restim knows).
FOC_STIM_CHANNELS = frozenset({
    "gamma",
    "pulse_frequency", "pulse_rise_time", "pulse_width", "pulse_interval_random",
    "volume", "frequency",
})

# 4-phase electrode intensity channels (FOCSTIM_FOUR_PHASE hardware).
# Orthogonal to STEREOSTIM/FOC_STIM — either the scripter authored
# explicit 4-phase files (e1..e4) OR 3-phase gets derived to 4-phase
# inside restim via abc_to_e1234().
FOUR_PHASE_ELECTRODE_CHANNELS = frozenset({"e1", "e2", "e3", "e4"})

# Vibration motor channels (Lovense-style dual-motor devices).
VIBRATION_1_CHANNELS = frozenset({
    "vib1_frequency", "vib1_strength",
    "vib1_left_right_bias", "vib1_up_down_bias", "vib1_random",
})
VIBRATION_2_CHANNELS = frozenset({
    "vib2_frequency", "vib2_strength",
    "vib2_left_right_bias", "vib2_up_down_bias", "vib2_random",
})
VIBRATION_CHANNELS = VIBRATION_1_CHANNELS | VIBRATION_2_CHANNELS

# Multi-axis spatial channels (SR6-class mechanical hardware / VR alignment).
# NOT consumed by restim — handled by separate downstream tooling.
MULTI_AXIS_CHANNELS = frozenset({"roll", "pitch", "twist", "surge", "sway"})

# Sub-channel modifiers — appended to channel names to indicate routing
# or generation-targeting.
#
# Routing modifier:
#   -prostate   → prostate-side electrode pair (secondary routing)
#
# Generation modifiers (which device generation this funscript targets):
#   -2b         → legacy 2b simple estim. Edger's tooling does NOT emit these;
#                 they're community-authored scripts targeting legacy hardware.
#   -stereostim → stereostim-generation (2-channel). Differentiates from the
#                 plain unsuffixed channel, which typically defaults to FOC-stim.
#   -foc-stim   → FOC-stim-generation (3-phase, newest). Explicitly marked
#                 when a scripter wants to disambiguate from `-stereostim`.
#
# Unsuffixed channels (plain `.alpha.funscript`) are the scripter's primary
# / default encoding, usually FOC-stim-compatible since that's the latest.
_ROUTING_MODIFIERS = frozenset({"prostate"})
_GENERATION_MODIFIERS = frozenset({"2b", "stereostim", "foc-stim"})

_MODIFIER_TO_GENERATION: dict[str, "DeviceGeneration"] = {
    # Populated after DeviceGeneration is defined, via _init_modifier_map()
}


# Regex to extract (base_stem, channel_core, subchannel) from a filename stem.
# channel_core is the recognized channel name; subchannel is an optional
# routing or generation modifier.
#
# Channel list is aligned with restim's canonical names — see the
# architecture doc at docs/architecture/restim-channels.md. Multi-axis
# (roll/pitch/...) are NOT restim-consumed but appear here because they're
# real filenames in the ecosystem for SR6-class hardware.
_CHANNEL_PATTERN = re.compile(
    r"""
    ^(?P<base>.+?)                                 # base stem (non-greedy)
    \.(?P<channel_core>
        # Vibration motors (restim) — longest patterns first
        vib1_frequency | vib1_strength | vib1_left_right_bias
      | vib1_up_down_bias | vib1_random
      | vib2_frequency | vib2_strength | vib2_left_right_bias
      | vib2_up_down_bias | vib2_random
        # Pulse parameters (restim)
      | pulse_frequency | pulse_rise_time | pulse_width
      | pulse_interval_random
        # Frequency / volume (restim)
      | frequency | volume
        # Position (restim 3-phase)
      | alpha | beta | gamma
        # 4-phase electrode intensity (restim)
      | e1 | e2 | e3 | e4
        # Multi-axis spatial (not restim — other tools)
      | roll | pitch | twist | surge | sway
    )
    (?:-(?P<subchannel>prostate|stereostim|foc-stim|2b))?  # optional modifier
    $
    """,
    re.VERBOSE,
)


@dataclass(frozen=True)
class ChannelInfo:
    """Classification of a single funscript filename."""
    base_stem: str
    """Everything before the channel suffix. For `Euphoria.alpha.funscript`,
    base_stem is 'Euphoria'. For plain `Euphoria.funscript`, base_stem is
    also 'Euphoria' (channel is empty)."""
    channel: str
    """The full channel name as it appears in the filename suffix, or '' for
    the main (no-suffix) funscript. Includes any subchannel modifier — e.g.
    'alpha-prostate' or 'volume-stereostim'."""
    channel_core: str
    """The channel name WITHOUT any subchannel modifier — e.g. 'alpha' for
    'alpha-prostate', 'volume' for 'volume-stereostim'. Same as `channel`
    when no modifier is present. Empty for the main funscript."""
    subchannel: str
    """The modifier attached to the channel, or '' if none. Currently one
    of: 'prostate', 'stereostim', '2b', 'foc-stim'."""
    is_prostate: bool
    """True when subchannel == 'prostate'."""
    is_generation_modifier: bool
    """True when the subchannel is a generation qualifier (-2b, -stereostim,
    -foc-stim) — meaning the scripter explicitly tagged this file as
    targeting a specific device generation. A set containing generation-
    modified channels signals that the user can CHOOSE between generation-
    specific encodings, which is the primary trigger for scene ambiguity
    in `SceneCatalogEntry.is_ambiguous`."""
    generations: frozenset[DeviceGeneration]
    """Which device generations this channel contributes to. A single file
    can contribute to multiple (e.g. `.alpha.funscript` contributes to both
    stereostim AND foc_stim). When `is_generation_modifier` is True, this
    set narrows to just the tagged generation."""


def classify_funscript_channel(filename: str) -> ChannelInfo:
    """Classify one funscript filename into its base stem, channel, and generations.

    Accepts either a bare filename (`Euphoria.alpha.funscript`) or a path. The
    `.funscript` extension is stripped before analysis.

    The main `.funscript` file (no channel suffix) is classified as
    MECHANICAL + SIMPLE_2B — it's the funscript that both classes of device
    consume directly.

    Channels with a recognized subchannel modifier (`-prostate`, `-stereostim`)
    contribute to the same generation as their non-modified counterpart,
    with the relevant flag set so the scanner can surface side-channel
    badges and the select picker can present them as routing options.
    """
    # Strip the .funscript extension
    stem = filename
    if stem.endswith(".funscript"):
        stem = stem[: -len(".funscript")]

    # Strip any directory portion
    stem = stem.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]

    match = _CHANNEL_PATTERN.match(stem)
    if not match:
        # No recognized channel suffix → main funscript
        return ChannelInfo(
            base_stem=stem,
            channel="",
            channel_core="",
            subchannel="",
            is_prostate=False,
            is_generation_modifier=False,
            generations=frozenset({
                DeviceGeneration.MECHANICAL,
                DeviceGeneration.SIMPLE_2B,
            }),
        )

    base = match.group("base")
    core = match.group("channel_core")
    sub = match.group("subchannel") or ""
    full_channel = f"{core}-{sub}" if sub else core

    # Default generations inferred from the channel core
    gens: set[DeviceGeneration] = set()
    if core in STEREOSTIM_CHANNELS:
        gens.add(DeviceGeneration.STEREOSTIM)
        gens.add(DeviceGeneration.FOC_STIM)  # FOC-stim also uses alpha+beta
    if core in FOC_STIM_CHANNELS:
        # Gamma / pulse_* / frequency / volume are FOC-stim parameters
        gens.add(DeviceGeneration.FOC_STIM)
    if core in FOUR_PHASE_ELECTRODE_CHANNELS:
        # e1..e4 go to 4-phase FOC-stim hardware
        gens.add(DeviceGeneration.FOC_STIM)
    if core in VIBRATION_CHANNELS:
        # vib1/2_* — vibration motor (Lovense etc.); doesn't map to the
        # estim generations, no DeviceGeneration added. Still classified
        # so the scanner can surface vibration-channel badges later.
        pass
    if core in MULTI_AXIS_CHANNELS:
        gens.add(DeviceGeneration.MULTI_AXIS)

    # Generation-modifier suffixes NARROW the generation set to just the
    # tagged generation. For example, `volume-stereostim` is volume
    # specifically for stereostim-generation playback, not FOC-stim.
    is_gen_modifier = sub in _GENERATION_MODIFIERS
    if is_gen_modifier:
        target_gen = {
            "2b":         DeviceGeneration.SIMPLE_2B,
            "stereostim": DeviceGeneration.STEREOSTIM,
            "foc-stim":   DeviceGeneration.FOC_STIM,
        }[sub]
        gens = {target_gen}

    return ChannelInfo(
        base_stem=base,
        channel=full_channel,
        channel_core=core,
        subchannel=sub,
        is_prostate=(sub == "prostate"),
        is_generation_modifier=is_gen_modifier,
        generations=frozenset(gens),
    )


def has_generation_variants(channel_names: set[str]) -> bool:
    """True when the set of channel names includes any generation-modifier
    suffix (-2b, -stereostim, -foc-stim). Used by the scanner to detect
    scenes where the scripter provided device-generation-specific variants
    and the user may need to pick at select time."""
    for ch in channel_names:
        if not ch:
            continue
        # Split on last '-' to find a potential subchannel; cheap check
        for mod in _GENERATION_MODIFIERS:
            if ch.endswith(f"-{mod}"):
                return True
    return False


def device_generations_for_set(channels_present: set[str]) -> set[DeviceGeneration]:
    """Compute the generations a funscript set fully supports.

    Input: the set of channel names (without the leading `.`) present in a
    FunscriptSet, including `""` for the main funscript. Channel names may
    include subchannel modifiers (e.g. 'alpha-prostate', 'volume-stereostim').

    A generation is supported when its *required* channels are all present,
    counting subchannel-modified variants as providing the same core channel:

    - MECHANICAL / SIMPLE_2B: main `""` is enough.
    - SIMPLE_2B (explicit): any channel with `-2b` suffix.
    - STEREOSTIM: needs both `alpha` and `beta` core (plain or modified), OR
      explicit `-stereostim`-suffixed channels present.
    - FOC_STIM: needs `alpha` + `beta` + at least one FOC-stim parameter
      channel (plain or with `-foc-stim` suffix). Partial FOC-stim is
      downgraded to plain stereostim. Explicit `-foc-stim` suffix also
      counts.
    - MULTI_AXIS: any of the 5 multi-axis channels (plain or modified).
    """
    supported: set[DeviceGeneration] = set()

    def _has_core(core: str) -> bool:
        """True when any channel has this core (plain or subchannel-modified)."""
        if core in channels_present:
            return True
        return any(
            ch.startswith(f"{core}-") for ch in channels_present if ch
        )

    def _has_any_of(cores: frozenset[str]) -> bool:
        return any(_has_core(c) for c in cores)

    has_main = "" in channels_present
    has_alpha = _has_core("alpha")
    has_beta = _has_core("beta")
    has_foc_param = _has_any_of(FOC_STIM_CHANNELS)
    has_multi = _has_any_of(MULTI_AXIS_CHANNELS)

    # Explicit generation-suffix signals
    has_2b_suffix = any(ch.endswith("-2b") for ch in channels_present if ch)
    has_stereostim_suffix = any(ch.endswith("-stereostim") for ch in channels_present if ch)
    has_foc_stim_suffix = any(ch.endswith("-foc-stim") for ch in channels_present if ch)

    if has_main:
        supported.add(DeviceGeneration.MECHANICAL)
        supported.add(DeviceGeneration.SIMPLE_2B)
    if has_2b_suffix:
        supported.add(DeviceGeneration.SIMPLE_2B)
    if has_alpha and has_beta:
        supported.add(DeviceGeneration.STEREOSTIM)
    if has_stereostim_suffix:
        supported.add(DeviceGeneration.STEREOSTIM)
    if (has_alpha and has_beta and has_foc_param) or has_foc_stim_suffix:
        supported.add(DeviceGeneration.FOC_STIM)
    if has_multi:
        supported.add(DeviceGeneration.MULTI_AXIS)

    return supported


# Device-generation display badges for Library cards.
# Short text labels — see `project_forgeplayer_folder_heuristics.md` for the
# rationale (text over emojis for clarity and Windows-safety).
GENERATION_BADGES: dict[DeviceGeneration, str] = {
    DeviceGeneration.MECHANICAL: "m•",
    DeviceGeneration.SIMPLE_2B:  "2b•",
    DeviceGeneration.STEREOSTIM: "s•",
    DeviceGeneration.FOC_STIM:   "foc•",
    DeviceGeneration.MULTI_AXIS: "mx•",
}


# ── Stations (which device a bundle's channel set was rendered FOR) ───────────
#
# A `.forge` bundle is station-organized: `stations/<id>/<stem>.<channel>.funscript`
# (the loose `<stem>.output/` tree uses the friendly folder names instead).
#
# This dimension used to be ignorable, because a channel name identified a file.
# It stopped doing so when FOC-Stim shipped: `estim3p`, `focstim` and `focstim4p`
# ALL write `alpha`, `beta`, `volume`, `frequency`, `pulse_frequency`,
# `pulse_rise_time` and the `-prostate` set — same names, different content, one
# clamped for restim and the others for FOC-Stim hardware. Read the channel from
# the filename alone and the last folder walked wins, silently. So a funscript is
# identified by (station, channel), and a set belongs to ONE station.
#
# Mirrors `forge/polish.py::STATIONS` in FunscriptForge (the authority) and
# `forgeassembler_core/channels.py::STATION_FOLDER`.


class StationKind(str, Enum):
    """What kind of hardware a station renders for — the thing to branch on,
    never the station id (`feedback_branch_on_capability_not_id`)."""

    ESTIM = "estim"
    """Electro-stim channel sets ForgePlayer synthesises to audio. This is the
    player's core path: alpha/beta position + volume/frequency/pulse params."""

    MULTI_AXIS = "multi_axis"
    """TCode multi-axis (pitch/roll/twist/surge/sway) for OSR2/SR6-class
    hardware. ForgePlayer doesn't drive it; its L0 track duplicates the
    bundle's top-level `motion.funscript`."""

    STROKER = "stroker"
    """One clamped L0 stroke file for a specific toy (Handy, OSSM, Lovense,
    Vacuglide). Not an e-stim set — nothing for the synth to play."""

    SHAKER = "shaker"
    """Tactile transducer envelope (Bass Shaker). Not yet routed."""


@dataclass(frozen=True)
class StationInfo:
    id: str
    label: str
    sublabel: str = ""
    kind: StationKind = StationKind.STROKER
    audio_driven: bool = False
    """True when the station is played by SYNTHESISING ITS CHANNELS TO AUDIO
    and sending them out a sound device — which is the only transport
    ForgePlayer owns today.

    Mirrors `stim_audio` on FunscriptForge's Station, and FunscriptForge says
    why: restim plays the alpha/beta pair out of the sound card as a stereo
    control signal, which is the entire reason a stim WAV exists, while
    "FOC-Stim speaks its own protocol and reads the channel funscripts
    directly". So a station is two things — a channel set AND a transport —
    and exactly one of the nine is a transport this app can drive. The rest
    are readable, not yet playable; see `is_deliverable`."""

    ember: str = "#9ba3c4"
    """The station's accent colour, mirrored from FunscriptForge's
    `polishDevices.js`. Carried here so a station looks like the SAME device
    in both apps — a user who polished for FOC-Stim in the forge should
    recognise it on sight in the player."""

    glyph: str = "estim"
    """Which shape represents this station: `estim`, `stroker-1ax`,
    `stroker-multi`, `shaker`, `screen`. Four shapes cover all nine
    FunscriptForge stations, which is the point — a glyph names the CLASS of
    device, the label names the device."""

    experimental: bool = False
    """True when FunscriptForge marks the station's device limits UNVERIFIED
    (`forge/polish.py`: focstim/focstim4p carry a hotter rateLimit of 0.65 vs
    estim3p's 0.55). Surfaced in every picker label — a station whose clamping
    is unproven must never drive a rig without the user having seen that."""

    @property
    def is_deliverable(self) -> bool:
        """True when ForgePlayer can actually get this station to hardware.

        Today that means one thing: the audio transport. There is no serial,
        HTTP or BLE output in this app, so a FOC-Stim or Handy station is data
        it can read and not a device it can drive. Offering one as a stim
        source would promise a transport that does not exist — and it would
        not merely fail, it would route that station's hotter-clamped channels
        out the AUDIO dongle instead (`feedback_forgeplayer_reporting_must_
        match_actual`). This is what the Stations tab will widen."""
        return self.audio_driven

    @property
    def display(self) -> str:
        """`'FOC-Stim · 4-phase (experimental)'` — what a picker shows."""
        out = f"{self.label} · {self.sublabel}" if self.sublabel else self.label
        return f"{out} (experimental)" if self.experimental else out


# Declaration order is DEFAULT-PICK order within a kind: verified before
# experimental, so a bundle carrying all three e-stim stations defaults to the
# one restim actually consumes.
STATIONS: dict[str, StationInfo] = {
    s.id: s for s in (
        StationInfo("estim3p", "E-Stim", "3-phase", StationKind.ESTIM,
                    audio_driven=True, ember="#c075ff", glyph="estim"),
        StationInfo("focstim", "FOC-Stim", "direct current control",
                    StationKind.ESTIM, ember="#8ad0ff", glyph="estim",
                    experimental=True),
        StationInfo("focstim4p", "FOC-Stim", "4-phase",
                    StationKind.ESTIM, ember="#6fb8ff", glyph="estim",
                    experimental=True),
        StationInfo("tcode", "OSR2 / SR6", "TCode multi-axis",
                    StationKind.MULTI_AXIS, ember="#ff8e3a", glyph="stroker-multi"),
        StationInfo("osr2", "OSR2", "TCode multi-axis",
                    StationKind.MULTI_AXIS, ember="#ff8e3a", glyph="stroker-multi"),
        StationInfo("sr6", "SR6", "TCode multi-axis",
                    StationKind.MULTI_AXIS, ember="#ff8e3a", glyph="stroker-multi"),
        StationInfo("handy", "The Handy", "1-axis stroker",
                    StationKind.STROKER, ember="#ff7a3a", glyph="stroker-1ax"),
        StationInfo("ossm", "OSSM", "1-axis stepper machine",
                    StationKind.STROKER, ember="#5ad17a", glyph="stroker-1ax"),
        StationInfo("lovense", "Lovense", "Bluetooth 1-axis",
                    StationKind.STROKER, ember="#ff5fa2", glyph="stroker-1ax"),
        StationInfo("vacuglide", "Vacuglide 2", "Autoblow cloud",
                    StationKind.STROKER, ember="#3fd0c9", glyph="stroker-1ax"),
        StationInfo("shaker", "Bass Shaker", "tactile transducer",
                    StationKind.SHAKER, ember="#8f7aff", glyph="shaker",
                    experimental=True),
    )
}

_STATION_ORDER: dict[str, int] = {sid: i for i, sid in enumerate(STATIONS)}

# Folder name (lowercased) → station id. Covers BOTH layouts: the `.forge`
# zip's lowercase slugs and the loose `<stem>.output/` tree's friendly device
# folders (`cli.py::_STATION_FOLDER` in FunscriptForge).
_FOLDER_TO_STATION: dict[str, str] = {sid: sid for sid in STATIONS}
_FOLDER_TO_STATION.update({
    "e-stim": "estim3p",
    "estim": "estim3p",
    "foc-stim": "focstim",
    "foc-stim 4-phase": "focstim4p",
    "multifunplayer": "tcode",
    "the handy": "handy",
    "bass shaker": "shaker",
    "vacuglide 2": "vacuglide",
})

# Rank by KIND for default-pick order: the e-stim sets ForgePlayer actually
# synthesises come first, then multi-axis, then a station-less (plain
# `motion.funscript`) set, then the per-toy renders it can't drive at all.
_KIND_RANK: dict[StationKind, int] = {
    StationKind.ESTIM: 0,
    StationKind.MULTI_AXIS: 1,
    StationKind.STROKER: 3,
    StationKind.SHAKER: 4,
}
_NO_STATION_RANK = 2


def station_from_folder(folder_name: str) -> str:
    """Station id for a bundle subfolder name, or `''` when it names no known
    station. Accepts either layout's spelling (`focstim4p`, `FOC-Stim 4-phase`)."""
    return _FOLDER_TO_STATION.get(folder_name.strip().lower(), "")


def station_info(station: str) -> StationInfo | None:
    return STATIONS.get(station)


def station_display(station: str) -> str:
    """Human label for a station id — the id itself if it's unknown (a future
    FunscriptForge station must still be nameable), `''` for no station."""
    info = STATIONS.get(station)
    if info is not None:
        return info.display
    return station


def station_kind(station: str) -> StationKind | None:
    info = STATIONS.get(station)
    return info.kind if info is not None else None


def is_estim_station(station: str) -> bool:
    """True for a station whose channel set the stim synth can play.

    A station this build has never heard of counts as playable: it is far more
    likely to be a new e-stim station than a new toy, and hiding it would
    repeat the silent-discard bug in a new place."""
    info = STATIONS.get(station)
    if info is None:
        return True
    return info.kind is StationKind.ESTIM


def station_is_deliverable(station: str) -> bool:
    """True when ForgePlayer owns a transport for this station.

    An UNKNOWN station is treated as deliverable for the same reason
    `is_estim_station` treats it as playable: a station this build has not
    heard of is likelier to be a new e-stim station than a new toy, and the
    failure mode of guessing wrong here is a dead picker row rather than
    silent data loss."""
    info = STATIONS.get(station)
    return True if info is None else info.is_deliverable


def station_sort_key(station: str) -> tuple:
    """Default-pick order. Verified e-stim first, experimental e-stim next,
    then multi-axis, a station-less set, and the per-toy renders last."""
    if not station:
        return (_NO_STATION_RANK, 0, 0, "")
    info = STATIONS.get(station)
    if info is None:
        # Unknown station: treat as e-stim (see `is_estim_station`) but sort
        # after every station this build knows.
        return (_KIND_RANK[StationKind.ESTIM], 1, len(STATIONS), station)
    return (
        _KIND_RANK[info.kind],
        1 if info.experimental else 0,
        _STATION_ORDER[info.id],
        info.id,
    )
