# Rendering pipelines

`output.pipeline` (or `--pipeline`) picks how the overlay frames are produced. Both pipelines share
the same template, the same media/music ffmpeg graph and the same encoder settings; they differ in what
Chromium screenshots and how the screenshots are stacked.

| | `sections` (default) | `full` (legacy) |
| --- | --- | --- |
| What is screenshotted | one static **base** frame + each **moving section** (its own box only) for **one of its own cycles** | the whole 1920×1080 page for every unique state of the **whole loop** |
| Loop length | decided by `section_sync` (`fit` = the longest section) | `output.duration_seconds`, or `cycles × media cycle` |
| Dedupe key | per section (`kiosk.sectionSignatures`) | whole page (`kiosk.signature`) |
| Background colour drift | off (static background) | on (5 tints across the loop) |
| ffmpeg overlay | base PNG + one looping PNG sequence per section | one full-frame PNG sequence |

## Why the sections pipeline is cheaper

In the full pipeline a frame is unique whenever *any* carousel is mid-transition, and the loop has to be
long enough for *every* carousel to line up (the LCM of all cycles). Example, `test-data.json` at 60 fps:
timetable 5 × 10 s = 50 s, quotes 12 × 10 s = 120 s → a seamless full-pipeline loop needs **600 s**
(36 000 frames), and every transition frame is a full 4K screenshot.

The sections pipeline renders the timetable for 60 s (after retiming, see below) and the quotes for
120 s, each as a small clip of its own panel, then lets ffmpeg loop them. The loop is **120 s**, the
screenshots are a fraction of the frame size, and every section's transitions are shot once, no matter
how many times they repeat in the final video.

## How it works

1. **Plan** (`plan_sections`, no browser needed — also printed by `--check`):
   - collect the cycle of every moving carousel (`count × dwell`), in whole frames;
   - **anchors** that must never be retimed: the media playlist cycle (unless it is a single
     fill-the-loop item) and the music cycle when there is no video in the playlist;
   - pick the loop length `D` with the sync rule (below); `--duration` or `main_video.cycles` fix `D` instead;
   - with `fit`, change each other carousel's `dwell` so its cycle repeats a whole number of times in `D`.
2. **Probe** (`probe_sections`): open `build/page.html`, call `kiosk.sections()` to read every
   `[data-section]` element's box, carousel groups and whether it moves. Static sections are skipped
   (they are part of the base). Each moving section's period = LCM of its carousels' cycles
   (the `music` section uses the whole loop because the music clock pauses around videos). Its
   per-frame signatures are taken for one period.
3. **Render** (`build_sections` → `_section_worker`): in parallel workers,
   - **base**: `kiosk.isolate(null)` hides every moving section; one full-page transparent PNG
     (header, footer, panel frames, static panels, the video hole);
   - **each section**: `kiosk.isolate(name)` hides everything except that section (and its ancestors),
     then one clipped transparent screenshot per unique signature. Clips are snapped to even device
     pixels so the yuv420 overlay does not shift them.
4. **Composite** (`encode(..., layers=[...])`): black canvas → media track in the video hole → base PNG
   (`-loop 1`) → each section's PNG sequence (`-loop 1`, so it repeats every period) at its box →
   bt709 yuv420p encode. Audio is unchanged from the full pipeline.

Because boxes come from the DOM at run time, **changing the mockup never breaks the generating
sequence**: move or resize panels, change the grid, add a new panel — as long as moving content sits
inside an element with `data-section="<name>"`, it is picked up automatically. See
[template.md](template.md#sections-data-section).

## Loop sync modes (`output.section_sync` / `--sync`)

| Mode | Loop length | Carousel dwells | Seam |
| --- | --- | --- | --- |
| `fit` (default) | longest section cycle, rounded up to a whole number of anchor cycles | retimed: each other carousel gets the dwell that makes it repeat `k` whole times (`k` = nearest whole number that divides the loop in frames) | always seamless |
| `lcm` | LCM of every cycle (warns above 900 s) | untouched | seamless, possibly very long |
| `longest` | as `fit` | untouched | sections whose cycle does not divide the loop jump at the seam (warned) |

`fit` example (`test-data.json`): loop = 120 s (quotes); timetable 5 × 10 s = 50 s → `k = round(120/50) = 2`
→ dwell 12 s (60 s cycle, plays twice).

`--check` prints the plan:

```text
Pipeline: sections
Sections plan (sync=fit): loop = 120s (longest section)
  timetable     5 x 10s = 50s  ->  dwell 12s = 60s, plays 2x  (retimed)
  quotes        12 x 10s = 120s, plays 1x  OK
```

## Notes and limits

- `output.duration_seconds` is ignored by the sections pipeline unless nothing moves; use `--duration` or
  `main_video.cycles` to force a length (with `fit`, carousels are retimed to it).
- The background colour drift of the full pipeline is disabled in the sections pipeline
  (`window.KIOSK.static_bg`); the base uses the default background.
- `--still T` always renders the whole page once (cheap), using the same retimed carousels and static
  background as the sections video, so a still matches the corresponding video frame.
- `--no-dedupe` screenshots every frame of each section period (debugging).
- Verified equivalence: a 960×540 @ 5 fps test (6 moving sections, 3-item media playlist with fade, music
  title) matched full-page stills at 6 timestamps (≈40 dB PSNR, i.e. codec noise only).
