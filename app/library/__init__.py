# Copyright (c) 2026 Liquid Releasing. Licensed under the MIT License.
"""ForgePlayer library subsystem.

Public API:

- `scan_library_root(root)` — walk a registered root folder, return scene entries
- `iter_library_root(root)` — the same walk, yielding results folder by folder
- `library_root_folders(root)` — the folders that walk will visit (for progress)
- `scan_scene_folder(folder)` — classify one folder as a scene (or None if not one)
- `SceneCatalogEntry` — the per-scene classification result
- `DeviceGeneration` — the device-generation taxonomy
"""

from app.library.catalog import (
    SceneCatalogEntry,
    VideoVariant,
    AudioVariant,
    FunscriptSet,
    SubtitleTrack,
)
from app.library.channels import DeviceGeneration, classify_funscript_channel
from app.library.scanner import (
    LibraryAccumulator,
    iter_library_root,
    library_root_folders,
    scan_library_root,
    scan_scene_folder,
)

__all__ = [
    "DeviceGeneration",
    "SceneCatalogEntry",
    "VideoVariant",
    "AudioVariant",
    "FunscriptSet",
    "SubtitleTrack",
    "LibraryAccumulator",
    "classify_funscript_channel",
    "iter_library_root",
    "library_root_folders",
    "scan_library_root",
    "scan_scene_folder",
]
