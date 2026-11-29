# kiosk-video-generator

Turn an editable HTML layout into a high-resolution looping MP4 for a kiosk display.
The design lives in `layout/` (plain HTML, CSS and JS), the content lives in
`data.json`, and everything the layout references lives in `media/`.

## How it works

1. A tiny local web server serves the project folder, so `media/...` paths in
   `data.json` behave exactly like normal browser URLs.
2. Headless Chromium opens `layout/index.html` at the output resolution
   (e.g. 3840×2160). For every frame it calls `KVG.render(sceneData)` once per
   scene and `KVG.seek(progress, time, sceneIndex)` for each frame, then takes a
   screenshot.
3. `ffmpeg` stitches the frames into an MP4.

```
layout/index.html + style.css + script.js   ← design (edit these)
              +
data.json  +  media/*                        ← content
              ↓
      python -m kvg generate
              ↓
      output/kiosk-loop.mp4
```

## Setup

Python 3.10+ and `ffmpeg` are required.

```bash
python -m pip install -e .
python -m playwright install chromium
```

Check the setup:

```bash
python -m kvg check
```

## Run it

```bash
python -m kvg generate          # uses data.json and writes output/kiosk-loop.mp4
python -m kvg preview           # single still: output/preview.jpg
python -m kvg preview --scene 2 --at 1.5 --out output/scene2.png
python -m kvg generate --width 2560 --height 1440 --fps 30
python -m kvg generate --codec libx265 --crf 20
```

An installed entry point `kvg` is available too (`kvg generate`, `kvg check`, …).

## Editing the layout

- `layout/index.html` — structure. Elements with `data-field="key"` are filled
  from `data.json` with the matching key.
- `layout/style.css` — styling. Sizes use `vmin`, so the same layout works at
  1080p, 2K or 4K. `--accent` is set from the scene's `accent` value.
- `layout/script.js` — implements `KVG.render(data)` and `KVG.seek(progress, time, index)`.
  `render` receives the merged scene data; `KVG.seek` can drive any animation
  from `progress` (0 → 1 within the scene). If you don't need animation, leave
  `seek` alone.

You can add new fields: put `data-field="myField"` on an element and `myField`
in a scene's `data` object. No Python changes needed.

## `data.json`

| Key | Meaning | Default |
| --- | --- | --- |
| `output.file` | MP4 path, relative to the project folder | `output/kiosk-loop.mp4` |
| `output.width` / `output.height` | Output resolution in pixels | `3840` / `2160` |
| `output.fps` | Frames per second | `30` |
| `output.codec` | ffmpeg video codec | `libx264` |
| `output.crf` | ffmpeg quality (lower = better/larger) | `18` |
| `output.frame_format` | Temporary frames: `jpg` or `png` | `jpg` |
| `output.quality` | JPEG quality of temporary frames | `95` |
| `defaults` | Fields shared by every scene | `{}` |
| `scenes[]` | Ordered list of scenes | required |
| `scenes[].name` | Label shown in the layout footer | `scene-N` |
| `scenes[].duration` | Seconds this scene is on screen | required |
| `scenes[].data` | Fields passed to `KVG.render` | `{}` |

Scene `data` overrides `defaults`. Paths to local files in scene data are
automatically converted into URLs — use paths relative to the project root,
e.g. `"media/photo.jpg"` or `"media/clip.mp4"`. `kvg check` reports missing
files. Any string that points at an existing file is converted, so you can
nest paths inside arrays or objects too.

## Making a clean loop

The video plays the scenes back-to-back; for a seamless loop, make the last
frame of the last scene look like the first frame of the first scene (e.g. use
a progress bar that wraps to zero, and avoid fades that end on black unless
the video starts black too). `KVG.seek` receives `progress` for exactly this.

## Files

```
kiosk-video-generator/
├── layout/        HTML/CSS/JS design — edit this to change the look
├── media/         images/video used by data.json
├── output/        generated MP4s and previews (gitignored)
├── data.json      scenes, durations, content, output settings
├── kvg/           Python CLI implementation
└── README.md
```

## Troubleshooting

- `playwright` errors about a missing browser: run `python -m playwright install chromium`.
- `ffmpeg is not installed or not on PATH`: install ffmpeg (`sudo apt install ffmpeg`, `brew install ffmpeg`, …).
- Media isn't showing: run `kvg check`; paths are relative to the folder that
  contains `data.json`, not to `layout/`.
- Need pixel-perfect frames instead of high-quality JPEGs: set
  `"frame_format": "png"` in `data.json` (uses more disk space).
# kiosk-screen
