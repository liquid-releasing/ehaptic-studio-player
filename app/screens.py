# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""Stable identity for a physical monitor — because an index is not one.

ForgePlayer's Setup tab stores "which monitors play video" and "which
monitors crop-fill" as POSITIONS in Qt's screen list. That list is built by
enumeration order, and enumeration order is not stable: a display-driver
restart, a sleep/wake, a resolution change or unplugging one monitor can
renumber every screen after it. Two bugs reported 2026-09-20 are both that:

  * video launching onto the wrong monitor (or not moving when Setup said it
    should), because the saved index now points at a different screen;
  * "the crop fails on wide screens — instead it shows a full screen severely
    letterboxed", occasionally after a new display driver comes up. The
    ultrawide's Crop tick was saved against the index it had at the time; when
    the index moved, `fill_screen_indices` no longer contained it and mpv
    opened with panscan=0 — full screen, letterboxed, exactly as described.

Same lesson as the FOC-Stim boxes and their COM ports: bind to what the
device IS, not to where it happened to appear in a list.

Qt exposes the EDID fields a monitor reports about itself. `model` and
`serialNumber` are burned in by the manufacturer and survive a reboot;
`name` is a display name Qt derives per platform. On Windows the EDID
strings arrive padded and occasionally garbled (`manufacturer` on this rig
reads "ek Ltd" for Samsung), so `manufacturer` is deliberately NOT part of
the key — a garbled-but-stable string would be fine, a garbled-and-varying
one would not, and it adds nothing that model+serial doesn't already give.

The key falls back through progressively weaker identities so a monitor that
reports nothing useful still gets something better than a bare index:

    model + serial   →  a real identity, unique even between two identical
                        panels of the same model
    model            →  unique unless the user owns two of the same monitor
    name + geometry  →  last resort; survives a reorder but not a resolution
                        change

Everything here is pure and takes a duck-typed screen (anything with the
four accessor methods), so it is testable with no display attached.
"""

from __future__ import annotations

from typing import Iterable, List, Protocol, Sequence


class ScreenLike(Protocol):
    """The part of QScreen this module uses."""

    def name(self) -> str: ...
    def model(self) -> str: ...
    def serialNumber(self) -> str: ...  # noqa: N802 — Qt's spelling
    def geometry(self): ...


def _clean(value: object) -> str:
    """Trim an EDID string to something usable as a key.

    Windows hands these back space- and NUL-padded (the FOC-Stim serial-port
    descriptors have the same problem — see app/stations/serialports.py), and
    a trailing NUL renders as a box glyph anywhere the key is shown.
    """
    if not value:
        return ""
    return "".join(c for c in str(value) if c.isprintable()).strip()


def screen_key(screen: ScreenLike) -> str:
    """A stable identity for one monitor. Never empty.

    The prefix says which identity tier answered, so a key can never collide
    across tiers and a debug log shows at a glance whether a rig is on real
    EDID identity or on the geometry fallback.
    """
    model = _clean(getattr(screen, "model", lambda: "")())
    serial = _clean(getattr(screen, "serialNumber", lambda: "")())
    name = _clean(getattr(screen, "name", lambda: "")())

    if model and serial:
        return f"edid:{model}|{serial}"
    if model:
        return f"model:{model}"
    if name:
        try:
            geo = screen.geometry()
            return f"name:{name}|{geo.width()}x{geo.height()}"
        except Exception:
            return f"name:{name}"
    return "unknown:"


def screen_keys(screens: Sequence[ScreenLike]) -> List[str]:
    """Keys for a screen list, in list order.

    Duplicates are disambiguated by position. Two identical panels with no
    serial number report the same model, and letting them share a key would
    quietly map both Setup rows onto one monitor — worse than the index
    problem this module exists to fix, because it would be silent even when
    nothing had changed. A `#2` suffix at least keeps them distinct, and
    degrades to index-like behaviour only for that pair.
    """
    out: List[str] = []
    seen: dict[str, int] = {}
    for s in screens:
        key = screen_key(s)
        seen[key] = seen.get(key, 0) + 1
        out.append(key if seen[key] == 1 else f"{key}#{seen[key]}")
    return out


def indices_for_keys(
    keys: Iterable[str], screens: Sequence[ScreenLike],
) -> List[int]:
    """Resolve saved monitor identities to positions in TODAY's screen list.

    Keys naming a monitor that is not attached right now are dropped — an
    unplugged screen is not a screen to play on, and keeping a placeholder
    index would put video back on the index-is-identity path this module
    exists to leave. Order follows `keys`, so the first checked monitor stays
    the primary video target across a re-plug.
    """
    today = {k: i for i, k in enumerate(screen_keys(screens))}
    out: List[int] = []
    for key in keys:
        idx = today.get(key)
        if idx is not None and idx not in out:
            out.append(idx)
    return out


def keys_for_indices(
    indices: Iterable[int], screens: Sequence[ScreenLike],
) -> List[str]:
    """Capture what a list of positions currently POINTS AT.

    Used both when the user ticks a checkbox (save what they picked, not
    where it sat) and once per preferences file to migrate indices saved
    before keys existed. A migration is only as good as the screen list at
    the moment it runs: if the user last configured Setup with a monitor that
    is now unplugged, that tick is lost. That is the honest outcome — the
    alternative is guessing which physical screen an old index meant.
    """
    keys = screen_keys(screens)
    out: List[str] = []
    for i in indices:
        if 0 <= i < len(keys) and keys[i] not in out:
            out.append(keys[i])
    return out


def describe(screen: ScreenLike) -> str:
    """Human-readable identity, for debug logs and tooltips."""
    name = _clean(getattr(screen, "name", lambda: "")()) or "(unnamed)"
    return f"{name} [{screen_key(screen)}]"
