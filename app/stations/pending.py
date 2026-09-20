# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""A station whose transport ForgePlayer hasn't built yet.

Eight of the nine stations a `.forge` ships are in this state. Their channel
sets are read, separated and kept — that is what the station fix was for — but
there is no serial, HTTP or Bluetooth output in this app, so nothing can reach
the hardware.

The panel exists anyway, and says exactly that. A station that is simply
absent from the row reads as "FunscriptForge made something ForgePlayer threw
away", which is the very impression the collapse bug left; a station that is
present and honest about what's missing reads as a roadmap. The row is also
where the user can see that the loaded scene HAS this station's data, which is
the useful half of the answer even while the other half is pending.
"""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QVBoxLayout

from app.library.channels import StationKind
from app.stations.base import StationPanel, StationState, StationStatus

# What each kind of device would need before it could be driven from here.
# Plain words, not protocol names: this is read by someone deciding whether to
# wait or to use another tool today.
_TRANSPORT_NEEDED = {
    StationKind.ESTIM: (
        "a serial link to the box — FOC-Stim speaks its own protocol over USB "
        "rather than taking an audio signal"
    ),
    StationKind.MULTI_AXIS: (
        "a TCode serial link, or handing the set to MultiFunPlayer / XTPlayer"
    ),
    StationKind.STROKER: (
        "a link to the toy — its own HTTP service, XToys, or Bluetooth"
    ),
    StationKind.SHAKER: (
        "an audio output for the LFE render — closest of all of these, since "
        "the envelope only needs a low-frequency carrier and ForgePlayer "
        "already plays audio to a chosen device"
    ),
}


class PendingStationPanel(StationPanel):
    """One module covering every station that has no transport yet.

    Deliberately generic. Each of these graduates to a module of its own when
    its output is actually built — FOC-Stim first — and until then eight
    near-identical hand-written panels would be eight things to keep in step
    with a vocabulary that already lives in `channels.py`.
    """

    def __init__(self, host, station_id: str, parent=None) -> None:
        self.station_id = station_id
        super().__init__(host, parent)

    def build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(12)

        info = self.info
        kind = info.kind if info else StationKind.ESTIM
        needed = _TRANSPORT_NEEDED.get(kind, "a transport ForgePlayer doesn't have yet")

        lead = QLabel(
            f"ForgePlayer reads this station's channels and keeps them "
            f"separate from every other station's — but it can't play them "
            f"yet. That needs {needed}."
        )
        lead.setWordWrap(True)
        lead.setStyleSheet("color: #9ba3c4;")
        root.addWidget(lead)

        if info is not None and info.experimental:
            warn = QLabel(
                "FunscriptForge marks this station experimental: its device "
                "limits are unverified and it clamps harder than the "
                "E-Stim (3-phase) set. Worth knowing before it goes live."
            )
            warn.setWordWrap(True)
            warn.setStyleSheet(
                "color: #eab308; background: #2a2313; padding: 8px; "
                "border-radius: 4px;"
            )
            root.addWidget(warn)

        root.addWidget(self._scene_line())
        root.addStretch(1)

    def _scene_line(self) -> QLabel:
        """Whether the loaded scene even has data for this station — the half
        of the answer that IS available today."""
        label = QLabel(self._scene_text())
        label.setWordWrap(True)
        label.setStyleSheet("color: #6b7280; font-size: 11px;")
        self._scene_label = label
        return label

    def _scene_text(self) -> str:
        if not self.host.station_scene_loaded():
            return "No scene loaded."
        if self.host.station_scene_has(self.station_id):
            return "This scene carries this station's channels."
        return "This scene has nothing for this station."

    def refresh(self) -> None:
        self._scene_label.setText(self._scene_text())

    def status(self) -> StationStatus:
        return StationStatus(
            StationState.NO_TRANSPORT,
            "No output for this device yet.",
        )
