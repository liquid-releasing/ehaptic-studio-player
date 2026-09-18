# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""Import a FunscriptForge ``.forge`` bundle into a playable scene.

A ``.forge`` bundle (or its loose ``<stem>.output/`` folder) is *device-
organized* — produced by FunscriptForge's exporter:

    motion.funscript                                  (L0 stroke, top level)
    stations/estim3p/<stem>.alpha.funscript           (e-stim channels…)
                     <stem>.beta.funscript
                     <stem>.pulse_frequency.funscript
                     <stem>.alpha-prostate.funscript   (prostate side-chain)
    stations/tcode/  <stem>.roll.funscript …           (multi-axis)
    stations/<dev>/  …                                 (handy / lovense / …)
    audio/stim.mp3 · stim-prostate.mp3 · beat.mp3
    thumbnails/… · events.yml · <name>.json sidecars
    media/<file>                                       (only when --include-media)
    manifest.ffmeta                                    (stem + media relink key)

forgeplayer's scanner (`scan_scene_folder`) reads a FLAT scene folder — the
top-level files plus a single ``.forge/`` subfolder whose contents it flattens —
and groups funscripts into channel SETS by filename (``<stem>.<channel>.funscript``
→ ``classify_funscript_channel``). The per-channel files in a bundle are ALREADY
stem-named the way the scanner expects; they're just nested under ``stations/``.

