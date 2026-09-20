# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""Video — a destination like any other, and the reason the row isn't only rigs.

Video consumes part of the scene and has a transport: a monitor for the picture
and a sound device for the embedded audio. That is the same shape as every
haptic station, which is why it shares the icon row with them rather than
sitting apart. It simply isn't in a bundle's ``stations/`` folder, because it
plays ``media/`` rather than a channel set — ForgePlayer's stations are
FunscriptForge's nine PLUS this one.

Its **scene audio** output is here, including the second duplicate port. The
monitor half — which screens, crop and the graphics adapter — stays in Setup,
**deferred to a later version by decision** rather than by omission. Each
control lives in exactly ONE place while both tabs are live: a setting with a
widget on each tab is two sources of truth, and that is the divergence this
whole migration is meant to avoid.
"""

from __future__ import annotations

from PySide6.QtWidgets import QGroupBox, QLabel, QVBoxLayout

from app.stations.base import StationPanel, StationState, StationStatus


class VideoStationPanel(StationPanel):
    station_id = "video"

    # Video has no FunscriptForge StationInfo to inherit from — it is
    # ForgePlayer's own destination — so it names itself.
    def title(self) -> str:
        return "Video"

    def subtitle(self) -> str:
        return "screen + scene audio"

    def ember(self) -> str:
        return "#5ad1c4"

    def glyph(self) -> str:
        return "screen"

    def build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(12)

        note = QLabel(
            "Plays the scene's picture on your chosen screens and its "
            "embedded sound out a chosen audio device."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #9ba3c4;")
        root.addWidget(note)

        root.addWidget(self._outputs_box())
        root.addWidget(self._pending_note())
        root.addStretch(1)

    def _outputs_box(self) -> QGroupBox:
        box = QGroupBox("Scene audio")
        layout = QVBoxLayout(box)
        layout.setSpacing(10)

        primary = self.host.station_audio_combo("scene")
        if primary is not None:
            layout.addLayout(self.host.station_audio_row(
                "Output", primary,
                "The video's embedded sound — speakers, headphones, or a "
                "monitor / TV over HDMI. Not sure a display has speakers? "
                "Pick it and hit Test.",
                is_haptic=False,
            ))

        secondary = self.host.station_audio_combo("scene2")
        if secondary is not None:
            layout.addLayout(self.host.station_audio_row(
                "Output (also)", secondary,
                "A second port that gets the same video sound — a duplicate "
                "of this station's audio, useful for a stim device that "
                "takes a line input when a scene has no funscript. Leave "
                "unset to disable.",
                is_haptic=False,
            ))
        return box

    def _pending_note(self) -> QLabel:
        note = QLabel(
            "Screens, crop and the graphics adapter are on the Setup tab. "
            "They stay there for now — moving them is a later version, so "
            "nothing is ever adjustable from two places at once."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #6b7280; font-size: 11px;")
        return note

    def status(self) -> StationStatus:
        combo = self.host.station_audio_combo("scene")
        port = (combo.currentData() or "") if combo is not None else ""
        if not port:
            return StationStatus(
                StationState.NOT_CONFIGURED,
                "No scene-audio output set — the picture still plays silent.",
            )
        if not self.host.station_scene_loaded():
            return StationStatus(
                StationState.NO_DATA, "Ready. Load a scene to play it.",
            )
        if not self.host.station_scene_has(self.station_id):
            return StationStatus(
                StationState.NO_DATA, "Ready — but this scene has no video.",
            )
        return StationStatus(StationState.READY, "Ready to play this scene.")
