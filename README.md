# kiosk-screen

**Department digital-signage video generator.** Edit one JSON file, run one command, and get seamless **2K + 4K looping MP4s** for a wall-mounted display.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Playwright](https://img.shields.io/badge/render-Playwright-45A321?logo=playwright&logoColor=white)
![ffmpeg](https://img.shields.io/badge/encode-ffmpeg-808080?logo=ffmpeg&logoColor=white)
![Canvas](https://img.shields.io/badge/canvas-1920%C3%971080-6C4DF6)

> Built for an **Electronics & Communications Engineering** department display (55–60" screen, played from a USB stick). The loop packs a header, weekly timetable, faculty cards, a real department video, colour-coded announcements, Arabic/English science quotes, and a footer — with **no live clock**, so the exported video is always identical.

---

## ✨ What it does

- **One source of truth** — all content and timings live in [`data.json`](data.json).
- **Editable design** — layout, typography and transitions live in [`MOCKUP.html`](MOCKUP.html) (plain HTML/CSS + a tiny deterministic JS carousel engine).
- **True 2K & 4K** — the design is rendered at a fixed 1920×1080 canvas and scaled by Chromium (`1.333×` / `2×`), independent of your monitor.
- **Fast** — the page is a pure function of time `t`; identical "hold" frames are deduplicated, so a 40-second loop needs only a few hundred screenshots instead of 1200.
- **Real video in the frame** — `ffmpeg` composites `media/main.mp4` into a transparent hole in the overlay. Chromium never re-renders the video.
- **Bilingual** — Arabic RTL quotes are shaped by Chromium; fallbacks are provided for missing logos and photos.
- **Seamless by design** — `--check` verifies that the loop duration is a multiple of every carousel cycle.

---

## 🚀 Quick start

Requires Python 3.10+, `ffmpeg`/`ffprobe` on `PATH`, and Chromium via Playwright.

```bash
# 1. dependencies
python -m pip install -r requirements.txt
python -m playwright install chromium

# 2. validate content + loop timing (no rendering)
python generator.py --check

# 3. optional: live browser preview of the layout
python generator.py --preview

# 4. build both videos
python generator.py
```

Results land in `output/`:

```
output/
├── kiosk_2k.mp4     # 2560 × 1440
└── kiosk_4k.mp4     # 3840 × 2160
```

---

## 🧠 How it works

```mermaid
flowchart LR
    A["data.json<br/><i>content + timings</i>"] --> B["generator.py"]
    C["MOCKUP.html<br/><i>CSS + carousel engine</i>"] --> B
    B --> D["build/page.html<br/><i>Jinja-rendered</i>"]
    D --> E["Chromium<br/><i>kiosk.setTime(t)</i>"]
    E --> F["transparent PNGs<br/><i>deduped by signature</i>"]
    G["media/main.mp4"] --> H["ffmpeg composite"]
    F --> H
    H --> I["output/kiosk_2k.mp4"]
    H --> J["output/kiosk_4k.mp4"]
```

The overlay is transparent where the video belongs. `ffmpeg` places the looping main video *under* it, scaled and cropped into the slot's bounding box, then encodes with bt709 colour and `+faststart` for USB players.

---

## 🎛 What you edit

| File | Purpose | Notes |
| --- | --- | --- |
| [`data.json`](data.json) | **All content and timings** | Branding, static date, timetable, staff, announcements, quotes, footer, main video, output settings |
| [`MOCKUP.html`](MOCKUP.html) | **Look, layout and effects** | Jinja template with CSS and a `<script>` engine wrapped in `{% raw %}`; edit freely |
| [`media/`](media/) | **Assets** | Logos, staff photos, `main.mp4`; paths are relative to `data.json` |
| [`generator.py`](generator.py) | Orchestration | Only touch this to change rendering/encoding behaviour |
| [`AGENT.md`](AGENT.md) | Full technical spec | Read this first if you're a new session or contributor |

### `data.json` at a glance

| Section | What it controls |
| --- | --- |
| `output` | `dir`, `basename`, `fps`, `duration_seconds`, `resolutions` (`2k`, `4k`), `codec` (`h264`/`h265`), `crf`, `preset` |
| `branding` | University/college/department names (EN + AR) and two logo slots |
| `date` | `auto` (at generation time) or `fixed` with `weekday` / `text` |
| `main_video` | Path, badge, category, title, description, `fit`, `audio` |
| `timetable` | `stages[]` → up to 4 rows of `subject`, `room`, `start`, `end` |
| `staff` | `members[]` → `name`, `title`, `bio`, `photo`, `initials`, `tags[]` |
| `announcements` | `entries[]` → `level`, `tag`, `category`, `date`, `title`, `text`; paged with `per_page` |
| `quotes` | Arabic + English quote `entries[]` with `author` and `role` |
| `footer` | Website, centre note, email, phone |

Each carousel (timetable, staff, announcements, quotes) accepts `dwell`, `transition`, `effect` (`fade`, `slide`, `slide-up`, `zoom`, `none`) and `offset` to stagger it. Missing media is skipped with a warning; logos fall back to generic emblems and photos to initials.

---

## ⚙️ CLI reference

```text
python generator.py [options]
```

| Option | What it does |
| --- | --- |
| `--check` | Validate data and print the loop report; no rendering |
| `--preview` | Write `build/preview.html` and open a live, playing preview |
| `--still 12` | Render a PNG still at `t=12s` (use `--res 2k` for one size) |
| `--res 4k` | Build only one resolution (repeatable) |
| `--duration 80` | Override `output.duration_seconds` |
| `--fps 30` | Override frame rate |
| `--workers 4` | Parallel screenshot workers |
| `--no-dedupe` | Screenshot every frame (slow, useful for debugging effects) |
| `--no-gpu` | Force CPU encoding even when an NVIDIA GPU is available |
| `--keep-temp` | Keep `build/tmp_*` frame sequences |
| `--data`, `--template` | Use an alternate data file or Jinja template |

Rendering and encoding show live in-place progress bars. Encoding automatically uses **NVENC** when an NVIDIA GPU and the matching encoder are available, and falls back to `libx264` / `libx265` otherwise. Set `"gpu": false` in `output` to disable this permanently.

Examples:

```bash
python generator.py --res 4k --duration 80 --fps 30 --workers 4
python generator.py --still 5 --res 2k
python generator.py --no-dedupe --keep-temp
```

If Playwright's bundled Chromium is unavailable, the generator falls back to a system `google-chrome` / `chromium`, or the executable in `KIOSK_CHROME`.

---

## 🔁 Seamless loops

For a perfect seam, `duration_seconds` must be a multiple of **every** carousel cycle (`slide count × dwell`). Offsets don't matter. The main video should also fit a whole number of times. `--check` prints the cycles, their LCM, and warns about problems:

```text
Loop: 40s @ 30fps
  tt      4 slides x 10s = 40s cycle  OK
  staff   4 slides x 10s = 40s cycle  OK
  quotes  4 slides x 10s = 40s cycle  OK
  ann     2 slides x 20s = 40s cycle  OK
  loop-safe durations: multiples of 40s  (40, 80, 120, ...)
```

---

## 📁 Project structure

```text
kiosk-screen/
├── AGENT.md          # full spec / handover notes
├── MOCKUP.html       # layout + effects (Jinja template)
├── data.json         # ALL content and timings
├── generator.py      # CLI: render + composite + encode
├── requirements.txt  # jinja2, playwright
├── media/            # logos, staff photos, main video  (your assets)
├── build/            # generated page.html, preview.html, temp frames
└── output/           # generated kiosk_2k.mp4, kiosk_4k.mp4, stills
```

---

## 🛠 Troubleshooting

<details>
<summary><b>Arabic renders as boxes</b></summary>

Install an Arabic font such as **Noto Naskh Arabic** or **Amiri** on the rendering machine, or add an `@font-face` rule in `MOCKUP.html`.

</details>

<details>
<summary><b>The main video is black or missing in the output</b></summary>

Check `main_video.path`. The slot must stay transparent: `.panel.video` has no background and `#bg` is clipped by the `punch()` routine in the engine. If something opaque is placed under `[data-video-slot]`, it will cover the video.

</details>

<details>
<summary><b>The USB player won't play 4K</b></summary>

Use `"codec": "h264"` and `fps` 30; some players only accept 4K@30 H.264/H.265. Try the 2K output if needed.

</details>

<details>
<summary><b>The loop jumps at the seam</b></summary>

Run `python generator.py --check` and make `duration_seconds` a multiple of the printed loop-safe value.

</details>

<details>
<summary><b>Rendering is slow</b></summary>

Increase `--workers`, use `"preset": "fast"`, or raise `crf` (higher = smaller and faster).

</details>

---

## 📌 Status

Template, data and generator are written and tested on Linux: `--check`, `--still` and a 12-second 2K/4K encode produced the expected sizes and frame counts, with the loop seam verified at `t = 0, 40, 80`. Real logos, lecturer photos, timetable, announcements, quotes and the department video are **placeholder content** in [`data.json`](data.json) — replace them before deployment.

For deeper implementation notes and the list of open TODOs, see **[AGENT.md](AGENT.md)**.
