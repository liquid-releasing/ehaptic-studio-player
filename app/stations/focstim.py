# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""FOC-Stim — picking the box, and listening to it.

**This panel never writes to the device.** It opens the port, listens, and
reports what came back. That is deliberate and it is the whole MVP: before
committing to a protocol stack, the cheap question to answer is whether this
port is the one the protocol speaks on at all. The description Windows gives
it — "USB JTAG/serial debug unit" — is the ESP32's built-in USB-Serial-JTAG
peripheral, which can just as easily be a boot console as an RPC channel, and
guessing wrong would mean writing a driver against the wrong endpoint.

What driving it will eventually take, measured from restim's own client
(`restim/device/focstim/`, MIT, 13 files, ~1,400 lines): Protocol Buffers
inside HDLC framing over this serial link, an RPC layer with futures and
timeouts, a firmware-version and capabilities handshake, an inbound
notification stream, and axis set-points pushed about every 30 ms. Note the
last one — the device generates the waveform itself from set-points, so none
of ForgePlayer's audio synthesis path applies. It needs its own driver with
its own clock.

Until that exists this station is not playable, and the panel says so rather
than implying the user has something left to configure.
"""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtSerialPort import QSerialPort
from PySide6.QtWidgets import (
    QComboBox, QGroupBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
)

from app.debug_log import DebugLog
from app.stations.base import StationPanel, StationState, StationStatus
from app.stations.serialports import (
    SerialDevice, available_devices, describe_key, resolve,
)

# HDLC frame delimiter (`restim/device/focstim/hdlc.py`). Spotting one is
# enough to tell a framed protocol from a text console — no CRC check, no
# protobuf, no new dependency, which is the point of probing before building.
_HDLC_FRAME_MARKER = 0x7E

_LISTEN_MS = 2500


class FocStimStationPanel(StationPanel):
    station_id = "focstim"

    def build(self) -> None:
        self._port: QSerialPort | None = None
        self._probe_bytes = bytearray()

        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(12)

        root.addWidget(self._consumes_note())
        root.addWidget(self._device_box())
        root.addWidget(self._pending_note())
        root.addStretch(1)

        self._reload_devices()

    # ── Sections ──

    def _consumes_note(self) -> QLabel:
        note = QLabel(
            "Would play the same e-stim channels as the E-Stim station — "
            "<b>alpha</b>, <b>beta</b>, <b>volume</b>, <b>frequency</b> and "
            "the <b>pulse_*</b> set — but clamped for FOC-Stim hardware, "
            "which speaks its own protocol over USB instead of taking an "
            "audio signal."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #9ba3c4;")
        return note

    def _device_box(self) -> QGroupBox:
        box = QGroupBox("Device")
        layout = QVBoxLayout(box)
        layout.setSpacing(8)

        row = QHBoxLayout()
        row.setSpacing(6)
        self._device_combo = QComboBox()
        self._device_combo.setMinimumHeight(32)
        self._device_combo.currentIndexChanged.connect(self._on_device_changed)
        row.addWidget(self._device_combo, 1)

        self._refresh_btn = QPushButton("Rescan")
        self._refresh_btn.setFixedHeight(32)
        self._refresh_btn.setToolTip(
            "Re-scan for serial devices. A box appears the moment it is "
            "powered on, not when the cable goes in."
        )
        self._refresh_btn.clicked.connect(self._reload_devices)
        row.addWidget(self._refresh_btn)

        self._listen_btn = QPushButton("Listen")
        self._listen_btn.setFixedHeight(32)
        self._listen_btn.setToolTip(
            "Open the port and listen for a few seconds WITHOUT sending "
            "anything, to see whether this is the protocol channel or a "
            "plain console. Nothing is transmitted and nothing can reach "
            "the electrodes."
        )
        self._listen_btn.clicked.connect(self._on_listen)
        row.addWidget(self._listen_btn)
        layout.addLayout(row)

        self._identity_label = QLabel("")
        self._identity_label.setWordWrap(True)
        self._identity_label.setStyleSheet("color: #6b7280; font-size: 11px;")
        layout.addWidget(self._identity_label)

        self._probe_label = QLabel("")
        self._probe_label.setWordWrap(True)
        self._probe_label.setStyleSheet("color: #9ba3c4; font-size: 11px;")
        layout.addWidget(self._probe_label)
        return box

    def _pending_note(self) -> QLabel:
        note = QLabel(
            "Choosing a box here only remembers which one you mean. Nothing "
            "is sent to it: the protocol driver isn't built yet, so this "
            "station can't play a scene."
        )
        note.setWordWrap(True)
        note.setStyleSheet(
            "color: #eab308; background: #2a2313; padding: 8px; "
            "border-radius: 4px;"
        )
        return note

    # ── Devices ──

    def _reload_devices(self) -> None:
        """Rebuild the list from a fresh scan, keeping the user's pick.

        Never cached: a device appears when it is switched ON, not when the
        cable goes in, and a stale list tells the user their box is missing
        while it is sitting right there.
        """
        saved = self._saved_key()
        self._devices = available_devices()

        self._device_combo.blockSignals(True)
        self._device_combo.clear()
        self._device_combo.addItem("— not set —", "")
        for device in self._devices:
            self._device_combo.addItem(device.label, device.key)
        index = self._device_combo.findData(saved)
        self._device_combo.setCurrentIndex(index if index >= 0 else 0)
        self._device_combo.blockSignals(False)

        self._update_identity(saved)

    def _update_identity(self, saved: str) -> None:
        """Say which physical box this is — the part a label can't.

        Two FOC-Stim boxes report the same vendor, product and description,
        so the dropdown text is identical for both and only the serial
        distinguishes them.
        """
        device = self.current_device()
        if device is not None:
            warn = "" if device.has_stable_identity else (
                "  ⚠ this device reports no serial number, so it is "
                "remembered by which port it is in — moving the cable will "
                "lose it."
            )
            self._identity_label.setText(f"{device.detail}{warn}")
        elif saved:
            self._identity_label.setText(
                f"Remembered device not found ({describe_key(saved)}). "
                "Power it on and Rescan."
            )
        else:
            self._identity_label.setText(
                "Two identical boxes show the same name — the serial number "
                "is what tells them apart."
            )

    def current_device(self) -> SerialDevice | None:
        return resolve(self._saved_key(), self._devices)

    def _saved_key(self) -> str:
        return getattr(self.host.station_prefs(), "focstim_device_key", "") or ""

    def _on_device_changed(self) -> None:
        key = self._device_combo.currentData() or ""
        prefs = self.host.station_prefs()
        prefs.focstim_device_key = key
        self.host.station_prefs_changed()
        self._update_identity(key)
        self._probe_label.setText("")
        DebugLog.record(
            "focstim.device_selected",
            key=key or "(none)",
            port=(self.current_device().port_name if self.current_device() else "-"),
        )

    # ── The read-only probe ──

    def _on_listen(self) -> None:
        """Open the port, listen, send NOTHING.

        Answers the one question worth answering before building a protocol
        stack: is this the channel the protocol speaks on? HDLC frames start
        and end with 0x7E, so framed traffic is distinguishable from console
        text without decoding a single protobuf.
        """
        device = self.current_device()
        if device is None:
            self._probe_label.setText("Pick a device first.")
            return
        if self._port is not None:
            return

        self._probe_bytes.clear()
        port = QSerialPort(self)
        port.setPortName(device.port_name)
        if not port.open(QSerialPort.OpenModeFlag.ReadOnly):
            self._probe_label.setText(
                f"Couldn't open {device.port_name}: {port.errorString()}. "
                "Another app may hold it — restim connects to this same port."
            )
            DebugLog.record(
                "focstim.listen_failed",
                port=device.port_name, error=port.errorString(),
            )
            return

        self._port = port
        port.readyRead.connect(self._on_ready_read)
        self._listen_btn.setEnabled(False)
        self._probe_label.setText(f"Listening on {device.port_name}…")
        QTimer.singleShot(_LISTEN_MS, self._finish_listen)

    def _on_ready_read(self) -> None:
        if self._port is not None:
            self._probe_bytes.extend(bytes(self._port.readAll()))

    def _finish_listen(self) -> None:
        port, self._port = self._port, None
        if port is not None:
            port.close()
            port.deleteLater()
        self._listen_btn.setEnabled(True)

        data = bytes(self._probe_bytes)
        frames = data.count(_HDLC_FRAME_MARKER)
        if not data:
            self._probe_label.setText(
                "Nothing received in 2.5s. The device may only speak when "
                "spoken to — which is what the protocol's request/response "
                "shape suggests — so silence here isn't a fault."
            )
        elif frames:
            self._probe_label.setText(
                f"{len(data)} bytes, {frames} HDLC frame markers (0x7E). "
                "This looks like the protocol channel."
            )
        else:
            printable = sum(1 for b in data if 0x20 <= b < 0x7F or b in (0x0A, 0x0D))
            kind = ("text — probably a boot console, not the protocol channel"
                    if printable > len(data) * 0.8 else "binary, but unframed")
            self._probe_label.setText(f"{len(data)} bytes, no HDLC framing: {kind}.")

        DebugLog.record(
            "focstim.listen_result", bytes=len(data), frame_markers=frames,
        )

    # ── State ──

    def status(self) -> StationStatus:
        """Always NO_TRANSPORT for now, whatever the user has picked.

        Remembering a device is not the same as being able to play through
        it, and a station that reported "ready" here would put a playable-
        looking row in front of the user that cannot make a sound."""
        device = self.current_device()
        if device is not None:
            return StationStatus(
                StationState.NO_TRANSPORT,
                f"{device.port_name} remembered — no protocol driver yet.",
            )
        return StationStatus(
            StationState.NO_TRANSPORT, "No output for this device yet.",
        )

    def refresh(self) -> None:
        self._update_identity(self._saved_key())
