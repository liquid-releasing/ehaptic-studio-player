# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""What a station panel is, and the little it may assume about its host.

A **station** in ForgePlayer is an OUTPUT DESTINATION: somewhere part of a
scene goes, and the transport it goes by. That is a deliberate shift of verb
from FunscriptForge, where a station is a RENDERING TARGET — what the data was
clamped for. Same taxonomy, opposite end of the pipe, which is why a bundle's
``stations/<id>/`` folder maps one-to-one onto a panel here.

One consequence worth stating so nobody "corrects" it later: **ForgePlayer's
stations are FunscriptForge's nine plus Video.** Video is a destination like
any other — it consumes part of the scene and has a transport (a monitor and a
sound device) — it simply isn't in ``stations/`` because it plays ``media/``
rather than a channel set.

Panels are **movable modules**. A panel must not know whether it is one card
among several in a single Stations tab or the only thing in a tab of its own;
re-hosting is a decision for the container, made later, without touching a
panel. That is enforced by dependency direction: a panel talks to its host
only through :class:`StationHost`, and the host never reaches into a panel's
widgets. Adding a station is a new module plus one line in the host's order —
no structural change, the same property `polishDevices.js` has in the forge.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Protocol, runtime_checkable

from PySide6.QtWidgets import QComboBox, QLayout, QWidget

from app.library.channels import StationInfo, station_info


class StationState(str, Enum):
    """Why a station can or can't play right now.

    Ordered worst-to-best so a host can sort or colour by severity. The states
    are deliberately distinct rather than a bool: "you haven't set this up" and
    "this scene has nothing for it" need different words and different
    remedies, and collapsing them is how a user ends up hunting for a fault
    that isn't there (`feedback_user_actionable_errors`).
    """

    NO_TRANSPORT = "no_transport"
    """ForgePlayer has no way to reach this class of device yet. Not the
    user's problem to fix — it is a roadmap item, and the panel should say so
    rather than offering settings that lead nowhere."""

    NOT_CONFIGURED = "not_configured"
    """The transport exists but this user hasn't pointed it at anything."""

    DISABLED = "disabled"
    """Configured, and the user has switched it off. An explicit off is a
    safety affordance, not a fault."""

    NO_DATA = "no_data"
    """Configured and enabled, but the loaded scene carries nothing for it."""

    READY = "ready"
    """Configured, enabled, and this scene has something to send."""


@dataclass(frozen=True)
class StationStatus:
    """One line about a station, for the icon row and the panel header."""

    state: StationState
    detail: str = ""
    """Plain words for the user. Says what they can DO when there is
    something to do, and says nothing misleading when there isn't."""

    @property
    def is_live(self) -> bool:
        return self.state is StationState.READY


@runtime_checkable
class StationHost(Protocol):
    """The whole of what a panel may assume about whatever is hosting it.

    Kept deliberately small. It grows when a station needs something it
    genuinely cannot do for itself — not in anticipation of eight stations
    that haven't been designed. Every method here exists because the E-Stim
    panel needs it and cannot own it: audio devices are enumerated once per
    app, preferences are one file, and routing a live scene is the window's
    job.
    """

    def station_prefs(self):
        """The live `Preferences` object, for a panel that needs to read a
        setting it does not own a widget for."""

    def station_take_box(self, key: str) -> QWidget | None:
        """Hand over a settings group the window already built, for this
        panel to re-parent — `'synth'`, `'content_preference'`, …

        Handing over the WHOLE group, rather than rebuilding its controls,
        is what guarantees a setting has exactly one widget writing it. A
        second control on a second tab writing the same preference is not a
        convenience, it is a divergence waiting to be reported as a bug.
        """

    def station_audio_combo(self, role: str) -> QComboBox | None:
        """The existing role dropdown for *role* (`'haptic1'`, `'haptic2'`,
        `'scene'`, `'scene2'`), or None if the host doesn't provide it.

        A panel RE-PARENTS the combo the host already built rather than
        building its own. That is what makes moving a control between tabs a
        pure UI change: every handler the window has wired to that widget —
        device exclusions, the refresh-devices rebuild, the save on change —
        keeps working because it is the same object. Move the UI before
        renaming the data.
        """

    def station_audio_row(
        self, label: str, combo: QComboBox, help_text: str, *, is_haptic: bool,
    ) -> QLayout:
        """The host's standard label + combo + Test row, so a station's
        device picker looks and behaves exactly like every other one."""

    def station_scene_loaded(self) -> bool:
        """True when a scene is loaded at all.

        Separate from `station_scene_has` on purpose: "nothing is loaded yet"
        and "this scene has nothing for you" send a user to two different
        places, and a panel that says the second when it means the first has
        them hunting a fault that isn't there
        (`feedback_user_actionable_errors`)."""

    def station_scene_has(self, station_id: str) -> bool:
        """True when the loaded scene carries data for this station."""


class StationPanel(QWidget):
    """Base for one station's settings page.

    Subclasses set :attr:`station_id` and implement :meth:`build` and
    :meth:`status`. They may use `self.host`, and nothing else about the
    application.
    """

    station_id: str = ""

    def __init__(self, host: StationHost, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.host = host
        self.build()

    # ── Subclass surface ──

    def build(self) -> None:
        """Lay the panel out. Called once, from `__init__`."""
        raise NotImplementedError

    def status(self) -> StationStatus:
        """Recomputed whenever the host refreshes — never cached, because
        every input to it (a device pref, the loaded scene) changes
        underneath the panel."""
        raise NotImplementedError

    def refresh(self) -> None:
        """Re-read anything that can change outside this panel. Optional."""

    # ── Shared presentation ──

    @property
    def info(self) -> StationInfo | None:
        """This station's entry in the FunscriptForge mirror, or None for a
        ForgePlayer-only destination like Video."""
        return station_info(self.station_id)

    def title(self) -> str:
        info = self.info
        return info.label if info else self.station_id.title()

    def subtitle(self) -> str:
        info = self.info
        return info.sublabel if info else ""

    def ember(self) -> str:
        info = self.info
        return info.ember if info else "#9ba3c4"

    def glyph(self) -> str:
        info = self.info
        return info.glyph if info else "estim"

    def is_experimental(self) -> bool:
        info = self.info
        return bool(info and info.experimental)
