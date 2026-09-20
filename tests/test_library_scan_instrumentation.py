# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
r"""A slow scan must be distinguishable from a broken one in the log.

Dogfood 2026-09-16: the library was pointed at `G:\Telegram Desktop`, which
holds a non-media folder of ~13,900 files. The walk took minutes. The only UI
feedback was a small "Scanning…" label, and the debug stream went silent
between `library.root_changed` and the cards appearing, so the report — "root
folder does not seem to be updating" — could not be answered from a log at all.

Duration and entry count turn that into a one-line answer, and a failed or
superseded scan now says so instead of looking identical to an empty folder.
"""

from __future__ import annotations

import pytest

from app.debug_log import DebugLog
from app.library_panel import _ScanJob, _ScanSignals


@pytest.fixture(autouse=True)
def events():
    was = DebugLog.enabled
    DebugLog.set_enabled(False)          # no stream file
    DebugLog._events.clear()
    DebugLog.enabled = True              # capture in memory
    yield DebugLog._events
    DebugLog._events.clear()
    DebugLog.enabled = was


class _Emitter:
    """One signal's worth of capture."""

    def __init__(self):
        self.emitted = []

    def emit(self, *args):
        self.emitted.append(args)


class _Sig:
    """Stands in for _ScanSignals — captures emits instead of needing Qt."""

    def __init__(self):
        self.done = _Emitter()
        self.batch = _Emitter()

    @property
    def emitted(self):
        return self.done.emitted


# DebugLog is a process-wide singleton and the panel's scans run on a thread
# pool, so a scan started by ANOTHER test can land in the middle of this one.
# Every assertion here is therefore scoped to the root under test rather than
# to the event list as a whole.

def _for_root(events, root):
    return [e for e in events if e.get("root") == root]


def _kinds(events, root):
    return [e["kind"] for e in _for_root(events, root)]


def _one(events, kind, root):
    matching = [e for e in _for_root(events, root) if e["kind"] == kind]
    assert len(matching) == 1, (
        f"expected one {kind} for {root}, got {_kinds(events, root)}"
    )
    return matching[0]


def test_a_scan_reports_start_and_finish(tmp_path, events):
    scene = tmp_path / "Scene"
    scene.mkdir()
    (scene / "Scene.mp4").write_bytes(b"\x00")

    sig = _Sig()
    _ScanJob(str(tmp_path), sig).run()

    root = str(tmp_path)
    assert _one(events, "library.scan_started", root)["root"] == root
    done = _one(events, "library.scan_done", root)
    assert done["entries"] >= 1
    assert isinstance(done["seconds"], float)
    assert sig.emitted[0][0] == str(tmp_path)


def test_the_haptic_split_is_recorded(tmp_path, events):
    """`entries` alone doesn't say whether the user got what they came for —
    ForgePlayer is a launcher for haptic scenes, so how many carry funscripts
    is the number that matters in a report."""
    scene = tmp_path / "Scene"
    scene.mkdir()
    (scene / "Scene.mp4").write_bytes(b"\x00")
    (scene / "Scene.alpha.funscript").write_text('{"actions": []}', encoding="utf-8")

    _ScanJob(str(tmp_path), _Sig()).run()

    assert _one(events, "library.scan_done", str(tmp_path))["with_funscripts"] >= 1


def test_an_empty_root_still_reports_done(tmp_path, events):
    """Zero scenes is an ANSWER. It used to look the same as a scan that never
    ran, which is the ambiguity this whole file exists to remove."""
    _ScanJob(str(tmp_path), _Sig()).run()
    assert _one(events, "library.scan_done", str(tmp_path))["entries"] == 0


def test_a_failing_scan_is_logged_and_still_emits(monkeypatch, tmp_path, events):
    """A bad root must not kill the pool, and must not look like an empty
    folder either."""
    import app.library_panel as panel

    def boom(_root, should_cancel=None):
        raise OSError("drive went away")
        yield  # pragma: no cover — generator, never reached

    monkeypatch.setattr(panel, "iter_library_root", boom)
    sig = _Sig()
    _ScanJob(str(tmp_path), sig).run()

    root = str(tmp_path)
    assert "library.scan_done" not in _kinds(events, root)
    assert "drive went away" in _one(events, "library.scan_failed", root)["error"]
    # Still emits, so the buttons get re-enabled on the GUI thread.
    assert sig.emitted == [(str(tmp_path), [])]


def test_a_scan_streams_its_results_folder_by_folder(tmp_path, events):
    """THE fix for "the library takes a long time on a big drive". Results
    arrive per folder while the walk is still running, so the user can start
    picking from what has been found instead of watching a spinner."""
    # Own root folder: the autouse isolate_app_home fixture puts a directory
    # of its own in tmp_path, and it would be counted as a folder to walk.
    root = tmp_path / "library"
    root.mkdir()
    for name in ("A Scene", "B Scene", "C Scene"):
        d = root / name
        d.mkdir()
        (d / f"{name}.mp4").write_bytes(b"x")

    sig = _Sig()
    _ScanJob(str(root), sig).run()

    # One batch per folder walked, plus one for the root's own loose files.
    assert len(sig.batch.emitted) == 4
    roots, firsts = zip(*[(b[0], b[4]) for b in sig.batch.emitted])
    assert set(roots) == {str(root)}
    assert list(firsts) == [root.name, "A Scene", "B Scene", "C Scene"]
    # Progress counts up to a total known before the walk finishes.
    assert [(b[2], b[3]) for b in sig.batch.emitted] == [
        (1, 4), (2, 4), (3, 4), (4, 4),
    ]
    # And the cards really are usable early: by the second batch there is
    # already something on the list to click.
    assert sum(len(b[1]) for b in sig.batch.emitted[:2]) >= 1


def test_a_superseded_scan_stops_walking(tmp_path, events):
    """A scan of a slow drive that the user has navigated away from must stop
    at the next folder boundary, not run to the end of the disk."""
    root = tmp_path / "library"
    root.mkdir()
    for i in range(6):
        d = root / f"Scene {i}"
        d.mkdir()
        (d / f"Scene {i}.mp4").write_bytes(b"x")

    sig = _Sig()
    # Current for the root scan and the first folder, superseded after that.
    calls = {"n": 0}

    def is_current(_generation):
        calls["n"] += 1
        return calls["n"] <= 4

    _ScanJob(str(root), sig, 1, is_current).run()

    assert len(sig.batch.emitted) < 7, "kept walking after being superseded"
    assert _one(events, "library.scan_done", str(root))["cancelled"] is True
