# Commands, setup and troubleshooting

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # jinja2, playwright
python -m playwright install chromium    # optional: a system chromium/google-chrome on PATH also works
# ffmpeg + ffprobe must be on PATH
```

Browser lookup: `$KIOSK_CHROME` if set → Playwright's Chromium → `google-chrome` / `chromium` /
`chromium-browser` on PATH.

## CLI

```text
python generator.py [--data FILE] [--template FILE]
                    [--check] [--preview] [--still T] [--res NAME ...]
                    [--pipeline sections|full] [--sync fit|lcm|longest]
                    [--duration S] [--cycles N] [--fade S] [--fps N]
                    [--workers N] [--no-gpu] [--no-dedupe] [--keep-temp]
```

| Option | Meaning |
| --- | --- |
| `--data FILE` | data file (default `data.json`); media paths resolve relative to it |
| `--template FILE` | template in the repo root (default `MOCKUP.html`) |
| `--check` | validate, print the plan + loop report, no rendering |
| `--preview` | write `build/preview.html` and open it (plays the real media; music is not played) |
| `--still T` | PNG still at `t = T` s → `output/still_<res>.png` |
| `--res NAME` | build only this resolution from `output.resolutions` (repeatable) |
| `--pipeline` | `sections` (default) or `full` — see [pipelines.md](pipelines.md) |
| `--sync` | sections loop rule: `fit` (default), `lcm`, `longest` |
| `--duration S` | force the loop length (full pipeline; in sections it fixes the loop and `fit` retimes to it) |
| `--cycles N` | duration = N × media playlist cycle (wins over `--duration`) |
| `--fade S` | override `main_video.fade` |
| `--fps N` | override `output.fps` |
| `--workers N` | parallel screenshot browsers (default min(4, CPUs)) |
| `--no-gpu` | force libx264/libx265 |
| `--no-dedupe` | screenshot every frame (debug) |
| `--keep-temp` | keep `build/tmp_<res>/` |

Encoder: with `output.gpu: true` and an NVIDIA GPU + ffmpeg NVENC, `h264_nvenc` / `hevc_nvenc`
(`preset` fast/medium/slow → p3/p4/p5, `crf` → `-cq`); otherwise `libx264` / `libx265`. Output is bt709
yuv420p with `+faststart`; AAC 192k audio when there is any audio.

## Outputs

```text
build/page.html          render-mode page
build/preview.html       live preview
build/tmp_<res>/         temporary frames (full: unique/ + seq/; sections: base.png + <section>/unique|seq)
output/<basename>_<res>.mp4
output/still_<res>.png
```

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Arabic shows as boxes | install Noto Naskh Arabic / Amiri / Noto Kufi Arabic, or add `@font-face` |
| Media window black | something opaque covers `[data-video-slot]` |
| Media missing | check `main_video.path` / `items[].path` and `type`; bad items are warned and skipped |
| A panel is frozen in the sections video | its animated content is not inside a `data-section` element ([template.md](template.md#sections-data-section)) |
| Dwell differs from data file | `section_sync: fit` retimed it for a seamless loop; use `--sync lcm` to keep exact dwells |
| Loop jumps at the seam | sections: use `fit` or `lcm`; full: use a duration from the `--check` LCM, or `main_video.cycles` |
| Fade looks like a hard cut | `fade` needs ≥ 2 media items and is clamped to the shortest dwell |
| No music | readable `music.items` and at least one image slot; music is silent during video slots by design |
| Music title never shows | `show_title`, `title_duration`; it only shows during image slots |
| USB player won't play 4K | `codec: h264`, 30 fps, or use the 2K file |
| Chromium won't start | `python -m playwright install chromium` or set `KIOSK_CHROME` |
| Slow | sections pipeline (default), more `--workers`, `preset: fast`, lower `fps`, higher `crf` |
