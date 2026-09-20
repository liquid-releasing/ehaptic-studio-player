# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""Every module a frozen build needs is actually named in the spec.

`ForgePlayer.spec` lists `hidden_imports` by hand, and a hand-maintained list
goes stale silently: the build succeeds, CI is green, and the missing piece
only surfaces in a user's hands. FunscriptForge shipped exactly that — a build
with no `yaml` module at all, because its smoke check never touched YAML, so
Export, Import, Events and Polish all died on the user's machine.

Station panels are the same hazard in this app. Nothing imports them at module
scope: `StationsTab._make_panel` reaches each one by name at call time, so
PyInstaller's tracer cannot see them from `main.py`. A frozen build would lose
the Stations tab at *runtime*, which is the worst place to find out.

These tests fail the moment a new station module exists and nobody adds it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_SPEC = _ROOT / "ForgePlayer.spec"


@pytest.fixture(scope="module")
def spec_text() -> str:
    assert _SPEC.is_file(), f"missing {_SPEC}"
    return _SPEC.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def hidden_imports(spec_text: str) -> set[str]:
    block = re.search(r"hidden_imports\s*=\s*\[(.*?)\n\]", spec_text, re.S)
    assert block, "could not find hidden_imports in the spec"
    return set(re.findall(r'"([^"]+)"', block.group(1)))


def _modules_under(package: str) -> set[str]:
    folder = _ROOT / package.replace(".", "/")
    found = {package}
    for path in folder.glob("*.py"):
        if path.stem != "__init__":
            found.add(f"{package}.{path.stem}")
    return found


def test_every_station_module_is_in_the_spec(hidden_imports):
    """THE regression. Add a station, forget the spec, and the frozen build
    loses the whole tab with nothing failing at build time."""
    missing = _modules_under("app.stations") - hidden_imports
    assert not missing, (
        f"not listed in ForgePlayer.spec's hidden_imports: {sorted(missing)}. "
        "A station panel is only reached through StationsTab._make_panel, so "
        "PyInstaller cannot trace it from main.py."
    )


def test_every_library_module_is_in_the_spec(hidden_imports):
    """Same hazard, older package — kept honest the same way."""
    missing = _modules_under("app.library") - hidden_imports
    assert not missing, f"not listed in ForgePlayer.spec: {sorted(missing)}"


def test_the_station_transports_qt_modules_are_declared(hidden_imports):
    """QtSerialPort reaches a FOC-Stim box and QtWebSockets is the restim
    route. Neither is imported at module scope by anything the tracer follows
    from main.py, and a missing Qt submodule fails at runtime, not build."""
    for module in ("PySide6.QtSerialPort", "PySide6.QtWebSockets"):
        assert module in hidden_imports, f"{module} missing from the spec"


def test_the_listed_station_modules_actually_exist(hidden_imports):
    """The inverse staleness: a module renamed or deleted leaves a dead entry,
    and PyInstaller fails the build on an import it cannot resolve."""
    listed = {m for m in hidden_imports if m.startswith("app.stations")}
    stale = listed - _modules_under("app.stations")
    assert not stale, f"listed in the spec but gone from disk: {sorted(stale)}"