So importing is a *normalize* step, not a parse: extract the archive, then lay
the channel funscripts (and ``motion.funscript`` → ``<stem>.funscript``) into a
``.forge/`` subfolder of a fresh scene dir, relink the source video from the
manifest when it wasn't bundled, and hand the folder to ``scan_scene_folder``.
The returned :class:`SceneCatalogEntry` feeds straight into
``ControlWindow._on_scene_activated`` — the same path the library panel uses.
"""

from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path

from app.library.catalog import SceneCatalogEntry, VideoVariant, FunscriptSet
from app.library.channels import (
    classify_funscript_channel, station_from_folder, station_sort_key,
)
from app.library.scanner import VIDEO_EXTS

# Where extracted zip bundles live between launches. Stem-keyed so re-opening
# the same bundle refreshes one folder rather than piling up temps.
_CACHE_DIRNAME = "bundle_cache"

# Marker file recording the source zip's identity (mtime+size) so a re-open
# skips re-extraction when the bundle hasn't changed.
_CACHE_MARKER = ".forgeplayer_extracted"


def _default_cache_root() -> Path:
    return Path.home() / ".forgeplayer" / _CACHE_DIRNAME


def _is_wanted_member(name: str) -> bool:
    """Which zip members forgeplayer actually needs extracted: the funscripts
    (channels), the manifest (stem + video relink key), and chapters.json
    (chapter nav + seek-bar markers). Everything else — bundled ``media/``
    video bytes and the 100+ MB ``audio/*.mp3`` pre-rendered stim tracks — is
    SKIPPED. That's the fix for the activation freeze: a `.forge` can be
    multiple GB (media bundled) or carry ~400 MB of stim audio, and
    ``extractall`` unzipped ALL of it on the UI thread every activation. The
    funscripts are a few MB; the video relinks to the user's loose file. A
    truly standalone bundle (media bundled, no loose video) just won't auto-
    attach its video — acceptable versus freezing on every open."""
    low = name.replace("\\", "/").lower()
    base = low.rsplit("/", 1)[-1]
    return (
        low.endswith(".funscript")
        or base == "manifest.ffmeta"
        or base.endswith("chapters.json")
    )


def _cache_is_fresh(zip_path: Path, bundle_dir: Path) -> bool:
    marker = bundle_dir / _CACHE_MARKER
    if not marker.is_file():
        return False
    try:
        st = zip_path.stat()
        return marker.read_text(encoding="utf-8").strip() == f"{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        return False


def _selective_extract(zip_path: Path, bundle_dir: Path) -> None:
    """Extract only the small files forgeplayer needs (see `_is_wanted_member`),
    skipping the multi-GB media / audio blobs, then stamp a freshness marker."""
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            if not info.is_dir() and _is_wanted_member(info.filename):
                z.extract(info, bundle_dir)
    try:
        st = zip_path.stat()
        (bundle_dir / _CACHE_MARKER).write_text(
            f"{st.st_mtime_ns}:{st.st_size}", encoding="utf-8")
    except OSError:
        pass


def _read_manifest(bundle_dir: Path) -> dict:
    mf = bundle_dir / "manifest.ffmeta"
    if not mf.is_file():
        return {}
    try:
        return json.loads(mf.read_text(encoding="utf-8")) or {}
    except (OSError, json.JSONDecodeError):
        return {}


def _relink_video(bundle_dir: Path, manifest: dict, search_dirs) -> str | None:
    """Resolve the source video for a bundle that didn't ship the media bytes.

    Priority: bundled ``media/<file>`` → the manifest's recorded absolute path
    (if it still exists) → a sibling of the bundle with the recorded filename.
    Returns an absolute path to a usable video, or None (the scene still loads —
    the user attaches a video via forgeplayer's picker).
    """
    media = manifest.get("media") or {}
    filename = media.get("filename")

    # 1. Bundled bytes (--include-media): manifest path is bundle-relative.
    rel = media.get("path")
    if media.get("bundled") and rel:
        bundled = bundle_dir / rel
        if bundled.is_file():
            return str(bundled)

    # 2. The original absolute source path, if it still resolves.
    for key in ("source_path", "original_path", "abspath", "path"):
        p = media.get(key)
        if p and not str(p).startswith(("media/", "media\\")):
            cand = Path(p)
            if cand.is_file():
                return str(cand)

    # 3. A sibling (of the bundle / its source) with the recorded filename —
    #    common when a lean bundle is shared next to its video.
    if filename:
        for d in search_dirs:
            cand = Path(d) / filename
            if cand.is_file():
                return str(cand)
    return None


def _relink_chapters(bundle_dir: Path, video_path: str) -> None:
    """Lay the bundle's flat ``chapters.json`` down as
    ``<video_stem>.chapters.json`` next to the resolved video.

    ``load_chapters`` / ``load_markers`` (control_window) probe for the
    sidecar next to the VIDEO file — but a lean bundle relinks to an
    external video, leaving ``chapters.json`` stranded in the bundle
    folder. Copying it beside the video is the same normalize step
    FunscriptForge's own importer does, and it's what makes both chapters
    (section nav) AND markers (seek-bar ticks) survive a ``.forge`` import.

    Non-destructive: never clobbers an existing sidecar (the user may have
    a freshly-edited one). Best-effort — a read-only external video dir
    just means no chapters, not an import failure.
    """
    src = bundle_dir / "chapters.json"
    if not src.is_file():
        return
    dst = Path(video_path).with_suffix(".chapters.json")
    if dst.exists():
        return
    try:
        shutil.copy2(src, dst)
    except OSError:
        pass


def _collect_funscript_sets(bundle_dir: Path, stem: str) -> list[FunscriptSet]:
    """Group the bundle's funscripts into one channel SET PER STATION.

    A funscript is identified by (station, channel) — never by channel alone.
    The station is the subfolder the file sits in, in either layout
    FunscriptForge emits:

      - a `.forge` zip's `stations/<id>/*.funscript` (lowercase slugs)
      - a loose `<stem>.output/`'s device folders (`E-Stim/`, `FOC-Stim/`,
        `FOC-Stim 4-phase/`, `MultiFunPlayer/`, `Handy/` …)
      - no subfolder at all — a top-level `motion.funscript` or a plain
        pre-station export, which becomes the station-less set

    **Reading the channel from the FILENAME and ignoring the folder was a
    silent-data-loss bug.** It was correct until FOC-Stim shipped, because a
    channel name identified a file; now `estim3p`, `focstim` and `focstim4p`
    each write `alpha`, `beta`, `volume`, `frequency`, `pulse_frequency`,
    `pulse_rise_time` and the `-prostate` set with different content and
    different clamping. One set keyed on the stem meant they overwrote each
    other: a real current bundle's 39 funscripts came back as 18 channels, and
    the surviving `alpha`/`beta` were the EXPERIMENTAL station's — picked by
    nothing but alphabetical order, with nothing on screen to say so
    (`project_forgeplayer_station_collapse`). ForgeAssembler had the same bug
    from the same cause and fixed it the same way (`7a43684`).

    Recursively scans, skipping any HIDDEN subfolder (`.pre_screech_backup`
    and the like) so backups don't pollute the set. Files are referenced in
    place — never copied.

    The bundle's top-level `motion.funscript` is the L0 track every station was
    rendered FROM, so it fills in as `main_path` for any station that shipped
    no stroke file of its own — that is what keeps the radial 1D→2D fallback
    working for a parameter-only station (e.g. focstim4p's e1..e4).

    Returns the channel-bearing sets, ordered by `station_sort_key` so
    `default_funscript_set` is the verified e-stim station rather than an
    experimental one; the user picks among them in Setup or the select picker.
    Per-toy renders (handy / lovense / ossm / vacuglide / shaker) are one bare
    stroke file each, so they carry no channels and drop out here —
    ForgePlayer's haptic path plays e-stim channels, not those. Falls back to
    the bare main(s) for a motion-only scene so it still plays something.
    """
    scene_main: str | None = None
    # (station, base_stem) -> set. The station is HALF the identity; dropping
    # it is the bug this function exists to not have.
    sets: dict[tuple[str, str], FunscriptSet] = {}

    for fp in sorted(bundle_dir.rglob("*.funscript")):
        rel_parents = fp.relative_to(bundle_dir).parts[:-1]
        if any(part.startswith(".") for part in rel_parents):
            continue  # skip funscripts under a hidden/backup folder

        station = ""
        for part in rel_parents:
            found = station_from_folder(part)
            if found:
                station = found
                break

        name = fp.name
        # `motion.funscript` is the canonical stroke track — classify it as the
        # scene's main so it joins the stem's set, not a stray "motion" set.
        if name == "motion.funscript":
            name = f"{stem}.funscript"
        info = classify_funscript_channel(name)

        # A station's own suffix-less render (`stations/handy/<stem>.handy.funscript`,
        # `stations/tcode/<stem>.funscript`) classifies as a bare main. Its stem
        # is an artifact of the device word in the filename — the station already
        # says which device it is — so file it under the bundle's stem and let
        # the station carry that meaning.
        base_stem = info.base_stem
        if station and info.channel == "":
            base_stem = stem

        if not station and info.channel == "" and scene_main is None:
            scene_main = str(fp)  # first top-level main wins; don't clobber

        key = (station, base_stem)
        fset = sets.get(key)
        if fset is None:
            fset = FunscriptSet(base_stem=base_stem, station=station)
            sets[key] = fset
        if info.channel == "":
            if not fset.main_path:  # first main wins; don't clobber
                fset.main_path = str(fp)
        else:
            fset.channels[info.channel] = str(fp)

    ordered = sorted(
        sets.values(),
        key=lambda f: (station_sort_key(f.station), len(f.base_stem), f.base_stem.lower()),
    )
    for fset in ordered:
        if fset.station and not fset.main_path and scene_main:
            fset.main_path = scene_main

    channeled = [s for s in ordered if s.channels]
    return channeled if channeled else ordered


def load_bundle(path, *, cache_root=None) -> SceneCatalogEntry | None:
    """Extract a FunscriptForge ``.forge`` bundle (zip OR loose ``<stem>.output/``
    folder) into a playable scene entry, or None if it isn't a readable bundle /
    has nothing to play.

    Built directly from the known bundle structure + manifest (not via the
    folder scanner) so a lean bundle's relinked external video is honored —
    forgeplayer only requires a video OR audio to consider a scene playable, and
    the channel funscripts ride on top. The entry feeds straight into
    ``ControlWindow._on_scene_activated``.
    """
    src = Path(path)
    if not src.exists():
        return None

    cache_root = Path(cache_root) if cache_root else _default_cache_root()

    if src.is_file() and zipfile.is_zipfile(src):
        bundle_dir = cache_root / f"{src.stem}__extracted"
        # Re-extract only when the cache is missing or the source zip changed —
        # and even then, pull just the funscripts/manifest/chapters, not the
        # multi-GB media/audio blobs. This is what stops activation freezing
        # the UI (an 8 GB `.forge` used to fully unzip on every open).
        if not _cache_is_fresh(src, bundle_dir):
            if bundle_dir.exists():
                shutil.rmtree(bundle_dir, ignore_errors=True)
            bundle_dir.mkdir(parents=True, exist_ok=True)
            _selective_extract(src, bundle_dir)
        scene_name = src.stem
    elif src.is_dir():
        bundle_dir = src
        scene_name = src.name
    else:
        return None  # a file that isn't a zip — not a bundle

    manifest = _read_manifest(bundle_dir)
    stem = manifest.get("stem") or scene_name

    funscript_sets = _collect_funscript_sets(bundle_dir, stem)

    videos: list[VideoVariant] = []
    video = _relink_video(bundle_dir, manifest, [src.parent, bundle_dir.parent])
    if video and Path(video).suffix.lower() in VIDEO_EXTS:
        videos.append(VideoVariant(path=video, tags=frozenset()))
        # Make the bundle's chapters + markers reachable next to the video.
        _relink_chapters(bundle_dir, video)

    # Nothing to play AND no haptics → not a usable bundle.
    if not videos and not funscript_sets:
        return None

    return SceneCatalogEntry(
        folder_path=str(bundle_dir),
        name=stem,
        videos=videos,
        funscript_sets=funscript_sets,
        # Record the origin `.forge` so the Live page can name the bundle
        # ("Now playing: <stem> · <stem>.forge") rather than only the raw
        # relinked video filename. `src` is the zip/dir the user opened.
        bundle_path=str(src),
    )
