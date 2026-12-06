# Architecture

## Goal

A university **Electronics & Communications Engineering** department digital-signage screen
(55–60" wall display, played from a USB flash drive). The screen shows one looping **MP4**
(2K and 4K versions) containing:

- header: university + college + department logos/names, a **static** date (no clock; the video is fixed)
- weekly timetable: academic stages as tabs, max 4 rows each (subject, room, time)
- faculty cards (photo, name, title, bio, tags), rotating
- main media area: one video **or a playlist of videos and still images** inside a 16:9 window, with
  per-item dwell, optional crossfades and a configurable empty state
- optional background-music playlist with a short "now playing" title card; music pauses during video slots
- announcements (colour-coded by level, paged)
- Arabic + English quotes, rotating
- footer (website / note / email / phone)

The owner changes **only `data.json`** and runs **`python generator.py`**. Layout and effects live in
**`MOCKUP.html`** and can be hand-edited.

## Files

```
CLAUDE.md          entry point to the docs (+ working rules)
docs/              this documentation
README.md          project overview (user-facing)
USAGE.md           step-by-step user guide
AGENT.md           legacy pointer to CLAUDE.md
MOCKUP.html        Jinja2 template + CSS + deterministic carousel engine
data.json          content and timings (the default data file)
test-data.json     real-content data file used for test generations
generator.py       CLI: validation, loop planning, rendering, compositing, encoding
requirements.txt   jinja2, playwright
media/             logos, photos, videos, music (paths are relative to the data file)
build/             generated: page.html, preview.html, temp frames
output/            generated: <basename>_<res>.mp4, still_<res>.png
```

## Data flow

```
data file ──load_data()──► normalised dict (DEFAULTS deep-merged, media/music normalised,
                           carousel configs built)
          ──finalize_media()/finalize_music()──► dwells snapped to frames, fades clamped, music clock
          ──plan_sections()  (sections pipeline only) ──► loop length; carousel dwells retimed (sync=fit)
          ──loop_report()──► printed loop report + warnings
          ──render_html()──► build/page.html (render mode), build/preview.html (preview mode)
          ──Chromium (Playwright)──► transparent PNGs of each unique visual state
          ──encode() (ffmpeg)──► black canvas + media track in the video hole + PNG layer(s) + audio
                                 ──► output/<basename>_<res>.mp4
```

The page is a **pure function of time**: `kiosk.setTime(t)` puts every carousel, the music card and the
background into the state for `t`. `kiosk.signature(t)` (whole page) or `kiosk.sectionSignatures(name, ts)`
(one section) return strings that are equal exactly when the pixels are equal, so each unique state is
screenshotted once and reused (hardlinked) for every frame that shares it.

How frames are produced — whole page per frame, or per section — is described in
[pipelines.md](pipelines.md).

## `generator.py` function map

| Area | Functions |
| --- | --- |
| Data | `DEFAULTS`, `deep_merge`, `load_data`, `normalize_media`, `normalize_music`, `carousel_cfg`, `media_url`, `make_initials` |
| Timing | `snap_seconds`, `finalize_media`, `finalize_music`, `loop_report`, `carousel_cycle`, `lcm_int`, `plan_sections` |
| HTML | `render_html` (builds `window.KIOSK` config: carousels, music, `static_bg`, preview flag) |
| Browser | `_launch` (Playwright Chromium → system chrome/chromium → `$KIOSK_CHROME`), `_open_page`, `probe` (full), `probe_sections` (sections), `_worker`, `_section_worker`, `run_pool`, `render_unique` |
| ffmpeg | `encode` (media xfade track, audio graphs, overlay layers, encoder choice), `choose_video_encoder`, `media_fit_filter`, `probe_duration`, `probe_has_audio` |
| Build | `build_one` (full pipeline), `build_sections` (sections pipeline), `build_still`, `main` |

## Decisions already made

Do not reverse these without asking the owner.

- **Python**, not Go: the heavy work is Chromium (render) + ffmpeg (encode); Python only orchestrates.
- **Layout is HTML/CSS** (Chromium shapes Arabic RTL correctly). Not Canva/Figma (can't read `data.json`,
  no free 4K video export).
- **Not a screen recording**: frames are rendered deterministically at any resolution through Playwright
  `device_scale_factor`, so 2K/4K never depend on the machine's screen.
- Design canvas is fixed at **1920×1080 CSS px**. Output = canvas × scale (2560×1440 → 1.333×, 3840×2160 → 2×).
- All slide/fade effects live **inside `MOCKUP.html`** (CSS + tiny JS engine), not in Python.
- The main media is **not** rendered by Chromium. The template leaves a transparent hole
  (`[data-video-slot]`) and ffmpeg scales the real media into it *under* the transparent overlay.
- Media crossfades use ffmpeg `xfade` inside the media track, never a whole-frame fade.
- Music is an ffmpeg audio track, not browser audio.
- **Sections pipeline is the default** (since this change): every moving section is rendered for one of its
  own cycles and looped by ffmpeg; section boxes are read from the DOM (`data-section`), so layout edits
  never require generator changes. The legacy full-frame pipeline stays available with `--pipeline full`.
- Design history: typography scaled down for a 55–60" screen; no clock; lecturer photos are small portrait
  rectangles at the top-left of the card; three header logo slots with generic emblem fallbacks.
