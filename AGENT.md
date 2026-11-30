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
  playing inside a 16:9 window, with optional crossfades at every boundary and a duration derived from
  the number of playlist cycles; configurable empty-state message when there is no media
- optional background-music playlist (named tracks, per-track dwell, short title card in a corner) that pauses during video slots and resumes from the same music-clock offset on the next image, with a short fade at every video boundary so it sounds like a pause rather than a restart; a clip's own audio wins while it plays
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
- Loop length is either `output.duration_seconds` (legacy) or, when `main_video.cycles` / `--cycles` is
  given, `cycles × media cycle`. In both cases the generator checks it so the loop is seamless.
- Media crossfades use ffmpeg `xfade` inside the media track — NOT a whole-frame fade over the whole design.
  Each transition ends on a dwell boundary; the final wrap transition ends exactly at the loop point.
- Music is an ffmpeg audio track, not browser audio. It is active only when the main media playlist has **no**
  video; one video is enough to disable it so the video soundtrack is heard. Track dwells (probed duration by
  default) repeat to fill the loop; the title card in `MOCKUP.html` uses the same dwells and is part of `kiosk.signature()`.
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
   ffmpeg:  black canvas + xfade media playlist (scaled into the hole, looped)
            + PNG overlay + video audio during clips, paused/resumed music on images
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
| `main_video` | **either** legacy `path` **or** `items[]`; shared `badge`, `category`, `title`, `description`, `dwell`, `fit` (`cover`/`contain`), `audio` (bool, default `true` for video; set `false` to mute), `fade` (crossfade seconds, default `0`), `transition` (xfade effect name, default `fade`), `cycles` (playlist repeats; `0` = use `duration_seconds`); empty state `empty_badge`, `empty_text`, `empty_description`. Each item: `{type: video\|image, path, dwell, badge?, category?, title?, description?, fit?, audio?}` — omitted caption/fit/audio keys inherit from the top level. |
| `music` | `items[]` → `{path, title?, dwell?}` (`dwell` defaults to probed file duration), `title_duration` (seconds, default `2`), `title_position` (`top-left`/`top-right`/`bottom-left`/`bottom-right`), `show_title` (bool), `title_label` (default `NOW PLAYING`), `pause_fade` (seconds, default `0.4`; `0` disables). Legacy `path` + `title` also make one track. Active alongside video: it pauses for video slots and resumes on image slots. |
| `timetable` | `title`, `subtitle`, carousel keys, `stages[]` → `{label, rows[]}`; rows → `{subject, room, start, end}` (max 4 rows) |
| `staff` | `title`, carousel keys, `members[]` → `{name, title, bio, photo, initials, tags[]}` (no photo → initials avatar) |
| `announcements` | `title`, `subtitle`, `per_page`, carousel keys (per **page**), `entries[]` → `{level, tag, category, date, title, text}`; level: `urgent`, `change`, `deadline`, `event`, `notice`; `empty_text` shown when `entries` is empty |
| `quotes` | `title_ar`, `subtitle`, carousel keys, `entries[]` → `{ar, en, author, role}`, `empty_text` shown when `entries` is empty |
| `footer` | `website`, `center_text`, `email`, `phone` |

Carousel keys (timetable, staff, announcements, quotes): `dwell` (seconds per slide), `transition`
(seconds), `effect` (`fade`, `slide`, `slide-up`, `zoom`, `none`), `offset` (seconds, staggers carousels).
The generated `media` carousel uses `dwells[]`, `transition` = `main_video.fade`, and
`transition_at: "end"` so captions crossfade at the same boundaries as the ffmpeg media track.

**Empty states.** `load_data()` → `normalize_media()` turns `main_video` into `d["media"]`, an ordered list of
uniform items (`type` = `video` / `image` / `empty`). Missing files are warned and skipped. If nothing usable
remains, one synthetic `empty` item is created from `main_video.empty_badge` / `empty_text` /
`empty_description`. Announcements and quotes render their `.empty-state` slide directly from their
`empty_text`; no wording is hardcoded in the template. `finalize_media()` snaps dwells/fade to whole
frames, clamps the fade to the shortest dwell, computes `d["media_cycle"]` and `d["media_fade"]`, adds a
`media` carousel with a `dwells[]` array, and resolves the duration (`cycles × media_cycle` when cycles
are set).

