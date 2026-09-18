# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""Tests for the library scanner, using synthetic fixture folders.

Fixtures mirror the real-world patterns observed in the user's `test_media/`
(see project_forgeplayer_folder_heuristics.md). Everything is built from
zero-byte files in pytest's tmp_path — no binary content, no ffprobe calls,
no reliance on the user's private media.
"""

from __future__ import annotations

import pytest
from pathlib import Path

from app.library.catalog import SceneCatalogEntry
from app.library.channels import DeviceGeneration
from app.library.scanner import (
    scan_library_root,
    scan_scene_folder,
)


# ── Fixture helpers ───────────────────────────────────────────────────────────

def _touch(folder: Path, filename: str) -> Path:
    """Create a zero-byte file."""
    path = folder / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    return path


def _make_scene(root: Path, name: str, files: list[str]) -> Path:
    """Create a scene folder with the given filenames."""
    scene_dir = root / name
    scene_dir.mkdir(parents=True, exist_ok=True)
    for fname in files:
        _touch(scene_dir, fname)
    return scene_dir


# ── Pattern-specific fixtures (from real test_media) ──────────────────────────

@pytest.fixture
def euphoria_scene(tmp_path: Path) -> Path:
    """Full FOC-stim pack — mirrors test_media/Euphoria/."""
    return _make_scene(tmp_path, "Euphoria", [
        "Euphoria.mp4",
        "Euphoria.4k60.mp4",
        "Euphoria.funscript",
        "Euphoria.alpha.funscript",
        "Euphoria.beta.funscript",
        "Euphoria.pulse_frequency.funscript",
        "Euphoria.pulse_rise_time.funscript",
        "Euphoria.pulse_width.funscript",
        "Euphoria.volume.funscript",
        "Euphoria.frequency.funscript",
        "Euphoria.alpha-prostate.funscript",
        "Euphoria.volume-prostate.funscript",
        "Euphoria.mp3",
        "Euphoria_Emily's Audio.mp3",
        "Euphoria-restim funscripts.zip",
    ])


@pytest.fixture
def magik_scene(tmp_path: Path) -> Path:
    """Edit-variant scene — two parallel funscript sets in one folder."""
    return _make_scene(tmp_path, "Magik", [
        "Magik Number 3 Pt 1 [E-Stim & Popper Edit].mp4",
        "Magik Number 3 Pt 1 [E-Stim & Popper Edit]_chf3_iris3.mp4",
        "Magik Number 3 Pt 1 [E-Stim & Popper Edit]_chf3_iris3 ultrawide.mp4",
        "Magik Number 3 Pt 1 [E-Stim & Popper Edit].funscript",
        "Magik Number 3 Pt 1 [E-Stim & Popper Edit].alpha.funscript",
        "Magik Number 3 Pt 1 [E-Stim & Popper Edit].beta.funscript",
        "Magik Number 3 Pt 1 [E-Stim & Popper Edit].pulse_frequency.funscript",
        "Magik Number 3 Pt 1 [E-Stim & Popper Edit].volume.funscript",
        "Magik Number 3 Pt 1.alpha.funscript",
        "Magik Number 3 Pt 1.beta.funscript",
        "Magik Number 3 Pt 1.alpha-prostate.funscript",
        "Magik Number 3 Pt 1.beta-prostate.funscript",
        "Magik Number 3 Pt 1 [E-Stim & Popper Edit].mp3",
    ])


@pytest.fixture
def delirious_scene(tmp_path: Path) -> Path:
    """Mismatched-stem audio — `Gooning STIM.mp3` doesn't match video."""
    return _make_scene(tmp_path, "Delirious", [
        "Salon DeSade's Delerious Gooning Pleasure Nr 1 [HD 1080p].mp4",
        "Gooning STIM.mp3",
        "Salon DeSade's Delerious Gooning Pleasure Nr 1.funscript",
    ])


