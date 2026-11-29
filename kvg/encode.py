"""Stitch captured frames into a video with ffmpeg."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def ffmpeg_command(
    frames_dir: Path,
    image_format: str,
    fps: int,
    output: Path,
    codec: str,
    crf: int,
) -> list[str]:
    pattern = str(frames_dir / f"frame_%06d.{image_format}")
    return [
        "ffmpeg", "-y",
        "-framerate", str(fps),
        "-i", pattern,
        "-c:v", codec,
        "-preset", "medium",
        "-crf", str(crf),
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(output),
    ]


def encode(
    frames_dir: Path,
    image_format: str,
    fps: int,
    output: Path,
    codec: str,
    crf: int,
) -> None:
    if not ffmpeg_available():
        raise RuntimeError("ffmpeg is not installed or not on PATH")
    command = ffmpeg_command(frames_dir, image_format, fps, output, codec, crf)
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if result.returncode != 0:
        raise RuntimeError("ffmpeg failed:\n" + result.stdout.strip()[-4000:])
