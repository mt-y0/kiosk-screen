# Editing `MOCKUP.html`

`MOCKUP.html` is a Jinja2 template, its CSS, and a small deterministic animation engine.

## Jinja rules

- Variables and loops: `{{ branding.department_name }}`, `{% for p in staff.members %}`.
  Autoescape is ON; use `|safe` only on trusted HTML.
- The `<style>` block and the engine `<script>` are wrapped in `{% raw %}…{% endraw %}`; do not put Jinja
  inside them. The config is injected separately: `window.KIOSK = {{ kiosk_cfg | tojson }}`.
- To show a new field, add it to the data file and print it (`{{ branding.my_field }}`).

## Structure

`#stage` (1920×1080 grid: header / main / footer) contains `#bg` (page background, its own layer),
`<header>`, `<main>` with three columns (timetable + quotes | media + staff | announcements),
`<footer>`, and the absolutely positioned `#music-title` card.

Render mode: viewport exactly 1920×1080, `html`/`body` transparent. Preview mode (`html.preview`) scales the
stage to the window and plays live with the real media elements.

## Carousels

An element with `data-carousel="name"` whose direct children have class `slide`. For every slide the engine
sets `--p` (0..1 visibility) and `--s` (+1 incoming, −1 outgoing) and `data-on`. Effects are plain CSS keyed
on `data-fx` (e.g. `[data-fx="slide"] > .slide {…}`); `data-fx` defaults to the carousel's `effect`.
Several elements may share a name and stay in sync (timetable tabs + panels are both `tt`; staff dots +
cards are both `staff`). Add an effect = add a CSS rule + use its name in the data file.

Timings come from `window.KIOSK.carousels` (generated from the data file, after any retiming).

## Sections (`data-section`)

The sections pipeline ([pipelines.md](pipelines.md)) needs to know which boxes move. Mark each one:

| Attribute | Meaning |
| --- | --- |
| `data-section="name"` | a box rendered and looped on its own. It includes every `[data-carousel]` inside it (and itself); it is *moving* if any of them has > 1 slide, or if it contains `#music-title` while the music card is enabled. |
| `data-section-band` | measure it as a full-width strip at its untransformed position (for elements that slide horizontally, like the music card) |
| `data-section-pad="t r b l"` | extra CSS px captured around the box (e.g. for a drop shadow) |

Current sections: `timetable`, `quotes`, `media` (the `.screen` captions over the video), `staff`,
`announcements`, `music` (`#music-title`, band + padding for its shadow).

Rules:

- Anything that animates must be inside a `data-section`, otherwise it is frozen in the static base
  (the full pipeline would still animate it).
- Sections must not overlap each other, except where an overlap is intended to be stacked in DOM order
  (the music card is drawn last, above panels).
- Keep section boxes tight: smaller boxes = cheaper screenshots. Putting `data-section` on the whole panel
  is fine — the panel chrome then simply moves with it.
- New layout? Just keep the attributes on the new elements. Nothing in `generator.py` needs to change.

The `.kiosk-hide` class (`opacity:0 !important`) is what `kiosk.isolate()` uses; don't reuse it.

## The video hole

- `[data-video-slot]` must stay transparent. Its box is where ffmpeg places the media track.
- Nothing opaque may sit under it: `.panel.video` has no background, and `#bg` is clipped with a rounded hole
  by `punch()`; the `.video-frame` ring is clipped the same way so the outer and inner corners stay 16 px.
- If the media appears black/dark in the output, something opaque covers the hole.

## Engine API (`window.kiosk`)

| Member | Purpose |
| --- | --- |
| `setTime(t)` | apply every carousel, the music card and the background for time `t` |
| `signature(t)` / `signatures(ts)` | whole-page state strings (full pipeline dedupe) |
| `sections()` | `[{name, rect, groups, music, dynamic}]` for every `[data-section]` |
| `sectionSignatures(name, ts)` | state strings for one section only |
| `isolate(name)` | show only section `name`; `null` = base (hide moving sections) |
| `slotRect()` | video hole box in CSS px |
| `onTime(fn)` | extra per-frame hook `fn(t)` |
| `sigExtra` | array of `fn(t) → string` appended to the signatures |
| `ready` | true once initialised |

Anything time-dependent you add must be driven from `kiosk.onTime(fn)` and, if it changes between frames,
contribute to `kiosk.sigExtra` — otherwise dedupe freezes it (or run with `--no-dedupe`).

Other engine pieces: `musicState(t)` / `musicSlide(t)` / `applyMusic(t)` drive the music card from the same
dwells and paused-clock offsets as the encoder; `backgroundState(t)` drifts the `#bg` tint (disabled when
`KIOSK.static_bg` is set by the sections pipeline); `setupPreview()` crossfades the real media nodes in
preview mode only.
