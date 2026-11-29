# Using kiosk-screen — a hands-on guide

This is the "teach me how to use it" document. If you want the implementation details instead, read [AGENT.md](AGENT.md).

---

## 1. The mental model (30 seconds)

You have four things:

| File / folder | What it is | Who edits it |
| --- | --- | --- |
| `data.json` | **What** appears on screen and for how long | You, all the time |
| `MOCKUP.html` | **How** it looks (HTML + CSS + carousel effects) | You, when you want a design change |
| `media/` | The actual images and the main video | You, when you get real assets |
| `generator.py` | The machine that turns the above into MP4s | Rarely — only for behaviour changes |

The generator does this:

```
data.json + MOCKUP.html + media/  →  Jinja page  →  Chromium screenshots  →  ffmpeg  →  MP4
```

You never need to open Chromium or ffmpeg yourself. You just edit `data.json` and run one command.

---

## 2. First run

From the project folder:

```bash
# one-time setup (skip if already done)
python -m pip install -r requirements.txt
python -m playwright install chromium

# use the project virtual environment if you have it
source .venv/bin/activate          # optional but recommended here
```

Then the three commands you will use constantly:

```bash
python generator.py --check        # 1. is my data valid? will the loop be seamless?
python generator.py --preview      # 2. open the live layout in a browser
python generator.py                # 3. build output/kiosk_2k.mp4 + kiosk_4k.mp4
```

If you only want one size, use `--res 2k` or `--res 4k`.

---

## 3. Editing content in `data.json`

Open `data.json`. Every section maps to a part of the screen:

| Section | Controls |
| --- | --- |
| `output` | fps, duration, 2K/4K sizes, codec, quality, GPU on/off |
| `branding` | University / college / department names and the three header logos |
| `date` | Auto date at generation time, or a fixed date |
| `main_video` | The clip inside the centre video window |
| `timetable` | Four year tabs, up to four rows each |
| `staff` | Faculty cards that rotate |
| `announcements` | Colour-coded notes, paged |
| `quotes` | Arabic + English quotes that rotate |
| `footer` | Website, centre note, email, phone |

### A few concrete examples

**Change the college logo** (already done in this repo):

```json
"branding": {
  "college_logo": "media/college.png"
}
```

Put the file in `media/` and reference it relative to `data.json`. Missing logos fall back to a generic emblem, so nothing crashes.

**Freeze the date** instead of showing today's date:

```json
"date": {
  "mode": "fixed",
  "weekday": "Monday",
  "text": "30 November 2026"
}
```

**Add a lecturer card** — append to `staff.members`:

```json
{
  "name": "Dr. New Person",
  "title": "Lecturer",
  "photo": "media/staff5.jpg",
  "bio": "One or two sentences about their work.",
  "tags": ["PhD – Field", "Research: Topic E"]
}
```

No `photo`? Leave it `""` and their initials are used instead.

**Change a timetable row** — edit the right stage:

```json
{ "subject": "Signals and Systems", "room": "Hall A-101", "start": "08:30", "end": "10:00" }
```

Max four rows per stage; extra rows are ignored with a warning.

**Add an announcement** — append to `announcements.entries`:

```json
{
  "level": "event",
  "tag": "EVENT",
  "category": "Department",
  "date": "22 Dec",
  "title": "Open Day",
  "text": "Everyone is welcome."
}
```

`level` can be `urgent`, `change`, `deadline`, `event`, or `notice` and controls the colour.

**Add a quote** — append to `quotes.entries`:

```json
{ "ar": "العلم نور", "en": "Knowledge is light.", "author": "Author", "role": "Scholar" }
```

### Timing knobs

Each carousel has:

- `dwell` — seconds each slide is shown
- `transition` — seconds of fade/slide between slides
- `effect` — `fade`, `slide`, `slide-up`, `zoom`, or `none`
- `offset` — delay before its first slide (used to stagger things)

The main video has `fit` (`cover` or `contain`) and `audio` (true/false).

---

## 4. Editing the design in `MOCKUP.html`

