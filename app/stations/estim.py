# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""E-Stim (3-phase) — the one station ForgePlayer can actually drive.

Its transport is audio: restim plays the alpha/beta pair out of a sound card
as a stereo control signal, which is the entire reason a stim WAV exists. That
is also why it is the only one of FunscriptForge's nine stations this app can
deliver today — FOC-Stim speaks its own serial protocol, the strokers speak
HTTP or Bluetooth, and none of those transports exist here yet.

**Haptic 1 and Haptic 2 are not two stations.** They are two outputs of this
one: the main electrode pair and the prostate side-chain. The channels say so —
`alpha-prostate` / `beta-prostate` / `volume-prostate` belong to the same
station's set, and `funscript_loader.detect_prostate_source` resolves them
together. Setup called the second one "alt stim", which never said what it was
for; here it is named for the thing it drives.

Every control on this panel is the SAME WIDGET the window already built, moved
here rather than rebuilt. Two controls that write one preference are two
sources of truth and a guaranteed divergence
(`feedback_forgeplayer_reporting_must_match_actual`) — and re-parenting keeps
every handler already wired to these widgets working untouched, which is what
makes this step a pure UI move that cannot change routing behaviour.
"""

from __future__ import annotations

from PySide6.QtWidgets import QGroupBox, QLabel, QVBoxLayout

from app.stations.base import StationPanel, StationState, StationStatus


class EstimStationPanel(StationPanel):
    """Ports, synthesis and timing for the audio-driven e-stim station."""

    station_id = "estim3p"

    def build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(12)

        root.addWidget(self._consumes_note())
        root.addWidget(self._outputs_box())

        # Behaviour that belongs to THIS transport, not to the app. These sat
        # on Preferences because there was only ever one station to own them;
        # FunscriptForge already models latency as a per-station knob.
        for key in ("synth", "content_preference"):
            box = self.host.station_take_box(key)
            if box is not None:
                root.addWidget(box)

        root.addStretch(1)

    # ── Sections ──

    def _consumes_note(self) -> QLabel:
        """What this station plays. Derived, not configured — a user should
        never have to infer which channels a destination eats."""
        note = QLabel(
            "Plays the scene's e-stim channel set — <b>alpha</b> and "
            "<b>beta</b> for position, with <b>volume</b>, <b>frequency</b> "
            "and the <b>pulse_*</b> parameters shaping it — by synthesising "
            "them to audio and sending that out a sound device. A scene with "
            "no alpha/beta falls back to the main stroke track, converted "
            "radially."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #9ba3c4;")
        return note

    def _outputs_box(self) -> QGroupBox:
        box = QGroupBox("Outputs")
        layout = QVBoxLayout(box)
        layout.setSpacing(10)

        main = self.host.station_audio_combo("haptic1")
        if main is not None:
            layout.addLayout(self.host.station_audio_row(
                "Main electrodes", main,
                "Primary e-stim output (USB dongle). Wired is strongly "
                "recommended — Bluetooth re-encodes the waveform that IS the "
                "stim signal, and its latency drifts.",
                is_haptic=True,
            ))

        prostate = self.host.station_audio_combo("haptic2")
        if prostate is not None:
            layout.addLayout(self.host.station_audio_row(
                "Prostate side-chain", prostate,
                "Second output for this same station, driven by the scene's "
                "-prostate channels. When a scene has none, it mirrors the "
                "main electrodes. Same device family as the main output is "
                "recommended for tight sync.",
                is_haptic=True,
            ))
        return box

    # ── State ──

    def status(self) -> StationStatus:
        main = self.host.station_audio_combo("haptic1")
        port = (main.currentData() or "") if main is not None else ""
        if not port:
            return StationStatus(
                StationState.NOT_CONFIGURED,
                "No main electrode output set — pick the dongle above.",
            )
        if not self.host.station_scene_loaded():
            return StationStatus(
                StationState.NO_DATA, "Ready. Load a scene to play it.",
            )
        if not self.host.station_scene_has(self.station_id):
            return StationStatus(
                StationState.NO_DATA,
                "Ready — but this scene has no e-stim channels.",
            )
        return StationStatus(StationState.READY, "Ready to play this scene.")