**Media compositing.** `encode()` opens each item as an ffmpeg input (`-stream_loop -1` for videos,
`-loop 1` for images), trims/scales it into `[data-video-slot]`, then builds one cycle:
- `fade == 0`: `concat` the segments trimmed to `dwell`.
- `fade > 0`: extend each segment by `fade` and chain `xfade=transition=<name>:duration=<fade>:offset=<boundary-fade>`
  at every boundary; append a short segment from item #1 and xfade into it at `offset=cycle-fade`. The
  result has length exactly `sum(dwells)` and the last fade ends on the loop point.

The cycle track is repeated (via per-cycle filter graphs, not an in-memory `loop` filter) to cover the
full duration, then placed under the transparent PNG overlay. `--still` trims at `t % media_cycle`.
Audio mirrors the same boundaries with `afade` + `adelay` + `amix` (or plain `concat` when no fade).
Real video audio sources are split with `asplit` before the per-repeat filter chains so a pad is never
consumed twice; videos without an audio stream, or with `audio: false`, get silence instead.

**Music.** `normalize_music()` validates `music.items[]` (paths relative to `data.json`); `finalize_music()`
probes each file's duration when `dwell` is omitted, snaps to whole frames, validates the corner, clamps the
title duration and `pause_fade`, and sets `d["music"]["active"]`. Music stays active even when a video exists. It records
`media_slots[]`, `music_offsets[]` (the music-clock position at each slot), `music_span` (non-video seconds
per media cycle), `fade` and `pause_fade` for both the encoder and the JS title card. The clock advances only over image
slots: video slots borrow the clip's audio (or silence) and leave the offset untouched, so the next image
resumes from the same point. `pause_fade` (clamped to half the shortest slot) fades the outgoing audio down
and the incoming audio up at each video/image boundary, so the pause is audible rather than a hard stop/restart.
`encode()` opens the tracks with `-stream_loop -1`, concatenates repeated music
cycles into `[music_full]`, splits it across the image segments, and trims each segment from its inherited
offset. With no video, the original continuous-music branch is used. `-t n_frames/fps` bounds the AAC
stream. `--check` reports the music cycle, the pause fade and, for mixed playlists, checks `music_span` (not total duration)
against it. `MOCKUP.html` uses the same slot data so the title appears only while music is audible and
follows the paused clock.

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
- The music title card (`#music-title`) is driven by `musicState(t)` / `applyMusic(t)` from the same
  `dwells[]` the encoder uses. Hidden frames share `music:-1:0` in `kiosk.signature(t)`; visible frames
  include the track index, so the 2s/5s appearance is never deduped away.
- Render mode: viewport exactly 1920×1080, `html/body` transparent. Preview mode scales to the window and plays live.

## 7. Seamless loop rules

