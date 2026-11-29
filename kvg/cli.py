"""Command line entry point for kiosk-video-generator."""

from __future__ import annotations

import argparse
from pathlib import Path

from . import __version__
from .data import (
    DataError,
    build_frames,
    load_data,
    media_references,
    output_settings,
    validate,
)

PLAYWRIGHT_HINT = (
    "Playwright is not installed. Run:\n"
    "  python -m pip install -e .\n"
    "  python -m playwright install chromium"
)


def _project(data_arg: str) -> tuple[Path, Path]:
    data_path = Path(data_arg).expanduser().resolve()
    return data_path.parent, data_path


def _load(root: Path, data_path: Path):
    data = load_data(data_path)
    validate(data, root)
    return data


def _override_map(args: argparse.Namespace) -> dict[str, object]:
    return {
        "file": getattr(args, "output", None),
        "width": getattr(args, "width", None),
        "height": getattr(args, "height", None),
        "fps": getattr(args, "fps", None),
        "codec": getattr(args, "codec", None),
        "crf": getattr(args, "crf", None),
        "frame_format": getattr(args, "format", None),
        "quality": getattr(args, "quality", None),
    }


def cmd_generate(args: argparse.Namespace) -> int:
    from .encode import encode
    from .render import LocalServer, Renderer

    root, data_path = _project(args.data)
    data = _load(root, data_path)
    settings = output_settings(data, _override_map(args))
    image_format = settings["frame_format"]

    output = Path(settings["file"]).expanduser()
    output = (output if output.is_absolute() else root / output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    frames_dir = (
        Path(args.frames_dir).expanduser().resolve()
        if args.frames_dir
        else output.parent / "frames"
    )
    frames_dir.mkdir(parents=True, exist_ok=True)
    for old in frames_dir.glob(f"frame_*.{image_format}"):
        old.unlink()

    try:
        with LocalServer(root) as server:
            frames = build_frames(data, root, server.base_url, settings)
            print(
                f"Rendering {len(frames)} frames at {settings['width']}x{settings['height']} "
                f"@ {settings['fps']} fps ({len(data['scenes'])} scenes)"
            )
            with Renderer(server.base_url, settings["width"], settings["height"]) as renderer:
                for index, frame in enumerate(frames, 1):
                    target = frames_dir / f"frame_{index:06d}.{image_format}"
                    renderer.render(frame, target, image_format, settings["quality"])
                    if index == 1 or index == len(frames) or index % 30 == 0:
                        print(f"  frame {index}/{len(frames)}", flush=True)
    except ImportError as exc:
        raise SystemExit(PLAYWRIGHT_HINT) from exc

    print(f"Encoding {output} ...")
    encode(
        frames_dir, image_format, settings["fps"], output,
        settings["codec"], settings["crf"],
    )

    if not args.keep_frames:
        for old in frames_dir.glob(f"frame_*.{image_format}"):
            old.unlink()
        try:
            frames_dir.rmdir()
        except OSError:
            pass

    print(f"Done: {output}")
    return 0


def cmd_preview(args: argparse.Namespace) -> int:
    from .render import LocalServer, Renderer

    root, data_path = _project(args.data)
    data = _load(root, data_path)
    settings = output_settings(data, _override_map(args))
    image_format = settings["frame_format"]
    out = Path(args.out).expanduser()
    out = (out if out.is_absolute() else root / out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    try:
        with LocalServer(root) as server:
            frames = build_frames(data, root, server.base_url, settings)
            scene_index = min(max(args.scene - 1, 0), len(data["scenes"]) - 1)
            candidates = [f for f in frames if f.scene_index == scene_index]
            start = candidates[0].time
            frame = min(candidates, key=lambda f: abs(f.time - (start + args.at)))

            with Renderer(server.base_url, settings["width"], settings["height"]) as renderer:
                renderer.render(frame, out, image_format, settings["quality"])
    except ImportError as exc:
        raise SystemExit(PLAYWRIGHT_HINT) from exc

    print(
        f"Preview of scene {scene_index + 1} ({frame.scene_name}) at {args.at:.2f}s: {out}"
    )
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    root, data_path = _project(args.data)
    data = _load(root, data_path)
    settings = output_settings(data)

    print(f"project: {root}")
    print(f"data:    {data_path}")
    print(f"output:  {settings['width']}x{settings['height']} @ {settings['fps']} fps")
    print(f"codec:   {settings['codec']} (crf {settings['crf']})")
    print("scenes:")
    for i, scene in enumerate(data["scenes"], 1):
        count = max(1, round(float(scene["duration"]) * settings["fps"]))
        print(f"  {i}. {scene.get('name', f'scene-{i}')}: {scene['duration']}s -> {count} frames")

    references = media_references(data)
    print(f"media:   {len(references)} reference(s)")
    for ref in references:
        status = "ok" if (root / ref).is_file() else "MISSING"
        print(f"  [{status}] {ref}")

    from .encode import ffmpeg_available

    print(f"ffmpeg:  {'ok' if ffmpeg_available() else 'MISSING (install ffmpeg)'}")
    try:
        import playwright  # noqa: F401

        print("playwright: ok (run `python -m playwright install chromium` once)")
    except ImportError:
        print("playwright: MISSING")
        print(PLAYWRIGHT_HINT)

    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kvg",
        description="Turn an HTML layout + data.json into a high-resolution looping kiosk video.",
    )
    parser.add_argument("--version", action="version", version=f"kvg {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    generate = sub.add_parser("generate", help="render frames and encode the video")
    generate.add_argument("--data", default="data.json", help="path to data.json (default: ./data.json)")
    generate.add_argument("--output", help="override output file path from data.json")
    generate.add_argument("--width", type=int, help="override output width")
    generate.add_argument("--height", type=int, help="override output height")
    generate.add_argument("--fps", type=int, help="override frames per second")
    generate.add_argument("--codec", help="override ffmpeg video codec (e.g. libx264, libx265)")
    generate.add_argument("--crf", type=int, help="override ffmpeg quality (lower = better)")
    generate.add_argument("--format", choices=("jpg", "png"), help="temporary frame format")
    generate.add_argument("--quality", type=int, help="JPEG quality (default: 95)")
    generate.add_argument("--frames-dir", help="where to put temporary frames")
    generate.add_argument("--keep-frames", action="store_true", help="do not delete frames after encoding")
    generate.set_defaults(func=cmd_generate)

    preview = sub.add_parser("preview", help="render a single still frame")
    preview.add_argument("--data", default="data.json", help="path to data.json")
    preview.add_argument("--scene", type=int, default=1, help="scene number, starting at 1")
    preview.add_argument("--at", type=float, default=0.0, help="seconds into that scene")
    preview.add_argument("--out", default="output/preview.jpg", help="preview file path")
    preview.add_argument("--width", type=int, help="override output width")
    preview.add_argument("--height", type=int, help="override output height")
    preview.add_argument("--format", choices=("jpg", "png"), help="preview format")
    preview.add_argument("--quality", type=int, help="JPEG quality")
    preview.set_defaults(func=cmd_preview)

    check = sub.add_parser("check", help="validate data.json and list scenes/media")
    check.add_argument("--data", default="data.json", help="path to data.json")
    check.set_defaults(func=cmd_check)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (DataError, RuntimeError) as exc:
        raise SystemExit(f"kvg: {exc}") from exc
