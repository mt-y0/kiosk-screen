"""Load, validate and expand data.json into renderable frames."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

DEFAULT_OUTPUT = {
    "file": "output/kiosk-loop.mp4",
    "width": 3840,
    "height": 2160,
    "fps": 30,
    "codec": "libx264",
    "crf": 18,
    "frame_format": "jpg",
    "quality": 95,
}

MEDIA_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".avif", ".bmp",
    ".mp4", ".webm", ".mov", ".m4v",
}


class DataError(Exception):
    """Raised when data.json cannot be used."""


@dataclass(frozen=True)
class Frame:
    scene_index: int
    scene_name: str
    time: float
    progress: float
    data: dict[str, Any]


def load_data(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise DataError(f"Data file not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise DataError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise DataError(f"{path} must contain a JSON object at the top level")
    return data


def _path_strings(value: Any):
    """Yield strings that look like references to local media files."""
    if isinstance(value, dict):
        for item in value.values():
            yield from _path_strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _path_strings(item)
    elif isinstance(value, str):
        suffix = Path(value).suffix.lower()
        looks_like_media = suffix in MEDIA_SUFFIXES or value.startswith(
            ("media/", "./media/", "../media/")
        )
        is_web = value.startswith(("http://", "https://", "data:", "#"))
        if looks_like_media and not is_web and not any(c.isspace() for c in value):
            yield value


def media_references(data: dict[str, Any]) -> list[str]:
    """Return every local file referenced from defaults/scenes, sorted."""
    return sorted(set(_path_strings({
        "defaults": data.get("defaults", {}),
        "scenes": data.get("scenes", []),
    })))


def validate(data: dict[str, Any], root: Path) -> None:
    """Check the schema and confirm every referenced media file exists."""
    scenes = data.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise DataError("data.json needs a non-empty 'scenes' array")

    output = data.get("output", {})
    if not isinstance(output, dict):
        raise DataError("data.json 'output' must be an object")

    for i, scene in enumerate(scenes, 1):
        if not isinstance(scene, dict):
            raise DataError(f"Scene {i} must be an object")
        duration = scene.get("duration")
        if not isinstance(duration, (int, float)) or duration <= 0:
            raise DataError(f"Scene {i} needs a positive numeric 'duration'")
        if "data" in scene and not isinstance(scene["data"], dict):
            raise DataError(f"Scene {i} 'data' must be an object")

    if "defaults" in data and not isinstance(data["defaults"], dict):
        raise DataError("data.json 'defaults' must be an object")

    missing = [ref for ref in media_references(data) if not (root / ref).is_file()]
    if missing:
        raise DataError(
            "Missing media files (paths are relative to the project folder):\n  "
            + "\n  ".join(missing)
        )


def output_settings(data: dict[str, Any], overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """Merge built-in defaults, data.json output settings and CLI overrides."""
    settings = {**DEFAULT_OUTPUT, **(data.get("output") or {})}
    for key, value in (overrides or {}).items():
        if value is not None:
            settings[key] = value

    settings["width"] = int(settings["width"])
    settings["height"] = int(settings["height"])
    settings["fps"] = int(settings["fps"])
    settings["crf"] = int(settings["crf"])
    settings["quality"] = int(settings["quality"])

    if settings["width"] < 2 or settings["height"] < 2:
        raise DataError("Output width and height must each be at least 2 pixels")
    if settings["fps"] < 1:
        raise DataError("Output fps must be at least 1")
    if settings["frame_format"] not in {"jpg", "png"}:
        raise DataError("frame_format must be 'jpg' or 'png'")
    return settings


def resolve_media(value: Any, root: Path, base_url: str) -> Any:
    """Turn local file references into URLs served by the temporary web server."""
    if isinstance(value, dict):
        return {k: resolve_media(v, root, base_url) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [resolve_media(v, root, base_url) for v in value]
    if isinstance(value, str):
        candidate = (root / value).resolve()
        try:
            relative = candidate.relative_to(root.resolve())
        except ValueError:
            return value
        if candidate.is_file():
            return base_url + "/".join(quote(part) for part in relative.parts)
    return value


def build_frames(
    data: dict[str, Any], root: Path, base_url: str, settings: dict[str, Any]
) -> list[Frame]:
    """Expand scenes into one frame per output frame, in playback order."""
    fps = settings["fps"]
    defaults = data.get("defaults") or {}
    frames: list[Frame] = []
    clock = 0.0

    for scene_index, scene in enumerate(data["scenes"]):
        duration = float(scene["duration"])
        count = max(1, round(duration * fps))
        name = str(scene.get("name", f"scene-{scene_index + 1}"))

        scene_data = {**defaults, **(scene.get("data") or {})}
        scene_data = resolve_media(scene_data, root, base_url)
        scene_data["__scene__"] = name
        scene_data["__duration__"] = duration

        for i in range(count):
            frames.append(
                Frame(
                    scene_index=scene_index,
                    scene_name=name,
                    time=clock,
                    progress=i / count,
                    data=scene_data,
                )
            )
            clock += 1 / fps

    return frames
