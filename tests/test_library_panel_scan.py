# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""Tests for LibraryPanel's async root scan (_ScanJob/_ScanSignals) and its
staleness guard.

_rescan() used to call scan_library_root() synchronously on the GUI thread —
a root on a spun-down/disconnected drive could block the whole app for a long
time with zero feedback (2026-08-20 dogfood: "took more than a minute with no
return in sight"). It's since moved to a QThreadPool worker.

These tests call _on_scan_done directly rather than waiting on the real
worker thread + queued cross-thread signal: the QThreadPool/Signal plumbing
itself is PySide6's own well-tested machinery, and since our tests never pump
the Qt event loop (no qapp.processEvents()/exec()), a queued cross-thread
signal literally cannot be delivered here regardless of how fast the worker
finishes — calling the slot directly is what actually exercises the
app-specific logic worth protecting: the "is this result still relevant"
guard.
"""

from __future__ import annotations

from app.library.catalog import SceneCatalogEntry
import pytest

from app.library_panel import LibraryPanel


def _entry(name: str) -> SceneCatalogEntry:
    return SceneCatalogEntry(folder_path=f"/scenes/{name}", name=name)


def test_rescan_with_empty_root_clears_model_synchronously(qapp, tmp_path):
    panel = LibraryPanel()
    panel._root = ""
    panel._model.load([_entry("stale")])

    panel._rescan()

    assert panel._model._all == []


def test_rescan_dispatches_and_shows_scanning_state(qapp, tmp_path):
    panel = LibraryPanel()
    panel._root = str(tmp_path)  # a real, empty, fast-to-scan directory

    panel._rescan()

    # The worker thread runs concurrently, but its result can only be
    # delivered through a queued signal once the Qt event loop is pumped —
    # which this test never does — so this state is guaranteed to still
    # hold immediately after _rescan() returns, not just "usually".
    assert panel._pick_btn.isEnabled() is False
    assert panel._rescan_btn.isEnabled() is False
    # Asserts the PROPERTY, not the exact wording: the label has to say a scan
    # is under way AND name the folder. A bare "Scanning…" read as "nothing is
    # happening" once a big external root pushed the walk past a few minutes
    # (dogfood 2026-09-16), so the folder name and the "can take a few minutes"
    # warning were added. Pinning the literal string just makes that kind of
    # wording fix look like a regression.
    label = panel._count_label.text()
    assert "Scanning" in label
    assert tmp_path.name in label


def test_on_scan_done_applies_matching_root(qapp):
    panel = LibraryPanel()
    panel._root = "/library/root-a"
    panel._pick_btn.setEnabled(False)
    panel._rescan_btn.setEnabled(False)

    fresh = [_entry("Scene A"), _entry("Scene B")]
    panel._on_scan_done("/library/root-a", fresh)

    assert panel._model._all == fresh
    assert panel._pick_btn.isEnabled() is True
    assert panel._rescan_btn.isEnabled() is True


def test_on_scan_done_drops_result_for_superseded_root(qapp):
    """User changed root again before the old scan for the PREVIOUS root
    returned — that stale result must never clobber the newer pick."""
    panel = LibraryPanel()
    panel._root = "/library/root-b"  # the user has since moved on to root-b
    already_showing = [_entry("Scene from root-b")]
    panel._model.load(already_showing)

    stale_result_for_root_a = [_entry("Scene from stale root-a")]
    panel._on_scan_done("/library/root-a", stale_result_for_root_a)

    assert panel._model._all == already_showing  # untouched by the stale result
    # Buttons still re-enable regardless — the scan (whichever root it was
    # for) really did finish, so the UI shouldn't stay stuck "Scanning…".
    assert panel._pick_btn.isEnabled() is True
    assert panel._rescan_btn.isEnabled() is True


def test_on_scan_done_empty_result_for_matching_root_clears_model(qapp):
    panel = LibraryPanel()
    panel._root = "/library/root-c"
    panel._model.load([_entry("old scene")])

    panel._on_scan_done("/library/root-c", [])

    assert panel._model._all == []


# ── The panel stays usable while the walk runs ───────────────────────────────
#
# Dogfood 2026-09-16: pointing the library at a big external root took minutes,
# and the static UI read as "root folder does not seem to be updating". The
# first answer was a busy cursor for the duration.
#
# That answer was wrong (2026-09-20). A spinning cursor says "wait, you can't
# use this", and the scan now streams its results — the whole point being that
# you CAN use it, on the scenes found so far, while the rest of the drive is
# still being read. So the contract these tests guard is the opposite one: no
# override cursor is ever pushed. It matters more than it looks, because Qt's
# override cursor is an application-global STACK, and an unbalanced push
# strands the whole app under a permanent spinner.

def _override():
    from PySide6.QtWidgets import QApplication
    return QApplication.overrideCursor()


@pytest.fixture(autouse=True)
def _drain_override_cursors():
    """Qt's override cursor is application-global, so a cursor left pushed by
    another test would show up as a failure here. Drain the stack around every
    test — which is also what proves these assertions are about this panel."""
    from PySide6.QtWidgets import QApplication
    while QApplication.overrideCursor() is not None:
        QApplication.restoreOverrideCursor()
    yield
    while QApplication.overrideCursor() is not None:
        QApplication.restoreOverrideCursor()


def test_a_scan_never_blocks_the_pointer(qapp, tmp_path):
    """THE change: results stream in, so the library is usable mid-scan and
    must not be dressed up as busy."""
    panel = LibraryPanel()
    panel._root = str(tmp_path)

    panel._rescan()
    try:
        assert _override() is None, "a busy cursor says 'you can't use this'"
    finally:
        panel._on_scan_done(str(tmp_path), [])

    assert _override() is None


def test_repeated_scans_leave_no_cursor_behind(qapp, tmp_path):
    """set_root() calls _rescan() directly, so a second scan CAN start while
    one is in flight even though the buttons are disabled."""
    panel = LibraryPanel()
    panel._root = str(tmp_path)

    panel._rescan()
    panel._rescan()
    panel._rescan()
    panel._on_scan_done(str(tmp_path), [])

    assert _override() is None, "cursor stack left unbalanced"


# ── Streaming results ────────────────────────────────────────────────────────

def test_a_batch_puts_cards_on_screen_before_the_scan_finishes(qapp, tmp_path):
    """Issue 1: "the user should be able to start selecting items it does
    find". A batch has to reach the model, not just the log."""
    panel = LibraryPanel()
    panel._root = str(tmp_path)
    panel._rescan()

    panel._on_scan_batch(str(tmp_path), [_entry("found early")], 1, 9, "A", False)

    assert [e.name for e in panel._model._all] == ["found early"]


def test_a_stale_batch_is_dropped(qapp, tmp_path):
    """A scan of the root the user just navigated away from must not push its
    findings into the list they are now looking at."""
    panel = LibraryPanel()
    panel._root = str(tmp_path)
    panel._rescan()

    panel._on_scan_batch("/some/other/root", [_entry("wrong root")], 1, 9, "A", False)

    assert panel._model._all == []


def test_the_final_result_replaces_what_streamed_in(qapp, tmp_path):
    """The batches build a provisional list; a merge or a rename late in the
    walk can change a card that streamed in early, so `done` is authoritative."""
    panel = LibraryPanel()
    panel._root = str(tmp_path)
    panel._rescan()
    panel._on_scan_batch(str(tmp_path), [_entry("provisional")], 1, 2, "A", False)

    panel._on_scan_done(str(tmp_path), [_entry("final")])

    assert [e.name for e in panel._model._all] == ["final"]


def test_progress_is_reported_for_a_listener_outside_the_panel(qapp, tmp_path):
    """The control window shows this in its header, where it is visible from
    every tab — the library panel is not the only place a user waits."""
    panel = LibraryPanel()
    panel._root = str(tmp_path)
    seen = []
    panel.scan_progress.connect(lambda *a: seen.append(a))
    panel._rescan()

    panel._on_scan_batch(str(tmp_path), [_entry("one")], 3, 40, "Clutch", False)

    assert seen[-1] == (3, 40, "Clutch", 1)


def test_starting_a_scan_supersedes_the_one_running(qapp, tmp_path):
    """The generation counter is what a job walking a slow drive polls to
    learn it should stop. If it never moves, an abandoned scan reads the whole
    disk before it gives up."""
    panel = LibraryPanel()
    panel._root = str(tmp_path)

    panel._rescan()
    first = panel._scan_generation
    panel._rescan()

    assert panel._scan_generation != first