@pytest.fixture
def simple_mechanical_scene(tmp_path: Path) -> Path:
    """Simplest case — one video + one funscript, mechanical only."""
    return _make_scene(tmp_path, "Simple", [
        "Simple.mp4",
        "Simple.funscript",
    ])


@pytest.fixture
def multi_variant_video_scene(tmp_path: Path) -> Path:
    """Multiple video variants: original 4K + Topaz-upscaled + ultrawide."""
    return _make_scene(tmp_path, "ASinful", [
        "A Sinful XXX-perience.mp4",
        "A Sinful XXX-perience_1_iris3.mp4",
        "aSinfull-XXX-cropped-4k.mp4",
        "A Sinful XXX-perience.mp3",
        "A Sinful XXX-perience.funscript",
        "A Sinful XXX-perience.funscript.zip",
    ])


# ── Tests for scan_scene_folder ───────────────────────────────────────────────

class TestScanSceneFolder:
    def test_empty_folder_returns_none(self, tmp_path):
        scene_dir = tmp_path / "empty"
        scene_dir.mkdir()
        assert scan_scene_folder(scene_dir) is None

    def test_nonexistent_folder_returns_none(self, tmp_path):
        assert scan_scene_folder(tmp_path / "does-not-exist") is None

    def test_video_without_funscript_is_still_playable(self, tmp_path):
        # is_playable relaxed 2026-04-23: any playable media (video or
        # audio) is enough. Funscripts are no longer required.
        scene_dir = _make_scene(tmp_path, "just_video", ["clip.mp4"])
        entry = scan_scene_folder(scene_dir)
        assert entry is not None
        assert entry.is_playable

    def test_funscript_without_video_or_audio_is_not_playable(self, tmp_path):
        # Funscript alone isn't directly playable by mpv, so the scene
        # needs media (video or audio) to qualify.
        scene_dir = _make_scene(tmp_path, "just_script", ["clip.funscript"])
        assert scan_scene_folder(scene_dir) is None

    def test_audio_only_scene_is_playable(self, tmp_path):
        # Twisted Tales-style: pre-rendered haptic mp3 with no video.
        scene_dir = _make_scene(tmp_path, "audio_only", ["estim.mp3"])
        entry = scan_scene_folder(scene_dir)
        assert entry is not None
        assert entry.is_playable
        assert len(entry.audio_tracks) == 1

    def test_zipped_funscript_alone_is_not_playable(self, tmp_path):
        # User unzips themselves. ForgePlayer doesn't auto-extract.
        scene_dir = _make_scene(tmp_path, "zipped_only", ["clip.funscript.zip"])
        assert scan_scene_folder(scene_dir) is None

    def test_simple_mechanical_scene(self, simple_mechanical_scene):
        entry = scan_scene_folder(simple_mechanical_scene)
        assert entry is not None
        assert entry.name == "Simple"
        assert len(entry.videos) == 1
        assert entry.videos[0].filename == "Simple.mp4"
        assert len(entry.funscript_sets) == 1
        assert entry.funscript_sets[0].main_path is not None
        assert entry.funscript_sets[0].channels == {}
        assert DeviceGeneration.MECHANICAL in entry.supported_generations
        assert DeviceGeneration.FOC_STIM not in entry.supported_generations
        assert entry.is_ambiguous is False

    def test_euphoria_full_foc_stim(self, euphoria_scene):
        entry = scan_scene_folder(euphoria_scene)
        assert entry is not None
        assert entry.name == "Euphoria"

        # Two video variants, 4k60 preferred over plain .mp4
        assert len(entry.videos) == 2
        # 4k60 should win default — higher resolution rank
        assert "4k" in entry.default_video.tags

        # One funscript set with full FOC-stim + prostate channels
        assert len(entry.funscript_sets) == 1
        fset = entry.funscript_sets[0]
        assert fset.main_path is not None
        assert "alpha" in fset.channels
        assert "beta" in fset.channels
        assert "pulse_frequency" in fset.channels
        assert "volume" in fset.channels
        assert "alpha-prostate" in fset.channels
        assert fset.has_prostate is True

        # Supported generations
        gens = entry.supported_generations
        assert DeviceGeneration.MECHANICAL in gens
        assert DeviceGeneration.STEREOSTIM in gens
        assert DeviceGeneration.FOC_STIM in gens
        assert entry.has_prostate is True

        # Multiple audio files — one stem-matched, one mismatched
        assert len(entry.audio_tracks) == 2
        stem_matched = [a for a in entry.audio_tracks if a.stem_matches_main_video]
        assert len(stem_matched) == 1
        assert stem_matched[0].filename == "Euphoria.mp3"
        # The "Emily's Audio" track is mismatched but still detected
        alt = [a for a in entry.audio_tracks if not a.stem_matches_main_video]
        assert len(alt) == 1

        # Archive detected
        assert any(p.endswith(".zip") for p in entry.archives)

        # Ambiguous because 2 audio tracks — user must pick which to route
        # (alpha rule: 2+ audio files → always needs_audio_choice; smart
        # auto-match by stem is not enough signal on its own)
        assert entry.is_ambiguous is True
        assert entry.needs_audio_choice is True
        # Video has 2 variants → user picks which to play on the Library page
        # (any multi-variant scene prompts; picker pre-selects the best-pick)
        assert entry.needs_video_choice is True
        # One funscript set, no generation variants → no funscript picker
        assert entry.needs_funscript_set_choice is False
        assert entry.needs_generation_variant_choice is False

    def test_magik_edit_variants_are_ambiguous(self, magik_scene):
        entry = scan_scene_folder(magik_scene)
        assert entry is not None

        # Two funscript sets (edit vs original)
        assert len(entry.funscript_sets) == 2
        assert entry.is_ambiguous is True

        # Stems preserved verbatim (brackets, spaces, numbers)
        stems = {fset.base_stem for fset in entry.funscript_sets}
        assert "Magik Number 3 Pt 1" in stems
        assert "Magik Number 3 Pt 1 [E-Stim & Popper Edit]" in stems

    def test_delirious_mismatched_stem_audio(self, delirious_scene):
        entry = scan_scene_folder(delirious_scene)
        assert entry is not None

        # One video, one audio, one funscript
        assert len(entry.videos) == 1
        assert len(entry.audio_tracks) == 1

        # The audio stem doesn't match the video — still detected, marked mismatched
        audio = entry.audio_tracks[0]
        assert audio.stem_matches_main_video is False
        assert audio.filename == "Gooning STIM.mp3"

        # Not ambiguous — only one audio candidate means the scanner just uses it
        # (ambiguity only kicks in when there's a genuine CHOICE to make)
        assert entry.is_ambiguous is False

    def test_multi_variant_video_default_is_original(self, multi_variant_video_scene):
        entry = scan_scene_folder(multi_variant_video_scene)
        assert entry is not None

        # 3 videos: original, upscaled, cropped
        assert len(entry.videos) == 3

        # Default is the non-upscaled non-aspect-variant — the "original" mp4
        default = entry.default_video
        assert default is not None
        assert default.is_upscaled is False
        assert default.is_aspect_variant is False
        assert default.filename == "A Sinful XXX-perience.mp4"

    def test_forge_flatten_subfolder(self, tmp_path):
        """`.forge/` inside a scene folder is flattened as additional files."""
        scene_dir = tmp_path / "scene"
        scene_dir.mkdir()
        _touch(scene_dir, "main.mp4")
        _touch(scene_dir, "main.funscript")

        forge_dir = scene_dir / ".forge"
        forge_dir.mkdir()
        _touch(forge_dir, "extra.funscript")
        _touch(forge_dir, "extra.alpha.funscript")
        _touch(forge_dir, "extra.beta.funscript")

        entry = scan_scene_folder(scene_dir)
        assert entry is not None

        # Both the top-level `main` set AND the `.forge/extra` set should be
        # grouped — two sets total → ambiguous
        stems = {fset.base_stem for fset in entry.funscript_sets}
        assert "main" in stems
        assert "extra" in stems
        assert entry.is_ambiguous is True

    def test_subtitle_language_detection(self, tmp_path):
        scene_dir = tmp_path / "subbed"
        scene_dir.mkdir()
        _touch(scene_dir, "scene.mp4")
        _touch(scene_dir, "scene.funscript")
        _touch(scene_dir, "scene.en.srt")
        _touch(scene_dir, "scene.es.srt")
        _touch(scene_dir, "scene.srt")  # no language tag

        entry = scan_scene_folder(scene_dir)
        assert entry is not None
        assert len(entry.subtitles) == 3
        languages = {s.language for s in entry.subtitles}
        assert "en" in languages
        assert "es" in languages
        assert "unknown" in languages

    def test_preset_file_detected(self, tmp_path):
        scene_dir = tmp_path / "pinned"
        scene_dir.mkdir()
        _touch(scene_dir, "pinned.mp4")
        _touch(scene_dir, "pinned.funscript")
        _touch(scene_dir, "pinned.forgeplayer.json")

        entry = scan_scene_folder(scene_dir)
        assert entry is not None
        assert entry.preset_path is not None
        assert entry.preset_path.endswith(".forgeplayer.json")