Each carousel has cycle length `count × dwell`. For a perfect loop the duration must be a multiple of **every** cycle
(offsets don't matter), of the media cycle, and — when music is active — of the music cycle (`sum(track dwells)`).
When `main_video.cycles` is set, duration = `cycles × media cycle` and the other
carousels are checked against that; otherwise `output.duration_seconds` is used. `python3 generator.py --check`
prints the cycles, the LCM, and warns otherwise. The media cycle is the **sum of all item dwells**; a fade
overlaps adjacent slots and does not change this length. Each no-fade video should fit its own slot a whole
number of times (generator warns using ffprobe). Also `duration × fps` must be an integer.

## 8. Commands

```
pip install -r requirements.txt
playwright install chromium            # one-time; also needs ffmpeg + ffprobe on PATH

python3 generator.py --check           # validate + loop report, no rendering
python3 generator.py --preview         # build/preview.html, live preview in browser (plays real video)
python3 generator.py --still 12        # PNG still at t=12s (all resolutions or --res 2k) → output/still_*.png
python3 generator.py                   # full build: 2K + 4K MP4
python3 generator.py --res 4k --duration 80 --fps 30 --workers 4
python3 generator.py --cycles 2 --fade 0.5         # playlist-driven duration + crossfade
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
- *Music missing from output*: check `music.items[].path` and that at least one media slot is an image. Music
  is silent by design during video slots, then resumes; also check that the music cycle divides the loop
  duration (images only) or the total image-only time over the whole loop (mixed playlists).
- *Wrong "no announcements / no quotes / no media" wording*: edit the matching `empty_text` in `data.json`.
- *USB player won't play 4K*: use `"codec":"h264"`, `fps` 30; some players only accept 4K@30 H.264/H.265. Try `2k`.
- *Seam jumps*: fix `duration_seconds` per section 7, or set `main_video.cycles` and retime other carousels to the printed LCM.
- *Fade looks like a hard cut*: `fade` needs ≥2 media items and is clamped to the shortest `dwell`; check the `Loop:` report.
- *Slow*: raise `--workers`, use `"preset":"fast"`, or raise `crf` (higher number = smaller/faster).

## 10. Status / TODO

- [x] Template, data.json, generator written and tested (Linux, system Chrome + ffmpeg): `--check`, `--still`, and a
      12s test encode at 2K and 4K (correct sizes/frame counts; 180 frames needed only 56 screenshots).
      Loop seam verified: page state at t=0, 40, 80 identical for the default data.json.
- Observed speed (4K, 15fps test): about 10 fps encode, so expect roughly 1–3 minutes for a 40s @ 30fps loop.
- Not yet tested: Windows/macOS, `--no-dedupe`, `codec: h265`, real photos/logos. Video audio (`main_video.audio: true`,
  including crossfade wrap) was tested with an 880 Hz source; music with real-world MP3s is untested.
- [x] College logo supplied (`media/college.png`). Owner to supply: university + department logos, lecturer
       photos, real timetable/staff/announcements/quotes, main video, Arabic font if needed.
- [x] Multiple main media items (videos + images) with per-item dwell and cycling; configurable empty states
       for announcements, quotes and media. Tested with a 2-item playlist (4s video + 6s image, 10s cycle)
       and with all three lists empty.
- [x] `main_video.fade` / `transition` xfade between every item (including the wrap to item #1) and
       `main_video.cycles` / `--cycles` playlist-driven duration. Tested with a 4s video + 10s image,
       0.5s fade, 2 cycles = 28s: 5 fps smoke render and full 60 fps 2K render (1680 frames,
       2560×1440), with fade ramps verified at 4s, 14s and the 28s loop seam.
- [x] Background music playlist: named tracks with probed/overridable dwells and a cycling title card in
       any corner. Tested with two 440/660 Hz WAVs (4s + 5s) in an image-only 18s loop: full 2K/60 fps
       render, AAC audio stream present, tone switched at 4s/9s and repeated, title card on/off at
       t=0/2/4/6/9 and verified in the encoded pixels.
- [x] Music pauses for video slots and resumes from the same clock offset. Tested with an 880 Hz video,
       a 440 Hz image and a 660 Hz image (4s + 4s + 5s, 2 cycles = 26s): audio measured 880/440/660 Hz in
       both cycles, title hidden for t=0-4 and t=13-17, `--check` reported the 9s image-only music span,
       the 0.5s-fade mixed graph rendered successfully, and a muted video slot stayed silent while the
       image slots still played 440/660 Hz music.
- [x] Music pause now ramps instead of hard-cutting: `music.pause_fade` (default 0.4s) fades audio at each
      video/image boundary while the music clock still holds its offset. Tested with `sway.mp3` over a
      4s video + 4s image playlist, 4 cycles (32s), 640×360 @ 5fps: image slots correlated with source
      sway at 0/4/8/12s (not with 0s), and the 0.4s ramps were measured at 11.9–12.4s and 15.6–16.0s.
- [ ] Optional idea: caption timeline within one video.
