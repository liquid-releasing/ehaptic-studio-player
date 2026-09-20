# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""Remembering WHICH serial box, when two of them are indistinguishable.

Windows hands out COM numbers in enumeration order, and that order changes
with which USB socket was used and what else was plugged in first. Two
identical FOC-Stim boxes can therefore swap between sessions — and a swap on
e-stim puts the wrong signal on the wrong part of someone's body, with nothing
on screen to say so. So a COM number is displayed and never persisted.

Measured on the two real boxes this was written against:

    COM3  Espressif · USB JTAG/serial debug unit · 303A:1001 · 38:44:BE:C6:09:D8
    COM4  Espressif · USB JTAG/serial debug unit · 303A:1001 · 38:44:BE:C8:13:BC

Vendor, product and description are identical. The serial is the only thing
that differs, and an ESP32 derives it from the MAC burned in at manufacture.
"""

from __future__ import annotations

from app.stations.serialports import (
    ESPRESSIF_VID, SerialDevice, _clean, describe_key, resolve,
)


def _box(port: str, serial: str) -> SerialDevice:
    """A FOC-Stim box exactly as Qt reports one, minus the NUL padding."""
    return SerialDevice(
        port_name=port, serial_number=serial,
        description="USB JTAG/serial debug unit", manufacturer="Espressif",
        vid=ESPRESSIF_VID, pid=0x1001,
    )


BOX_A = _box("COM3", "38:44:BE:C6:09:D8")
BOX_B = _box("COM4", "38:44:BE:C8:13:BC")


# ── Identity ─────────────────────────────────────────────────────────────────

def test_two_boxes_are_told_apart_only_by_serial():
    """THE reason binding by COM number is unsafe: everything a human sees is
    the same on both."""
    assert BOX_A.label.replace("COM3", "") == BOX_B.label.replace("COM4", "")
    assert BOX_A.key != BOX_B.key


def test_the_key_is_the_serial_never_the_port():
    assert BOX_A.key == "sn:38:44:BE:C6:09:D8"
    assert "COM" not in BOX_A.key


def test_a_box_is_found_again_after_windows_renumbers_it():
    """The whole point. Same box, different COM number, same pick."""
    moved = _box("COM7", BOX_A.serial_number)
    found = resolve(BOX_A.key, [BOX_B, moved])
    assert found is moved
    assert found.port_name == "COM7"


def test_two_boxes_swapping_ports_do_not_swap_identities():
    """Unplug both, plug them back the other way round. Each key must still
    reach the box it was chosen for — this is the silent-swap hazard."""
    swapped = [_box("COM4", BOX_A.serial_number), _box("COM3", BOX_B.serial_number)]
    assert resolve(BOX_A.key, swapped).serial_number == BOX_A.serial_number
    assert resolve(BOX_B.key, swapped).serial_number == BOX_B.serial_number


def test_an_absent_box_resolves_to_nothing_rather_than_the_other_one():
    """Falling back to "some device" would be the swap bug by another route."""
    assert resolve(BOX_A.key, [BOX_B]) is None


def test_an_empty_key_matches_nothing():
    assert resolve("", [BOX_A, BOX_B]) is None


# ── Devices with no serial ───────────────────────────────────────────────────

def test_a_device_with_no_serial_falls_back_to_its_port():
    """Some USB-CDC devices report an empty serial. They are still usable —
    just not after the cable moves."""
    anon = SerialDevice(port_name="COM9", serial_number="",
                        description="USB Serial Device", manufacturer="")
    assert anon.key == "loc:COM9"
    assert not anon.has_stable_identity


def test_an_unstable_binding_says_so():
    """The panel warns on this, so the fact has to be legible from the model
    rather than guessed from an empty string."""
    anon = SerialDevice(port_name="COM9", serial_number="",
                        description="", manufacturer="")
    assert "no serial number" in anon.detail
    assert BOX_A.has_stable_identity


# ── Naming a box that isn't there ────────────────────────────────────────────

def test_a_missing_box_can_still_be_named():
    """"Your device is missing" is unhelpful when you own two. Say which."""
    assert describe_key(BOX_A.key) == "serial 38:44:BE:C6:09:D8"
    assert describe_key("loc:COM9") == "port COM9"
    assert describe_key("") == ""


# ── Descriptor hygiene ───────────────────────────────────────────────────────

def test_descriptor_padding_is_stripped():
    """Qt returns these strings with a trailing NUL straight from the USB
    descriptor. `.strip()` leaves it, and it renders as a stray box glyph in
    the dropdown — found by printing the real devices' labels."""
    assert _clean("Espressif\x00") == "Espressif"
    assert _clean("USB JTAG/serial debug unit\x00") == "USB JTAG/serial debug unit"
    assert _clean(None) == ""
    assert _clean("  spaced  ") == "spaced"


def test_a_cleaned_label_has_nothing_unprintable():
    padded = SerialDevice(
        port_name="COM3", serial_number="X",
        description=_clean("USB JTAG/serial debug unit\x00"),
        manufacturer=_clean("Espressif\x00"),
    )
    assert padded.label == "Espressif · USB JTAG/serial debug unit (COM3)"
    assert all(c.isprintable() for c in padded.label)