# ── Tests for scan_library_root ──────────────────────────────────────────────

class TestScanLibraryRoot:
    def test_empty_root_returns_empty_list(self, tmp_path):
        assert scan_library_root(tmp_path) == []

    def test_single_scene_under_root(self, tmp_path, simple_mechanical_scene):
        scenes = scan_library_root(tmp_path)
        assert len(scenes) == 1
        assert scenes[0].name == "Simple"

    def test_multiple_scenes(self, tmp_path):
        _make_scene(tmp_path, "SceneA", ["a.mp4", "a.funscript"])
        _make_scene(tmp_path, "SceneB", ["b.mp4", "b.funscript"])
        _make_scene(tmp_path, "SceneC", ["c.mp4", "c.funscript"])

        scenes = scan_library_root(tmp_path)
        names = {s.name for s in scenes}
        assert names == {"SceneA", "SceneB", "SceneC"}

    def test_nested_part_folders_become_separate_scenes(self, tmp_path):
        """Jet Black pattern: Part 1/ and Part 2/ subfolders under a scene."""
        jet_black = tmp_path / "Jet Black"
        part1 = jet_black / "Part 1"
        part2 = jet_black / "Part 2"
        part1.mkdir(parents=True)
        part2.mkdir(parents=True)
        _touch(part1, "part1.mp4")
        _touch(part1, "part1.funscript")
        _touch(part2, "part2.mp4")
        _touch(part2, "part2.funscript")

        scenes = scan_library_root(tmp_path)
        # Jet Black has no files of its own, so it should NOT be a standalone scene
        # — Part 1 and Part 2 should appear as sub-scenes.
        names = {s.name for s in scenes}
        assert "Jet Black / Part 1" in names
        assert "Jet Black / Part 2" in names

    def test_flat_dump_at_root_level(self, tmp_path):
        """User drops video+funscript directly at root, no scene folder. The
        loose scene surfaces under its own (work) name."""
        _touch(tmp_path, "scene.mp4")
        _touch(tmp_path, "scene.funscript")

        scenes = scan_library_root(tmp_path)
        assert len(scenes) == 1
        assert scenes[0].name == "scene"

    def test_skips_funscriptforge_export_outputs(self, tmp_path):
        """A <stem>.output/ folder and .forge/.forgeplay bundle dirs are OUR
        exports, not source scenes — the library walk skips them (they open via
        the bundle importer). The real source scene still shows."""
        _make_scene(tmp_path, "Scene", ["Scene.mp4", "Scene.funscript"])
        # Loose export folder with device-organized e-stim channels.
        _make_scene(tmp_path / "Scene.output" / "stations" / "estim3p",
                    "", ["Scene.alpha.funscript", "Scene.beta.funscript"])
        _touch(tmp_path / "Scene.output", "motion.funscript")
        # An extracted bundle dir.
        _touch(tmp_path / "Scene.forge", "motion.funscript")

        scenes = scan_library_root(tmp_path)
        names = {s.name for s in scenes}
        assert names == {"Scene"}, names

    def test_loose_root_scenes_surface_alongside_subfolders(self, tmp_path):
        """Root has both scene subfolders AND loose files. A loose file with
        haptics is a real HAPTIC scene next to the subfolder scenes; a loose
        UNSCRIPTED video surfaces as a standalone-VIDEO card (is_video_only), so
        the default 'Videos with Funscripts' filter hides it while 'Videos'
        shows it."""
        _make_scene(tmp_path, "RealScene", ["real.mp4", "real.funscript"])
        _touch(tmp_path, "orphan1.mp4")
        _touch(tmp_path, "orphan1.funscript")
        _touch(tmp_path, "orphan2.mp4")
        _touch(tmp_path, "orphan2.funscript")
        _touch(tmp_path, "unscripted.mp4")

        scenes = scan_library_root(tmp_path)
        by_name = {s.name: s for s in scenes}
        haptic = {n for n, s in by_name.items() if not s.is_video_only}
        assert haptic == {"RealScene", "orphan1", "orphan2"}
        assert "unscripted" in by_name and by_name["unscripted"].is_video_only

    def test_volume_stereostim_folds_into_correct_set(self, tmp_path):
        """Verify `-stereostim` subchannel doesn't spawn spurious sets, AND
        that its presence marks the scene as ambiguous (generation variants
        present → user needs to pick at select time)."""
        scene_dir = _make_scene(tmp_path, "Magik", [
            "Magik Pt 1.funscript",
            "Magik Pt 1.alpha.funscript",
            "Magik Pt 1.beta.funscript",
            "Magik Pt 1.pulse_frequency.funscript",
            "Magik Pt 1.volume.funscript",
            "Magik Pt 1.volume-stereostim.funscript",
            "Magik Pt 1.mp4",
        ])

        entry = scan_scene_folder(scene_dir)
        assert entry is not None
        # Exactly ONE funscript set — volume-stereostim belongs to it, not a new one
        assert len(entry.funscript_sets) == 1
        fset = entry.funscript_sets[0]
        assert fset.base_stem == "Magik Pt 1"
        assert "volume-stereostim" in fset.channels
        assert "volume" in fset.channels
        # The -stereostim variant signals the scripter provided a generation-
        # specific alternative to the plain volume channel → user must choose
        assert fset.has_generation_variants is True
        assert entry.is_ambiguous is True

    def test_no_generation_variants_is_not_ambiguous(self, tmp_path):
        """A clean FOC-stim pack without generation qualifiers is unambiguous."""
        scene_dir = _make_scene(tmp_path, "Clean", [
            "clean.funscript",
            "clean.alpha.funscript",
            "clean.beta.funscript",
            "clean.pulse_frequency.funscript",
            "clean.volume.funscript",
            "clean.mp4",
        ])
        entry = scan_scene_folder(scene_dir)
        assert entry is not None
        assert len(entry.funscript_sets) == 1
        assert entry.funscript_sets[0].has_generation_variants is False
        assert entry.is_ambiguous is False

    def test_prostate_does_not_trigger_generation_ambiguity(self, tmp_path):
        """-prostate is routing, not a generation modifier → not ambiguous."""
        scene_dir = _make_scene(tmp_path, "WithProstate", [
            "scene.funscript",
            "scene.alpha.funscript",
            "scene.beta.funscript",
            "scene.alpha-prostate.funscript",
            "scene.beta-prostate.funscript",
            "scene.mp4",
        ])
        entry = scan_scene_folder(scene_dir)
        assert entry is not None
        assert entry.has_prostate is True
        assert entry.funscript_sets[0].has_generation_variants is False
        assert entry.is_ambiguous is False

    def test_nonexistent_root_returns_empty(self, tmp_path):
        assert scan_library_root(tmp_path / "missing") == []