You rarely need to. When you do:

- **Colours / fonts / spacing** are in the `<style>` block near the top.
- **Structure** is the HTML below `<!-- HEADER -->`, `<!-- LEFT -->`, `<!-- CENTER -->`, `<!-- RIGHT -->`, and `<footer>`.
- **Content placeholders** are Jinja expressions like `{{ branding.college_name }}` or `{% for p in staff.members %}`.
- The `<style>` and engine `<script>` are wrapped in `{% raw %}…{% endraw %}` — do not put Jinja expressions inside them.
- Autoescape is ON. Only use `|safe` on HTML you trust.

To add a new field, add it to `data.json` and print it in the template, e.g. `{{ branding.my_new_field }}`.

To change a carousel effect, either change `effect` in `data.json` or add a CSS rule keyed on `[data-fx="myfx"] > .slide` and use `"effect": "myfx"`.

Do not put a background under `[data-video-slot]`. That rectangle must stay transparent — ffmpeg places the real video there. If the video looks black, something opaque is covering the hole.

---

## 5. Command cheat sheet

```text
python generator.py --check              validate + loop report, no rendering
python generator.py --preview            build/preview.html, opens live in browser
python generator.py --still 12           PNG still at t=12s
python generator.py                      build 2K + 4K MP4
python generator.py --res 2k             only 2K
python generator.py --res 4k --duration 80 --fps 30
python generator.py --workers 4          more parallel screenshot workers
python generator.py --no-gpu             force CPU encoding
python generator.py --no-dedupe          screenshot every frame (debug effects)
python generator.py --data other.json    use a different data file
```

Progress bars appear while rendering and encoding. On a machine with an NVIDIA GPU the encoder switches to NVENC automatically; otherwise it prints `CPU fallback` and uses `libx264`/`libx265`.

---

## 6. Seamless loops, explained simply

Every carousel repeats after `number of slides × dwell` seconds. For a clean seam, the total `duration_seconds` must be a multiple of all of them. `--check` prints the safe numbers:

```text
  tt      4 slides x 10s = 40s cycle  OK
  staff   4 slides x 10s = 40s cycle  OK
  quotes  4 slides x 10s = 40s cycle  OK
  ann     2 slides x 20s = 40s cycle  OK
  loop-safe durations: multiples of 40s  (40, 80, 120, ...)
```

So 40, 80 or 120 seconds are safe. 45 seconds is not — the loop would jump. The main video should also fit a whole number of times; `--check` tells you if it doesn't.

---

## 7. Where files end up

```text
build/page.html          Jinja-rendered page used for screenshots
build/preview.html       live browser preview
build/tmp_2k/            temporary frames (deleted unless --keep-temp)
output/kiosk_2k.mp4      final 2K video
output/kiosk_4k.mp4      final 4K video
output/still_2k.png      created by --still
```

`build/` and `output/` are gitignored. They are generated, never edited by hand.

---

## 8. Troubleshooting

| Symptom | Fix |
| --- | --- |
| Arabic shows as boxes | Install Noto Naskh Arabic / Amiri, or add `@font-face` in `MOCKUP.html` |
| Video window is black | Something opaque is covering `[data-video-slot]`; keep it transparent |
| Player won't play 4K | Use `codec: h264`, 30 fps, or build only 2K |
| Loop jumps at the end | Run `--check` and use one of the printed loop-safe durations |
| Missing media warnings | Put the file in `media/` and fix the path in `data.json` |
| Playwright can't find Chromium | `python -m playwright install chromium` |

---

## 9. Before you copy to a USB stick

1. Replace all placeholder names, photos and logos in `data.json` / `media/`.
2. Put the real department clip at `media/main.mp4`.
3. Run `python generator.py --check` — no warnings.
4. Run `python generator.py --preview` and watch a full loop in the browser.
5. Run `python generator.py` to build both MP4s.
6. Copy `output/kiosk_2k.mp4` (and `kiosk_4k.mp4` if the player supports it) to the USB drive.

That's it. Everything else is optional polish.
