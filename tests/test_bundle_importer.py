# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""Tests for the FunscriptForge .forge bundle importer.

Synthetic bundles built from zero-byte files in tmp_path — the scanner
classifies funscripts by FILENAME, so no real content (or ffprobe) is needed.
Covers both shapes load_bundle accepts: a loose <stem>.output/ folder and a
zipped .forge archive, plus the lean-bundle video relink.
"""

from __future__ import annotations

import json
import os
import zipfile
from pathlib import Path

from app.bundle_importer import load_bundle


def _touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")


# The three e-stim stations FunscriptForge renders, and the channel names they
# SHARE. That overlap is the whole point: `estim3p` is clamped for restim
# (rateLimit 0.55) while `focstim` clamps hotter at 0.65 with its device limits
# marked unverified, so these files have the same names and different content.
_SHARED_ESTIM_CHANNELS = (
    "alpha", "beta", "volume", "frequency", "pulse_frequency",
    "alpha-prostate", "beta-prostate",
)


def _make_bundle_tree(root: Path, stem: str = "Scene", *, media_filename: str | None = "Scene.mp4") -> Path:
    """Build a FunscriptForge-shaped bundle folder (station-organized)."""
    _touch(root / "motion.funscript")
    for station in ("estim3p", "focstim"):
        for ch in _SHARED_ESTIM_CHANNELS:
            _touch(root / "stations" / station / f"{stem}.{ch}.funscript")
    for ch in ("e1", "e2", "e3", "e4", "volume"):
        _touch(root / "stations" / "focstim4p" / f"{stem}.{ch}.funscript")
    _touch(root / "stations" / "tcode" / f"{stem}.roll.funscript")
    _touch(root / "stations" / "handy" / f"{stem}.funscript")
    # Pre-rendered control signals — must NOT become scene audio tracks.
    _touch(root / "audio" / "stim.mp3")
    _touch(root / "audio" / "beat.mp3")
    manifest = {
        "version": 1, "schema": "ffmeta/v1", "stem": stem,
        "created_with": "FunscriptForge",
        "media": {"filename": media_filename, "bundled": False} if media_filename else {},
    }
    (root / "manifest.ffmeta").write_text(json.dumps(manifest), encoding="utf-8")
    return root


def _assert_estim_set(entry, stem="Scene"):
    """One SET PER STATION — never one set per stem.

    Grouping on the stem alone was silent data loss: the three e-stim stations
    write the same channel names, so they overwrote each other and a real
    39-funscript bundle came back as 18 channels, the survivors being the
    experimental station's by alphabetical accident
    (`project_forgeplayer_station_collapse`).
    """
    assert entry is not None
    assert entry.name == stem
    by_station = {s.station: s for s in entry.funscript_sets}
    assert set(by_station) == {"estim3p", "focstim", "focstim4p", "tcode"}, (
        f"unexpected stations: {sorted(by_station)}"
    )
    for fs in entry.funscript_sets:
        assert fs.base_stem == stem, f"{fs.station} filed under {fs.base_stem!r}"

    # Every station keeps its OWN copy of the shared names, and each points
    # into that station's own folder.
    for station in ("estim3p", "focstim"):
        fset = by_station[station]
        for ch in _SHARED_ESTIM_CHANNELS:
            assert ch in fset.channels, f"{station} missing {ch}: {list(fset.channels)}"
            assert f"stations{os.sep}{station}{os.sep}" in fset.channels[ch]
    assert sorted(by_station["focstim4p"].channels) == [
        "e1", "e2", "e3", "e4", "volume",
    ]
    assert sorted(by_station["tcode"].channels) == ["roll"]

    # Multi-axis no longer rides in the e-stim set: `roll` belongs to tcode.
    assert "roll" not in by_station["estim3p"].channels

    # The top-level `motion.funscript` is the L0 track every station was
    # rendered from, so it fills in as each one's main — that is what keeps
    # the radial 1D→2D fallback alive for a parameter-only station like
    # focstim4p, which ships no alpha/beta of its own.
    for station, fset in by_station.items():
        assert fset.main_path is not None, f"{station} has no L0 track"
    assert Path(by_station["focstim4p"].main_path).name == "motion.funscript"

    # Default pick = the VERIFIED station. restim consumes estim3p; focstim and
    # focstim4p are marked experimental with unverified limits and clamp
    # hotter, so neither may become the default by accident.
    assert entry.default_funscript_set.station == "estim3p"
    assert entry.default_funscript_set.is_experimental_station is False
    assert by_station["focstim"].is_experimental_station is True

    # …and only the station with a TRANSPORT is offered to play. All three
    # are e-stim sets the synth understands, but ForgePlayer owns one output
    # — audio — and FOC-Stim speaks serial, so the other two are read and
    # kept, not played. One playable answer is not a question, so activation
    # raises no modal; both flip back the moment a second transport lands.
    assert [f.station for f in entry.funscript_sets if f.is_stim_playable] == [
        "estim3p",
    ]
    assert entry.needs_funscript_set_choice is False

    # Per-toy renders (handy) carry no channels — nothing for the synth.
    assert "handy" not in by_station


def test_loads_loose_output_folder(tmp_path):
    bundle = _make_bundle_tree(tmp_path / "Scene.output")
    # A sibling video next to the bundle → relinked into the scene.
    _touch(tmp_path / "Scene.mp4")
    entry = load_bundle(bundle, cache_root=tmp_path / "cache")
    _assert_estim_set(entry)
    # Lean bundle (media not bundled) relinks the sibling video.
    assert any(Path(v.path).name == "Scene.mp4" for v in entry.videos)
    # Control-signal audio is never surfaced as a scene track.
    assert entry.audio_tracks == []


def test_loads_zipped_forge_bundle(tmp_path):
    tree = _make_bundle_tree(tmp_path / "build", media_filename=None)
    archive = tmp_path / "Scene.forge"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for fp in sorted(tree.rglob("*")):
            if fp.is_file():
                z.write(fp, fp.relative_to(tree).as_posix())
    entry = load_bundle(archive, cache_root=tmp_path / "cache")
    _assert_estim_set(entry)


def test_missing_path_returns_none(tmp_path):
    assert load_bundle(tmp_path / "nope.forge", cache_root=tmp_path / "cache") is None


def test_non_bundle_file_returns_none(tmp_path):
    stray = tmp_path / "notes.txt"
    stray.write_text("hello", encoding="utf-8")
    assert load_bundle(stray, cache_root=tmp_path / "cache") is None


def test_no_funscript_is_read_twice_or_dropped(tmp_path):
    """The count is the test. Every channel funscript in the bundle must be
    reachable through exactly one (station, channel) slot — the collapse showed
    up as a count, 39 files read as 18 channels, long before anyone could hear
    it."""
    bundle = _make_bundle_tree(tmp_path / "Scene.output")
    on_disk = {str(fp) for fp in bundle.rglob("*.funscript")}
    entry = load_bundle(bundle, cache_root=tmp_path / "cache")

    slots = [
        path
        for fset in entry.funscript_sets
        for path in fset.channels.values()
    ]
    assert len(slots) == len(set(slots)), "a file is serving two channels"
    # Every channel file on disk occupies a slot. The only files NOT reachable
    # are the bare L0 renders, which have no channel to occupy: the shared
    # `motion.funscript` and the per-toy handy stroke file.
    channel_files = on_disk - {
        str(bundle / "motion.funscript"),
        str(bundle / "stations" / "handy" / "Scene.funscript"),
    }
    assert set(slots) == channel_files


def test_a_loose_output_tree_uses_friendly_device_folders(tmp_path):
    """The loose `<stem>.output/` tree names stations by DEVICE (`E-Stim/`,
    `FOC-Stim 4-phase/`) while the `.forge` zip uses lowercase slugs. Both
    layouts are FunscriptForge's own, so both must resolve to a station —
    reading only the zip's spelling would leave the loose tree collapsing."""
    root = tmp_path / "Scene.output"
    _touch(root / "motion.funscript")
    for ch in ("alpha", "beta"):
        _touch(root / "E-Stim" / f"Scene.{ch}.funscript")
        _touch(root / "FOC-Stim" / f"Scene.{ch}.funscript")
    _touch(root / "FOC-Stim 4-phase" / "Scene.e1.funscript")
    _touch(root / "MultiFunPlayer" / "Scene.roll.funscript")
    (root / "manifest.ffmeta").write_text(
        json.dumps({"schema": "ffmeta/v1", "stem": "Scene", "media": {}}),
        encoding="utf-8",
    )

    entry = load_bundle(root, cache_root=tmp_path / "cache")
    assert {fs.station for fs in entry.funscript_sets} == {
        "estim3p", "focstim", "focstim4p", "tcode",
    }
    assert entry.default_funscript_set.station == "estim3p"


def test_a_bundle_with_no_stations_still_reads_as_one_set(tmp_path):
    """A pre-station export has no station folders at all. It must keep
    behaving exactly as it did — one set, no station, no picker."""
    root = tmp_path / "Old.output"
    _touch(root / "Old.funscript")
    for ch in ("alpha", "beta", "volume"):
        _touch(root / f"Old.{ch}.funscript")
    (root / "manifest.ffmeta").write_text(
        json.dumps({"schema": "ffmeta/v1", "stem": "Old", "media": {}}),
        encoding="utf-8",
    )

    entry = load_bundle(root, cache_root=tmp_path / "cache")
    assert len(entry.funscript_sets) == 1
    fset = entry.funscript_sets[0]
    assert fset.station == ""
    assert fset.key == "Old"
    assert fset.display_label == "Old"
    assert sorted(fset.channels) == ["alpha", "beta", "volume"]
    assert fset.main_path is not None
    assert entry.needs_funscript_set_choice is False