class TestPerGroupAmbiguityFlags:
    """The select picker asks group-by-group; each group has its own
    needs_*_choice flag. Tests verify these flags fire only when the choice
    is genuinely user-dependent (not resolvable from device / wall config)."""

    def test_resolution_only_video_variants_need_choice(self, tmp_path):
        """Multiple videos of the same original at different resolutions →
        picker prompts (user decision 2026-07-07: choose the source quality on
        the Library page). Picker pre-selects the scanner's best-pick."""
        scene_dir = _make_scene(tmp_path, "ResOnly", [
            "scene.mp4",          # plain
            "scene.1080p30.mp4",  # explicit 1080p
            "scene.4k60.mp4",     # 4K
            "scene.funscript",
        ])
        entry = scan_scene_folder(scene_dir)
        assert entry is not None
        assert entry.needs_video_choice is True

    def test_upscaler_variants_need_choice(self, tmp_path):
        """Original + Topaz-upscaled → substantively different renderings,
        needs picker."""
        scene_dir = _make_scene(tmp_path, "Upscaled", [
            "scene.mp4",              # plain original
            "scene_iris3.mp4",        # iris upscale
            "scene.funscript",
        ])
        entry = scan_scene_folder(scene_dir)
        assert entry is not None
        assert entry.needs_video_choice is True

    def test_multiple_different_upscalers_need_choice(self, tmp_path):
        """Iris vs CHF vs Rhea — all upscaled but different algorithms."""
        scene_dir = _make_scene(tmp_path, "MultiUpscale", [
            "scene_iris3.mp4",
            "scene_chf3.mp4",
            "scene_rhea.mp4",
            "scene.funscript",
        ])
        entry = scan_scene_folder(scene_dir)
        assert entry is not None
        assert entry.needs_video_choice is True

    def test_aspect_variants_need_choice(self, tmp_path):
        """Plain + cropped → still 3 variants, so the user picks on the Library
        page (any multi-variant scene prompts now)."""
        scene_dir = _make_scene(tmp_path, "Aspects", [
            "scene.mp4",
            "scene-cropped-4k.mp4",
            "scene-ultrawide.mp4",
            "scene.funscript",
        ])
        entry = scan_scene_folder(scene_dir)
        assert entry is not None
        assert entry.needs_video_choice is True

    def test_single_audio_no_picker(self, tmp_path):
        scene_dir = _make_scene(tmp_path, "OneAudio", [
            "scene.mp4", "scene.funscript", "scene.mp3",
        ])
        entry = scan_scene_folder(scene_dir)
        assert entry.needs_audio_choice is False

    def test_multiple_audio_needs_choice(self, tmp_path):
        """Any 2+ audio files → needs picker (alt contributors, hard/soft,
        estim-vs-beats variants all happen in the wild)."""
        scene_dir = _make_scene(tmp_path, "MultiAudio", [
            "scene.mp4", "scene.funscript",
            "scene.mp3",
            "scene-beats.mp3",
            "scene-estim-audio.mp3",
        ])
        entry = scan_scene_folder(scene_dir)
        assert entry.needs_audio_choice is True

    def test_single_funscript_set_no_picker(self, tmp_path):
        scene_dir = _make_scene(tmp_path, "OneSet", [
            "scene.mp4", "scene.funscript",
            "scene.alpha.funscript", "scene.beta.funscript",
        ])
        entry = scan_scene_folder(scene_dir)
        assert entry.needs_funscript_set_choice is False

    def test_multiple_funscript_sets_needs_choice(self, tmp_path):
        """Magik-style: two base stems in one folder → edit variants."""
        scene_dir = _make_scene(tmp_path, "EditVariants", [
            "scene.mp4",
            "scene.funscript", "scene.alpha.funscript",
            "scene [edit].funscript", "scene [edit].alpha.funscript",
        ])
        entry = scan_scene_folder(scene_dir)
        assert entry.needs_funscript_set_choice is True

    def test_no_subtitles_no_picker(self, tmp_path):
        scene_dir = _make_scene(tmp_path, "NoSubs", [
            "scene.mp4", "scene.funscript",
        ])
        entry = scan_scene_folder(scene_dir)
        assert entry.needs_subtitle_choice is False

    def test_one_subtitle_no_picker(self, tmp_path):
        scene_dir = _make_scene(tmp_path, "OneSub", [
            "scene.mp4", "scene.funscript", "scene.en.srt",
        ])
        entry = scan_scene_folder(scene_dir)
        assert entry.needs_subtitle_choice is False

    def test_multiple_subtitles_needs_choice(self, tmp_path):
        scene_dir = _make_scene(tmp_path, "MultiSubs", [
            "scene.mp4", "scene.funscript",
            "scene.en.srt", "scene.es.srt", "scene.fr.srt",
        ])
        entry = scan_scene_folder(scene_dir)
        assert entry.needs_subtitle_choice is True


