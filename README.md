# kiosk-screen

**Department digital-signage video generator.** Edit one JSON file, run one command, and get seamless **2K + 4K looping MP4s** for a wall-mounted display.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Playwright](https://img.shields.io/badge/render-Playwright-45A321?logo=playwright&logoColor=white)
![ffmpeg](https://img.shields.io/badge/encode-ffmpeg-808080?logo=ffmpeg&logoColor=white)
![60 fps](https://img.shields.io/badge/output-60%20fps-6C4DF6)

> 📘 **New here? Start with the [step-by-step usage guide](USAGE.md).** For implementation notes, see [CLAUDE.md](CLAUDE.md) and [docs/](docs/).

Built for an **Electronics & Communications Engineering** department display (55–60" screen, played from a USB stick). The loop shows a static header with university / college / department logos, a weekly timetable, rotating faculty cards, a real department video, colour-coded announcements, Arabic/English science quotes, and a footer — with **no live clock**, so the exported video is always identical.

---

## ✨ Highlights

- **One source of truth** — all content and timings live in [`data.json`](data.json).
- **Editable design** — layout, typography and transitions live in [`MOCKUP.html`](MOCKUP.html).
- **True 2K & 4K @ 60 fps** — a fixed 1920×1080 canvas is scaled by Chromium, independent of your monitor.
- **Fast** — the default *sections pipeline* renders each moving panel (timetable, quotes, staff, announcements, captions, music card) once for its own cycle as a small clip and lets ffmpeg loop and tile them; the longest section sets the loop length and the others are retimed to fit it. Layout boxes are read from `MOCKUP.html` (`data-section`), so redesigns need no generator changes. See [docs/pipelines.md](docs/pipelines.md).
- **Media playlists** — mix several videos and images in the centre frame, each with its own `dwell`; the old single-file setup still works.
- **Crossfades + cycle-based duration** — fade between every media item (including the wrap back to the first); set `cycles` and the loop length follows the playlist instead of a stopwatch.
- **Cycling background music** — add named audio tracks that repeat with their own dwells and show a short title card in a chosen corner; during video slots the music pauses so the clip's own sound wins, then resumes from the same point on the next image.
- **Configurable empty states** — write your own "no announcements / no quotes / no media" messages in `data.json`.
- **Real video in the frame** — ffmpeg composites the media track into a transparent hole in the overlay.
- **GPU when available** — NVENC is detected automatically; otherwise it falls back to libx264/libx265.
- **Live progress bars** for both rendering and encoding.
- **Arabic RTL** quotes are shaped by Chromium; missing logos/photos fall back to emblems and initials.

---

## 🚀 Quick start

```bash
python -m pip install -r requirements.txt
python -m playwright install chromium

python generator.py --check      # validate data + loop timing
python generator.py --preview    # open the live layout in a browser
python generator.py              # build both videos
```

Results (name and folder come from `output.basename` and `output.dir`, e.g. `"dir": "/home/me/Videos", "basename": "week1"` → `/home/me/Videos/week1_2k.mp4`):

```
output/
├── kiosk_2k.mp4
└── kiosk_4k.mp4
```

Already set up in this folder? Use `source .venv/bin/activate` first.

---

## 🧠 How it works

```mermaid
flowchart LR
    A["data.json<br/><i>content + timings</i>"] --> B["generator.py"]
    C["MOCKUP.html<br/><i>CSS + carousel engine</i>"] --> B
    B --> D["build/page.html"]
    D --> E["Chromium<br/><i>kiosk.setTime(t)</i>"]
    E --> F["static base PNG +<br/>one looping clip per moving section<br/><i>deduped</i>"]
    G["media/ videos + images"] --> H["ffmpeg composite"]
    K["media/ music tracks"] --> H
    F --> H
    H --> I["output/kiosk_2k.mp4"]
    H --> J["output/kiosk_4k.mp4"]
```

By default (*sections pipeline*) Chromium shoots one static base image plus, for each moving panel (`data-section` in the template), a small clip covering exactly one of that panel's cycles; ffmpeg loops each clip in place. The longest section sets the loop length and the other carousels are retimed to fit it ([docs/pipelines.md](docs/pipelines.md)). `--pipeline full` keeps the original whole-frame renderer.

The overlay is transparent where the video belongs. ffmpeg places the looping main video *under* it, then encodes with bt709 colour and `+faststart` for USB players. Music tracks are mixed into the same soundtrack around video slots: a video uses its own audio (or silence if muted) while the music clock is paused, and the next image resumes music from that exact offset. The overlay shows each track's title briefly via `kiosk.setTime(t)`, only while music is audible.

---

## 🎛 What to edit

| File | Purpose |
| --- | --- |
| [`data.json`](data.json) | **Content and timings** — branding, date, timetable, staff, announcements, quotes, footer, video, output |
| [`MOCKUP.html`](MOCKUP.html) | **Look and effects** — HTML, CSS and the tiny carousel engine |
| [`media/`](media/) | **Assets** — `college.png` is the supplied college logo; add logos, staff photos, `main.mp4` and music files here |
| [`generator.py`](generator.py) | Orchestration — only change this for renderer/encoder behaviour |

`data.json` sections: `output`, `branding`, `date`, `main_video`, `music`, `timetable`, `staff`, `announcements`, `quotes`, `footer`. Each carousel accepts `dwell`, `transition`, `effect` and `offset`. `main_video` takes either one `path` or an `items[]` playlist of videos/images with per-item `dwell`, plus `fade`, `transition` and `cycles`; `announcements`, `quotes` and `main_video` each have an `empty_text` message for when there is nothing to show. `music.items[]` holds named audio tracks with optional per-track `dwell`; `title_duration`, `title_position` and `show_title` control the on-screen name card, which is hidden during video slots. See [USAGE.md](USAGE.md) for copy-paste examples.

---

## ⚙️ Commands

```text
python generator.py [--check] [--preview] [--still T] [--res 2k|4k]
                    [--duration S] [--cycles N] [--fade S] [--fps N]
                    [--workers N] [--no-gpu] [--no-dedupe] [--keep-temp]
                    [--data FILE] [--template FILE]
                    [--pipeline sections|full] [--sync fit|lcm|longest]
```

| Option | Meaning |
| --- | --- |
| `--check` | Validate data and print the loop report; no rendering |
| `--preview` | Write `build/preview.html` and open a live preview |
| `--still 12` | PNG still at `t=12s` |
| `--res 4k` | Build only one resolution (repeatable) |
| `--duration`, `--fps` | Override values from `data.json` |
| `--cycles N` | Play the media playlist N times; duration becomes N × media cycle |
| `--fade S` | Override `main_video.fade` (seconds) |
| `--workers 4` | Parallel screenshot workers |
| `--no-gpu` | Force CPU encoding even with an NVIDIA GPU |
| `--no-dedupe` | Screenshot every frame (debugging) |
| `--keep-temp` | Keep `build/tmp_*` frame sequences |
| `--pipeline full` | Legacy whole-frame renderer (default `sections`) |
| `--sync lcm` | Sections pipeline: keep exact dwells, loop = LCM of all cycles (default `fit`; `longest` also available) |

---

## 🔁 Seamless loops

> With the default sections pipeline you rarely need this: the loop length is taken from the longest moving section and the other carousels are retimed to repeat a whole number of times inside it (`--check` prints the plan). The rules below apply to `--pipeline full`.

`duration_seconds` must be a multiple of every carousel cycle (`slide count × dwell`) and of the media cycle (`sum of item dwells`). With images only, it must also be a multiple of the music cycle (`sum of track dwells`); with a mixed playlist it is the *image-only time over the whole loop* that must divide the music cycle, because the clock pauses during videos. Or set `main_video.cycles` / `--cycles`: the generator then computes duration as `cycles × media cycle` and keeps the other carousels in step. `--check` prints the safe values:

```text
  tt      4 slides x 3.5s = 14s cycle  OK
  staff   4 slides x 3.5s = 14s cycle  OK
  quotes  4 slides x 3.5s = 14s cycle  OK
  ann     2 slides x 7s = 14s cycle  OK
  loop-safe durations: multiples of 14s  (14, 28, 42, ...)
  media   2 items (video+image): 4s + 10s = 14s cycle, 2 cycle(s)  OK
          fade 0.5s at every boundary, including the wrap to item #1
  music   2 tracks: 4s + 5s = 9s cycle  OK
          'NOW PLAYING' title for 2s at top-left on each track
```

With `main_video.fade` set, each transition finishes exactly on a dwell boundary; the final one fades from the last item back into the first at the loop point. Music uses the same cycle idea: each track owns a slot, and the title card appears only for the first `title_duration` seconds of that slot.

---

## 📁 Project structure

```text
kiosk-screen/
├── README.md          # this file
├── USAGE.md           # 👈 step-by-step guide
├── CLAUDE.md          # docs entry point
├── docs/              # architecture, pipelines, data reference, template, media/music, commands, status
├── test-data.json     # real-content data file for test builds
├── MOCKUP.html        # layout + effects (Jinja template)
├── data.json          # ALL content and timings
├── generator.py       # render + composite + encode
├── requirements.txt   # jinja2, playwright
├── media/             # college.png + your other assets
├── build/             # generated: page.html, preview.html, temp frames
└── output/            # generated: MP4s and stills
```

---

## 🛠 Troubleshooting

See the [troubleshooting table in USAGE.md](USAGE.md#8-troubleshooting) for Arabic fonts, black video windows, USB playback, loop seams and missing media.

---

## 📌 Status

Template, data and generator are tested on Linux: `--check`, `--still`, and 2K/4K encodes produced the expected sizes and frame counts, with the loop seam verified at `t = 0, 40, 80`. Crossfades and cycle-driven duration were tested with a 4s video + 10s picture, 0.5s fade, 2 cycles = 28s at 60 fps. Cycling music was tested with two audio tracks (4s + 5s, titles at top-right for 2s) in an image-only 18s loop: full 2K/60 fps output, AAC audio switching at 4s/9s and repeating, and title card visible only for the first 2s of each track. Pause/resume was tested with an 880 Hz video, a 440 Hz image and a 660 Hz image: audio measured 880/440/660 Hz in the first cycle, 880/440/660 Hz again in the second, and the title card was hidden throughout both video slots. `media/college.png` is the supplied college mark; the other content is still placeholder. The sections pipeline (default) was checked against full-page stills (codec-noise-level difference) and built `test-data.json` at 2K + 4K, 120s @ 60 fps: 774 small section screenshots in under 25s per resolution, with CPU encoding taking most of the time. See [docs/status.md](docs/status.md) for the full TODO list.
