# AGENT.md — Kiosk Video Generator

Read this first if you are a new session (human or AI) picking up the project.

## 1. Goal

A university **Electronics & Communications Engineering department** digital-signage screen
(55–60" wall display, played from a USB flash drive). The screen shows one looping **MP4**
(2K and 4K versions) containing:

- header (university + department logos/names, static date — **no clock**, the video is fixed)
- weekly timetable, 4 academic stages (tabs, max 4 rows each: subject, room, time)
- faculty cards (photo, name, title, bio, tags) — rotating
- main media area: one video **or a playlist of videos and still images**, each with its own dwell,
  playing inside a 16:9 window; configurable empty-state message when there is no media
- announcements (colour-coded by level; paged)
- Arabic + English scientific quotes (مقولات العلماء) — rotating
- footer (website / note / email / phone)

The owner wants to change **only `data.json`** and run **`python3 generator.py`** to get new videos.
The layout/effects live in **`MOCKUP.html`** and can be edited by hand.

## 2. Decisions already made (do not re-litigate without asking)

- Python (not Go): the heavy work is Chromium (render) + ffmpeg (encode); Python only orchestrates.
- Layout is HTML/CSS (Chromium handles Arabic RTL shaping). Not Canva/Figma (can't read data.json, no free 4K video export).
- NOT a screen recording: frames are rendered deterministically at any resolution via
  Playwright `device_scale_factor`, so 2K/4K don't depend on the machine's screen.
- Design canvas is fixed **1920×1080 CSS px**. Output = canvas × scale (2560×1440 → 1.333×, 3840×2160 → 2×).
- All fading/sliding effects live **inside MOCKUP.html** (CSS + tiny JS engine), not in Python.
- The main video is NOT rendered by Chromium. The template leaves a **transparent hole**
  (`[data-video-slot]`); ffmpeg scales the real video into that hole *under* the transparent overlay.
- The user sets the loop length (`output.duration_seconds`); generator checks it so the loop is seamless.
- Design history: scaled-down typography for a 55–60" screen; no clock; lecturer photos are small
  portrait rectangles at the top-left of the card; header has three logo slots (university + college +
  department) with generic emblem fallbacks when logo files are missing. `media/college.png` is the
  supplied college mark; the other content is still placeholder.

## 3. How it works

```
data.json ──► generator.py ──► Jinja2 renders MOCKUP.html ──► build/page.html
                                   │
   Chromium (Playwright) loads page, calls  kiosk.setTime(t)  for each *unique* visual state,
   screenshots transparent PNG (omit_background) at 1920×1080 × scale
                                   │
   unique PNGs are hardlinked into a numbered frame sequence (one file per video frame)
                                   │
   ffmpeg:  black canvas + main video (scaled into the hole, looped) + PNG overlay sequence
                                   ▼
                       output/kiosk_2k.mp4   output/kiosk_4k.mp4
```

Why it is fast: the page is a pure function of time `t`. Between transitions nothing changes, so
`kiosk.signature(t)` returns the same string for every "hold" frame. The generator screenshots each
unique signature **once** (typically a few hundred shots, not thousands) and reuses it. Disable with `--no-dedupe`.

## 4. File layout

```
AGENT.md          this file
MOCKUP.html       Jinja2 template + CSS + carousel engine (edit layout/effects here)
data.json         ALL content and timings (edit content here)
generator.py      CLI: python3 generator.py [options]
requirements.txt  pip deps (jinja2, playwright)
media/            logos, lecturer photos, main video (paths are referenced from data.json)
build/            generated: page.html, preview.html, temp frames (safe to delete)
output/           generated: kiosk_2k.mp4, kiosk_4k.mp4, still_*.png
```

## 5. data.json reference

Missing keys fall back to defaults inside `generator.py` (`DEFAULTS`). Media paths are relative to data.json.

| Section | Keys |
|---|---|
| `output` | `dir`, `basename`, `fps`, `duration_seconds`, `resolutions` (`{"2k":[2560,1440],"4k":[3840,2160]}`), `codec` (`h264`/`h265`), `crf`, `preset`, `gpu` (default `true`; NVENC when available, else CPU fallback) |
| `branding` | `university_name`, `college_name`, `department_name`, `department_name_ar`, `university_logo`, `college_logo`, `department_logo` |
| `date` | `mode` (`auto` = date when generating, or `fixed`), `weekday_format`, `date_format` (strftime), `weekday`, `text` (used when fixed) |
| `main_video` | **either** legacy `path` **or** `items[]`; shared `badge`, `category`, `title`, `description`, `dwell`, `fit` (`cover`/`contain`), `audio` (bool); empty state `empty_badge`, `empty_text`, `empty_description`. Each item: `{type: video\|image, path, dwell, badge?, category?, title?, description?, fit?, audio?}` — omitted caption/fit/audio keys inherit from the top level. |
| `timetable` | `title`, `subtitle`, carousel keys, `stages[]` → `{label, rows[]}`; rows → `{subject, room, start, end}` (max 4 rows) |
| `staff` | `title`, carousel keys, `members[]` → `{name, title, bio, photo, initials, tags[]}` (no photo → initials avatar) |
| `announcements` | `title`, `subtitle`, `per_page`, carousel keys (per **page**), `entries[]` → `{level, tag, category, date, title, text}`; level: `urgent`, `change`, `deadline`, `event`, `notice`; `empty_text` shown when `entries` is empty |
| `quotes` | `title_ar`, `subtitle`, carousel keys, `entries[]` → `{ar, en, author, role}`, `empty_text` shown when `entries` is empty |
| `footer` | `website`, `center_text`, `email`, `phone` |

Carousel keys (timetable, staff, announcements, quotes): `dwell` (seconds per slide), `transition`
(seconds), `effect` (`fade`, `slide`, `slide-up`, `zoom`, `none`), `offset` (seconds, staggers carousels).

**Empty states.** `load_data()` → `normalize_media()` turns `main_video` into `d["media"]`, an ordered list of
uniform items (`type` = `video` / `image` / `empty`). Missing files are warned and skipped. If nothing usable
remains, one synthetic `empty` item is created from `main_video.empty_badge` / `empty_text` /
`empty_description`. Announcements and quotes render their `.empty-state` slide directly from their
`empty_text`; no wording is hardcoded in the template. `finalize_media()` snaps dwells to whole frames,
computes `d["media_cycle"]`, and adds a `media` carousel with a `dwells[]` array so the JS engine can
use per-item durations.

**Media compositing.** `encode()` opens each item as an ffmpeg input (`-stream_loop -1` for videos,
`-loop 1` for images), trims each to its `dwell`, scales/crops or pads it into `[data-video-slot]`,
and `concat`s the segments into one track. The track is repeated enough times to cover the full
duration, then placed under the transparent PNG overlay. `--still` trims the track at `t % media_cycle`
so a still shows the item that is live at that time. Audio is built from video items and silence for
image items; it is skipped for stills.

## 6. MOCKUP.html conventions

- Jinja2 variables/loops (`{{ branding.department_name }}`, `{% for p in staff.members %}`).
  Autoescape is ON (use `|safe` only for trusted HTML).
- `<style>` and the engine `<script>` are wrapped in `{% raw %}…{% endraw %}`; do not put Jinja inside them.
- Avoid dict-method names as keys in data (`items`, `keys`, `values`…) — that is why lists are called `entries`/`members`.
- **Carousel**: an element with `data-carousel="name"` whose direct children have class `slide`.
  The engine sets `--p` (0..1 visibility) and `--s` (+1 incoming, −1 outgoing) on each slide.
  Effects are plain CSS keyed on `data-fx` (see `[data-fx="slide"] > .slide` …). Several elements may share one name
  (e.g. timetable tabs + timetable panels are both `tt`, so they stay in sync).
  Add a new effect = add a CSS rule + use its name in data.json.
- Timings/effects come from `window.KIOSK.carousels` (generated from data.json).
- **Video hole**: `[data-video-slot]` must stay transparent. Its bounding box is where ffmpeg places the video.
  Keep the 14px `box-shadow` spread frame (it hides the video's square corners behind the rounded hole).
  Nothing opaque may sit *under* the slot: `.panel.video` has no background, and the page background is a
  separate `#bg` layer that the engine clips with a rounded-rect hole (`punch()` in the engine script).
  If the video shows up black/dark in the output, something opaque is covering the hole.
- Anything time-dependent that you add must be driven from `kiosk.onTime(fn)` and, if it changes between
  frames, contribute to `kiosk.sigExtra` — otherwise dedupe will freeze it (or run with `--no-dedupe`).
- Render mode: viewport exactly 1920×1080, `html/body` transparent. Preview mode scales to the window and plays live.

## 7. Seamless loop rules

Each carousel has cycle length `count × dwell`. For a perfect loop `output.duration_seconds` must be a multiple of **every** cycle
(offsets don't matter). `python3 generator.py --check` prints the cycles, the LCM, and warns otherwise.
The media cycle is the **sum of all item dwells**; it must also divide the duration. Each video should fit its
own slot a whole number of times (generator warns using ffprobe). Also `duration × fps` must be an integer.

## 8. Commands

```
pip install -r requirements.txt
playwright install chromium            # one-time; also needs ffmpeg + ffprobe on PATH

python3 generator.py --check           # validate + loop report, no rendering
python3 generator.py --preview         # build/preview.html, live preview in browser (plays real video)
python3 generator.py --still 12        # PNG still at t=12s (all resolutions or --res 2k) → output/still_*.png
python3 generator.py                   # full build: 2K + 4K MP4
python3 generator.py --res 4k --duration 80 --fps 30 --workers 4
python3 generator.py --no-dedupe --keep-temp
python3 generator.py --no-gpu                   # force libx264/libx265 even with a GPU
```

Rendering and encoding print live progress bars. With `output.gpu: true` (default) the encoder is
`h264_nvenc` / `hevc_nvenc` when an NVIDIA GPU and ffmpeg's NVENC encoder are present; otherwise it
falls back to `libx264` / `libx265`.

Browser: Playwright's Chromium is used first; if it isn't installed the generator falls back to a system
`google-chrome`/`chromium` on PATH, or the executable in the `KIOSK_CHROME` environment variable.

## 9. Troubleshooting

- *Arabic looks wrong / boxes*: install an Arabic font (Noto Naskh Arabic, Amiri) on the machine that renders, or add `@font-face` in MOCKUP.html.
- *Media missing in output*: check `main_video.path` / `main_video.items[].path` and each item's `type`; bad items are
  warned and skipped, and if none remain the `empty_text` state is used.
- *Wrong "no announcements / no quotes / no media" wording*: edit the matching `empty_text` in `data.json`.
- *USB player won't play 4K*: use `"codec":"h264"`, `fps` 30; some players only accept 4K@30 H.264/H.265. Try `2k`.
- *Seam jumps*: fix `duration_seconds` per section 7.
- *Slow*: raise `--workers`, use `"preset":"fast"`, or raise `crf` (higher number = smaller/faster).

## 10. Status / TODO

- [x] Template, data.json, generator written and tested (Linux, system Chrome + ffmpeg): `--check`, `--still`, and a
      12s test encode at 2K and 4K (correct sizes/frame counts; 180 frames needed only 56 screenshots).
      Loop seam verified: page state at t=0, 40, 80 identical for the default data.json.
- Observed speed (4K, 15fps test): about 10 fps encode, so expect roughly 1–3 minutes for a 40s @ 30fps loop.
- Not yet tested: Windows/macOS, `--no-dedupe`, `codec: h265`, `main_video.audio: true`, real photos/logos.
- [x] College logo supplied (`media/college.png`). Owner to supply: university + department logos, lecturer
       photos, real timetable/staff/announcements/quotes, main video, Arabic font if needed.
- [x] Multiple main media items (videos + images) with per-item dwell and cycling; configurable empty states
       for announcements, quotes and media. Tested with a 2-item playlist (4s video + 6s image, 10s cycle)
       and with all three lists empty.
- [ ] Optional ideas: background music, fades between media items, caption timeline within one video.