class TestBundleDetection:
    """A FunscriptForge export folder carries its haptics inside a `.forge`
    bundle / `.output` folder, not as loose funscripts. The scanner must flag
    that bundle on the entry so activation can import it (bundle-as-card)."""

    def test_forge_file_recorded_as_bundle_path(self, tmp_path):
        scene_dir = _make_scene(tmp_path, "WetDreams", [
            "WetDreams 4k.mp4",
            "WetDreams 1080p.mp4",
            "WetDreams.forge",  # the packaged bundle (zip file)
        ])
        entry = scan_scene_folder(scene_dir)
        assert entry is not None
        assert entry.bundle_path is not None
        assert entry.bundle_path.endswith("WetDreams.forge")
        # No loose funscripts → still video-only at scan time (haptics load lazily)
        assert entry.funscript_sets == []
        assert entry.videos  # the loose videos are still the card's media

    def test_output_dir_recorded_as_bundle_path(self, tmp_path):
        scene_dir = tmp_path / "Scene"
        scene_dir.mkdir()
        _touch(scene_dir, "Scene.mp4")
        # A loose device-organized output folder with a channel inside.
        _touch(scene_dir / "Scene.output", "stations/estim3p/Scene.alpha.funscript")
        entry = scan_scene_folder(scene_dir)
        assert entry is not None
        assert entry.bundle_path is not None
        assert entry.bundle_path.endswith("Scene.output")

    def test_forge_beats_output_when_both_present(self, tmp_path):
        scene_dir = tmp_path / "Scene"
        scene_dir.mkdir()
        _touch(scene_dir, "Scene.mp4")
        _touch(scene_dir, "Scene.forge")
        _touch(scene_dir / "Scene.output", "stations/estim3p/Scene.alpha.funscript")
        entry = scan_scene_folder(scene_dir)
        assert entry.bundle_path.endswith("Scene.forge")  # .forge (prio 3) > .output (prio 1)

    def test_loose_funscripts_take_precedence_no_bundle_flag_needed(self, tmp_path):
        # A normal downloaded scene: loose funscripts present. bundle_path may
        # be None (no bundle here) and the loose sets drive playback as before.
        scene_dir = _make_scene(tmp_path, "Normal", [
            "scene.mp4", "scene.funscript", "scene.alpha.funscript",
        ])
        entry = scan_scene_folder(scene_dir)
        assert entry.bundle_path is None
        assert entry.funscript_sets  # the loose set is what plays

    def test_forge_only_folder_is_playable(self, tmp_path):
        # No loose video at all — just the bundle. The folder should still
        # become a playable card (video relinks from the bundle on activation).
        scene_dir = tmp_path / "BundleOnly"
        scene_dir.mkdir()
        _touch(scene_dir, "BundleOnly.forge")
        entry = scan_scene_folder(scene_dir)
        assert entry is not None
        assert entry.bundle_path.endswith("BundleOnly.forge")
        assert entry.is_playable is True

    def test_flatten_forge_subfolder_not_treated_as_bundle(self, tmp_path):
        # A hidden `.forge/` working subfolder (exact name) flattens its
        # contents into the parent — it is NOT an export bundle.
        scene_dir = tmp_path / "Flat"
        scene_dir.mkdir()
        _touch(scene_dir, "Flat.mp4")
        _touch(scene_dir / ".forge", "Flat.funscript")
        entry = scan_scene_folder(scene_dir)
        assert entry.bundle_path is None  # the exact-name .forge is flatten, not a bundle
        assert entry.funscript_sets  # its contents flattened in as a loose set


