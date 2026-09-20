# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""Package a built ForgePlayer for sneakernet — a USB drive to a machine with
no Python, no git and no build tools.

Run `PyInstaller ForgePlayer.spec` first; this wraps `dist/ForgePlayer/` with
the two things a frozen build needs for FOC-Stim work and doesn't have:

**A launcher that opens the planned stations.** `planned_stations_selectable()`
returns False in a frozen build on purpose — a shipped build must not offer a
page that leads nowhere. But a build carried to a testing machine SPECIFICALLY
to wire up FOC-Stim needs that page, so the launcher sets
`FORGEPLAYER_SHOW_PLANNED=1`, which is the documented escape hatch for exactly
this case. Without it the chip is greyed out and the trip is wasted.

**A README the person at the other end can act on**, including which build it
is — a dogfood report that can't name its build is most of a wasted report.

Usage:
    python scripts/make_portable.py [--out DIR] [--zip]
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist" / "ForgePlayer"

LAUNCHER = """@echo off
REM ForgePlayer - portable launcher
REM
REM FORGEPLAYER_SHOW_PLANNED opens the stations whose output isn't built yet.
REM A shipped build hides them so it never offers a dead end; this build exists
REM to wire one of them up, so it needs them reachable.
setlocal
set FORGEPLAYER_SHOW_PLANNED=1
start "" "%~dp0ForgePlayer\\ForgePlayer.exe" %*
endlocal
"""

README = """ForgePlayer - portable build
============================

Build      : {version}
Commit     : {commit}
Branch     : {branch}
Built      : {built}

WHAT THIS IS
------------
A self-contained ForgePlayer. No Python, no git, nothing to install - copy the
whole folder to the machine and run it from there.

Run **Start ForgePlayer.bat**, not the .exe directly.

The .bat sets one environment variable that opens the device pages whose output
isn't finished yet. Launch the .exe on its own and the FOC-Stim page is greyed
out on purpose, because a normal build must never offer a button that leads
nowhere.

FIRST RUN
---------
1. Power the FOC-Stim box ON, then plug it in. It appears as a serial device
   when it is switched on, not when the cable goes in.
2. Stations (Experimental) -> FOC-Stim -> pick the box, then **Rescan** if the
   list is empty.
3. Press **Listen**.

WHAT LISTEN DOES
----------------
Opens the port READ-ONLY for 2.5 seconds and sends nothing. Nothing can reach
the electrodes. It reports what the device said, and there are three useful
answers:

  * "HDLC frame markers"  -> this is the protocol channel. Good.
  * "text - probably a boot console" -> wrong endpoint; the protocol is
    somewhere else, and that is worth knowing before a driver is written.
  * "Nothing received"    -> also fine. The protocol looks request/response,
    so silence is not a fault.

Note: opening a serial port toggles DTR/RTS, which can make an ESP32 reboot.
Harmless while the box is idle.

WHAT THIS BUILD CANNOT DO YET
-----------------------------
**It cannot play a scene through FOC-Stim.** There is no protocol driver.
Choosing a box only remembers which box you mean. The station reports
"no output for this device yet" whatever you pick, and that is accurate.

E-Stim (3-phase) over an audio port works as it always has.

SETTINGS MOVED
--------------
Haptic 1 / Haptic 2 are now Stations -> E-Stim - 3-phase, named for what they
drive: Main electrodes and Prostate side-chain. Scene audio is now
Stations -> Video. The monitor settings are still on Setup.

REPORTING BACK
--------------
Tick **Debug** in the top bar before doing anything. It writes a log to
  %USERPROFILE%\\.forgeplayer\\
Quote the Build line above in any report - a report that can't name its build
is most of a wasted report.
"""


def _git(*args: str) -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(ROOT), *args],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
    except Exception:
        return "unknown"


def _version() -> str:
    try:
        sys.path.insert(0, str(ROOT))
        from app.version import __version__  # noqa: PLC0415
        return __version__
    except Exception:
        return "unknown"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "portable"))
    ap.add_argument("--zip", action="store_true", help="also produce a .zip")
    args = ap.parse_args()

    if not DIST.is_dir():
        print(f"No build at {DIST}.\nRun:  python -m PyInstaller ForgePlayer.spec",
              file=sys.stderr)
        return 1

    out = Path(args.out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    print(f"copying {DIST} ...")
    shutil.copytree(DIST, out / "ForgePlayer")

    (out / "Start ForgePlayer.bat").write_text(LAUNCHER, encoding="utf-8")
    (out / "README.txt").write_text(
        README.format(
            version=_version(),
            commit=_git("rev-parse", "--short", "HEAD"),
            branch=_git("rev-parse", "--abbrev-ref", "HEAD"),
            built=datetime.now().strftime("%Y-%m-%d %H:%M"),
        ),
        encoding="utf-8",
    )

    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"\nportable build ready: {out}")
    print(f"  {size / 1e6:.0f} MB, {sum(1 for _ in out.rglob('*') if _.is_file())} files")

    if args.zip:
        print("zipping (slow) ...")
        archive = shutil.make_archive(str(out), "zip", root_dir=out)
        print(f"  {archive}  ({Path(archive).stat().st_size / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
