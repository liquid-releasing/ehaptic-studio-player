# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""Finding a serial device, and remembering WHICH ONE it was.

A COM number is not an identity. Windows hands out ``COM3``/``COM4`` in
enumeration order, and that order changes with which USB socket or hub you
used and what else was plugged in first. Two identical boxes can therefore
swap between sessions — and a swap on e-stim puts the wrong signal on the
wrong part of someone's body, silently, with nothing on screen to say so.

So this module separates the two things the UI keeps conflating:

* the **port name** (``COM3``) — today's transient handle, fine to display
* the **binding key** — what gets persisted and re-resolved at connect time

Measured on the two FOC-Stim boxes this was written against::

    COM3  Espressif · USB JTAG/serial debug unit · 303A:1001 · 38:44:BE:C6:09:D8
    COM4  Espressif · USB JTAG/serial debug unit · 303A:1001 · 38:44:BE:C8:13:BC

Note what is identical: vendor, product, description. **Only the serial tells
them apart**, and an ESP32 derives that from the MAC burned into the chip at
manufacture — unique per unit, and stable across reboots, re-plugs and cable
swaps. That makes it the right thing to persist, and it is also why a picker
showing only "USB JTAG/serial debug unit (COM3)" is useless for choosing
between two: the human-readable half is the half that doesn't differ.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtSerialPort import QSerialPortInfo

# Espressif. Both FOC-Stim boxes enumerate as the ESP32's built-in
# USB-Serial-JTAG peripheral, so there is no vendor driver in the path — they
# appear the moment the device is powered on.
ESPRESSIF_VID = 0x303A

_KEY_PREFIX_SERIAL = "sn:"
_KEY_PREFIX_LOCATION = "loc:"


@dataclass(frozen=True)
class SerialDevice:
    """One serial endpoint, with identity kept apart from today's port name."""

    port_name: str
    serial_number: str
    description: str
    manufacturer: str
    vid: int = 0
    pid: int = 0

    @property
    def has_stable_identity(self) -> bool:
        """True when this device can be recognised again after a re-plug.

        Some USB-CDC devices report an empty or shared serial. Those can only
        be bound by where they are plugged IN, which survives a reboot but not
        moving the cable — the UI has to say so rather than quietly promising
        a device it may not find again."""
        return bool(self.serial_number)

    @property
    def key(self) -> str:
        """What gets persisted. Never the COM number."""
        if self.serial_number:
            return f"{_KEY_PREFIX_SERIAL}{self.serial_number}"
        return f"{_KEY_PREFIX_LOCATION}{self.port_name}"

    @property
    def label(self) -> str:
        """For a dropdown: what it is, then where it is today.

        The port name is included because it is what every other tool shows —
        restim asks for a COM port — but it is deliberately last, so it reads
        as a location rather than as the device's name.
        """
        bits = [b for b in (self.manufacturer.strip(), self.description.strip()) if b]
        head = " · ".join(bits) if bits else "Serial device"
        return f"{head} ({self.port_name})"

    @property
    def detail(self) -> str:
        """The line that actually distinguishes two identical boxes."""
        if self.serial_number:
            return f"serial {self.serial_number}"
        return f"no serial number — bound to {self.port_name} by position"

    @property
    def is_espressif(self) -> bool:
        return self.vid == ESPRESSIF_VID


def _clean(value: str | None) -> str:
    """Strip what Windows pads USB descriptor strings with.

    Measured on the real boxes: Qt returns the manufacturer as
    "Espressif" and the description as "USB JTAG/serial debug unit",
    each with a trailing NUL byte carried straight from the USB
    descriptor. `.strip()` does not remove it, and it renders in a
    dropdown as a stray box glyph. Drop every non-printable character
    rather than just NUL, since a descriptor is free to contain others.
    """
    if not value:
        return ""
    return "".join(c for c in value if c.isprintable()).strip()


def _from_info(info: QSerialPortInfo) -> SerialDevice:
    return SerialDevice(
        port_name=_clean(info.portName()),
        serial_number=_clean(info.serialNumber()),
        description=_clean(info.description()),
        manufacturer=_clean(info.manufacturer()),
        vid=info.vendorIdentifier() if info.hasVendorIdentifier() else 0,
        pid=info.productIdentifier() if info.hasProductIdentifier() else 0,
    )


def available_devices() -> list[SerialDevice]:
    """Every serial endpoint present right now, Espressif ones first.

    Enumerated fresh on every call, never cached: a device appears the instant
    it is powered on, and a cached list is how a user ends up being told their
    box isn't there while it is. (Seen while writing this — a scan taken
    before the boxes were switched on reported zero, and the very next scan
    found both.)
    """
    devices = [_from_info(i) for i in QSerialPortInfo.availablePorts()]
    devices.sort(key=lambda d: (0 if d.is_espressif else 1, d.port_name))
    return devices


def resolve(key: str, devices: list[SerialDevice] | None = None) -> SerialDevice | None:
    """Find the device a saved *key* refers to, at whatever port it is on now.

    This is the whole point of the split: the user picked a box, and they get
    that box back even though Windows renumbered it.
    """
    if not key:
        return None
    if devices is None:
        devices = available_devices()
    for device in devices:
        if device.key == key:
            return device
    return None


def describe_key(key: str) -> str:
    """Name a device that isn't plugged in, from its key alone — so a panel
    can say WHICH box is missing rather than just that one is."""
    if not key:
        return ""
    if key.startswith(_KEY_PREFIX_SERIAL):
        return f"serial {key[len(_KEY_PREFIX_SERIAL):]}"
    if key.startswith(_KEY_PREFIX_LOCATION):
        return f"port {key[len(_KEY_PREFIX_LOCATION):]}"
    return key