# ── The station dimension ────────────────────────────────────────────────────

class TestStationAwareGrouping:
    """A funscript is identified by (station, channel), never by channel alone.

    `estim3p`, `focstim` and `focstim4p` all write `alpha`, `beta`, `volume`,
    `frequency` and the `pulse_*` set with different content and different
    clamping, so grouping on the stem let them overwrite each other
    (`project_forgeplayer_station_collapse`). The station comes from the folder
    the file sits in, which is also what lets **Browse** keep it.
    """

    def test_a_plain_scene_folder_names_no_station(self, tmp_path):
        """The overwhelmingly common case, and it must not change: a flat
        folder of funscripts groups exactly as it always did."""
        folder = tmp_path / "Scene"
        _touch(folder, "Scene.mp4")
        _touch(folder, "Scene.funscript")
        for ch in ("alpha", "beta"):
            _touch(folder, f"Scene.{ch}.funscript")

        entry = scan_scene_folder(folder)
        assert len(entry.funscript_sets) == 1
        fset = entry.funscript_sets[0]
        assert fset.station == ""
        assert fset.key == "Scene"
        assert sorted(fset.channels) == ["alpha", "beta"]

    def test_browsing_into_a_device_folder_keeps_the_station(self, tmp_path):
        """The Browse path scans the picked file's folder. That folder IS the
        station, so the set it builds has to know which one \u2014 otherwise the
        pick comes back unlabelled and indistinguishable from the verified
        station's."""
        from app.library.scanner import funscript_set_for_file

        folder = tmp_path / "Scene.output" / "FOC-Stim"
        for ch in ("alpha", "beta", "volume"):
            _touch(folder, f"Scene.{ch}.funscript")

        fset = funscript_set_for_file(folder / "Scene.alpha.funscript")
        assert fset.station == "focstim"
        assert fset.key == "focstim:Scene"
        assert fset.is_experimental_station is True
        assert sorted(fset.channels) == ["alpha", "beta", "volume"]

    def test_sibling_device_folders_stay_separate(self, tmp_path):
        """Two stations, same stem, same channel names. One set each."""
        from app.library.scanner import group_funscript_sets

        root = tmp_path / "Scene.output"
        paths = []
        for dev in ("E-Stim", "FOC-Stim"):
            for ch in ("alpha", "beta"):
                paths.append(_touch(root / dev, f"Scene.{ch}.funscript"))

        sets = group_funscript_sets(paths)
        assert [f.station for f in sets] == ["estim3p", "focstim"]
        for f in sets:
            assert sorted(f.channels) == ["alpha", "beta"]
        # Verified first \u2014 this ordering IS the default pick.
        assert sets[0].station == "estim3p"

    def test_no_channel_file_is_lost_across_stations(self, tmp_path):
        """The count is the test: the collapse showed up as a count long
        before anyone could hear it."""
        from app.library.scanner import group_funscript_sets

        root = tmp_path / "Scene.output"
        channels = ("alpha", "beta", "volume", "frequency", "pulse_frequency")
        paths = [
            _touch(root / dev, f"Scene.{ch}.funscript")
            for dev in ("E-Stim", "FOC-Stim", "FOC-Stim 4-phase")
            for ch in channels
        ]

        sets = group_funscript_sets(paths)
        slots = [q for f in sets for q in f.channels.values()]
        assert len(slots) == len(paths) == 15
        assert set(slots) == {str(q) for q in paths}
