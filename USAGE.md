# Using kiosk-screen — a hands-on guide

This is the "teach me how to use it" document. If you want the implementation details instead, read [CLAUDE.md](CLAUDE.md) and [docs/](docs/).

---

## 1. The mental model (30 seconds)

You have four things:

| File / folder | What it is | Who edits it |
| --- | --- | --- |
| `data.json` | **What** appears on screen and for how long | You, all the time |
| `MOCKUP.html` | **How** it looks (HTML + CSS + carousel effects) | You, when you want a design change |
| `media/` | The actual images, the main video and music files | You, when you get real assets |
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
| `output` | output folder (`dir`) and file name (`basename`), fps, duration, 2K/4K sizes, codec, quality, GPU on/off, `pipeline` (`sections`/`full`), `section_sync` (`fit`/`lcm`/`longest`) |
| `branding` | University / college / department names and the three header logos |
| `date` | Auto date at generation time, or a fixed date |
| `main_video` | The centre media window: one clip **or a playlist of videos/images** with per-item dwell, crossfade and cycle count; its empty-state text |
| `music` | Optional background tracks (title + file + dwell), title-card duration/corner; pauses during video slots and resumes on image slots |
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

### When a section is empty — your own message

If you leave `entries` empty (or delete the list), the screen shows a message that **you** write in `data.json` — nothing is hardcoded:

```json
"announcements": {
  "empty_text": "No announcements right now. Check the notice board tomorrow."
},
"quotes": {
  "empty_text": "No quotes available at the moment."
},
"main_video": {
  "empty_badge": "OFF AIR",
  "empty_text": "No media to show right now.",
  "empty_description": "The next clip will appear here automatically."
}
```

Just set `"entries": []` (and for media, remove `path`/`items`) to see it. `python generator.py --check` prints `empty (using <section>.empty_text)` so you can confirm it is active.

### Main media playlist (several videos / pictures)

Use `main_video.items` instead of the single `path`. Every item has a `type`, a `path`, and a `dwell` (how many seconds it stays on screen). The generator cycles through them in order; set `cycles` to say how many times to play the playlist, or leave it at `0` to keep using `output.duration_seconds`. `fade` crossfades between items, including the last item back to the first at the loop point. Each item can also have its own caption.

```json
"main_video": {
  "cycles": 2,
  "fade": 0.5,
  "transition": "fade",
  "badge": "NOW PLAYING",
  "fit": "cover",
  "audio": false,
  "items": [
    {
      "type": "video",
      "path": "media/intro.mp4",
      "dwell": 12,
      "badge": "DEPARTMENT FILM",
      "category": "Introduction",
      "title": "Inside Our Department",
      "description": "Programs, labs and student life",
      "fit": "cover",
      "audio": false
    },
    {
      "type": "image",
      "path": "media/campus.jpg",
      "dwell": 8,
      "badge": "CAMPUS",
      "category": "Gallery",
      "title": "Our Campus",
      "description": "A quiet place to learn and meet",
      "fit": "contain"
    }
  ],
  "empty_text": "No media available at the moment."
}
```

That example shows the video for 12s, the picture for 8s, with a 0.5s crossfade at each change (20s cycle), repeated twice — so the loop is **40s** without writing a duration by hand. The fade into the video starts at 19.5s and finishes exactly at 20s, which is also the seam into the next cycle.

Rules:

- `type` is `video` or `image`. If you omit it, the file extension decides (`.mp4`, `.mov`, `.webm`… = video; `.jpg`, `.png`, `.webp`… = image).
- `dwell` is seconds. Values are rounded to whole frames.
- `badge`, `category`, `title`, `description`, `fit` and `audio` are optional per item — anything you leave out is inherited from the top level of `main_video`.
- A video shorter than its `dwell` loops inside its slot; a longer one is cut, so `--check` will warn you. With `fade`, the last fraction of the clip is borrowed from its next loop so the crossfade has real frames to blend.
- `fade` is seconds of crossfade; it is clamped to the shortest `dwell` and ignored for a single media item. `transition` picks the ffmpeg xfade effect (`fade`, `dissolve`, `slideleft`, `wipeup`, …); default `fade`.
- `cycles` is a positive integer. When set, it wins over `output.duration_seconds` and `--duration`: duration = `cycles × sum(dwells)`. With the default sections pipeline the other carousels are retimed to fit it; with `--pipeline full` they must divide it — `--check` tells you safe `dwell` values.
- The old single `"path": "media/main.mp4"` still works — it is treated as one item that fills the whole loop. You do not have to migrate.
- `audio` is taken from video items and now defaults to `true`. Set `audio: false` on a video if you deliberately want it muted — its slot then uses silence, and background music stays paused. Audio crossfades to match the picture when `fade` is set.

### Background music (pauses for video)

Add `music.items` to play named tracks in the centre-window soundtrack. During a video slot the video's own audio is used and the music clock **pauses**; when the next image appears, music resumes from the exact point where it stopped. A short `pause_fade` (default `0.4s`) fades the audio out before a video and back in when music resumes, so it sounds like a pause instead of a stop/restart. Set `pause_fade` to `0` for a hard cut. A muted video (`audio: false`) or a clip with no audio stream gets silence — the music is still paused for that slot. With an images-only (or empty) playlist, music simply plays continuously.

```json
"music": {
  "items": [
    { "path": "media/morning.mp3", "title": "Morning Ambient", "dwell": 30 },
    { "path": "media/campus.mp3",  "title": "Campus Sunrise",  "dwell": 45 }
  ],
  "title_duration": 2,
  "title_position": "top-right",
  "show_title": true,
  "title_label": "NOW PLAYING",
  "pause_fade": 0.4
}
```

This plays 30s of the first track, then 45s of the second, then starts again. For each track the title appears for 2s and then disappears — but never during a video slot. The cycle is `30 + 45 = 75s`. With images only, choose a loop duration that is a multiple of 75 (for example 150s). With videos in the playlist, the *total dwell of all image slots over the whole loop* should be a multiple of 75 instead: those are the only seconds the music clock consumes. `--check` prints the exact number.

Rules:

- `path` is relative to `data.json`, just like other media. `.mp3`, `.wav`, `.m4a`, `.aac`, `.flac`, `.ogg`, `.opus`, `.aiff` and `.wma` are recognised; other extensions are passed to ffmpeg with a warning.
- `title` is required in practice. Leave it out and the filename (without extension) is used.
- `dwell` is optional. Leave it out to use the file's own duration (probed with `ffprobe` and rounded to whole frames). Set it to loop a short file or cut a long one.
- `title_duration` is seconds (`2` or `5` are typical). It is clamped to the shortest track and `0` disables the card. `show_title: false` also hides it.
- `title_position` is one of `top-left`, `top-right`, `bottom-left`, `bottom-right` (underscores/spaces are accepted too). `title_label` is the small caption above the title.
- `pause_fade` is seconds of audio fade at every video/image boundary. It defaults to `0.4`, is capped at half the shortest media slot, and `0` turns it off. It changes only the volume ramp; the music clock still holds its exact position while the video plays.
- The title is part of the generated frame state, so dedupe keeps every appearance/disappearance. It is hidden for the whole video slot and follows the paused music clock afterwards, so a 2s title means 2s of *music*, not wall-clock time. The live preview shows the card but does not play the audio (browser autoplay rules); the MP4s do.

### Timing knobs

Each carousel has:

- `dwell` — seconds each slide is shown
- `transition` — seconds of fade/slide between slides
- `effect` — `fade`, `slide`, `slide-up`, `zoom`, or `none`
- `offset` — delay before its first slide (used to stagger things)

The main media has `fit` (`cover` or `contain`), `audio` (true/false, default true for video), `fade` (crossfade seconds), `transition` (xfade effect name) and `cycles` (playlist repeats), and each playlist item adds its own `dwell`. The media caption slides fade at the **end** of each dwell so they match the picture; the other carousels fade at the start of each slide as before. Music adds `dwell` per track plus the shared `title_duration`, `title_position`, `show_title` and `title_label` described above.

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

Moving parts must sit inside an element with `data-section="name"` (the timetable, quotes, media captions, staff, announcements panels and the music card already have one). The generator reads those boxes from the page each run, so you can move, resize or rearrange panels freely — just keep the attribute on any new panel that animates. See [docs/template.md](docs/template.md#sections-data-section).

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
python generator.py --cycles 3           duration = 3 × media playlist cycle
python generator.py --fade 0.8           override main_video.fade
python generator.py --workers 4          more parallel screenshot workers
python generator.py --no-gpu             force CPU encoding
python generator.py --no-dedupe          screenshot every frame (debug effects)
python generator.py --data other.json    use a different data file
python generator.py --pipeline full      legacy whole-frame renderer (default: sections)
python generator.py --sync lcm           keep exact dwells (loop = LCM of all cycles)
```

Progress bars appear while rendering and encoding. On a machine with an NVIDIA GPU the encoder switches to NVENC automatically; otherwise it prints `CPU fallback` and uses `libx264`/`libx265`.

---

## 6. Seamless loops, explained simply

**Default (sections pipeline):** each moving panel is rendered once for its own cycle and looped by ffmpeg. The longest panel sets the video length and the other carousels get a slightly adjusted `dwell` so they repeat a whole number of times — the loop is always seamless. `--check` shows it, e.g. `timetable 5 x 10s = 50s -> dwell 12s = 60s, plays 2x (retimed)`. Want your exact dwells? Use `--sync lcm` (longer video). Details: [docs/pipelines.md](docs/pipelines.md).

The rest of this section is how the legacy `--pipeline full` works:

Every carousel repeats after `number of slides × dwell` seconds. For a clean seam, the total duration must be a multiple of all of them and of the media cycle (`sum of item dwells`). Music adds one extra rule: with images only, the total duration must also be a multiple of the music cycle (`sum of track dwells`); with videos, the total image-only time over the whole loop must be a multiple of it, since the clock pauses during clips. `--check` prints the safe numbers. If you set `main_video.cycles`, the generator works out the duration from the media playlist first (`cycles × sum(dwells)`), then checks the other carousels against it:

```text
  tt      4 slides x 3.5s = 14s cycle  OK
  staff   4 slides x 3.5s = 14s cycle  OK
  quotes  4 slides x 3.5s = 14s cycle  OK
  ann     2 slides x 7s = 14s cycle  OK
  loop-safe durations: multiples of 14s  (14, 28, 42, ...)
  media   2 items (video+image): 4s + 10s = 14s cycle, 2 cycle(s)  OK
          fade 0.5s at every boundary, including the wrap to item #1
  music   2 tracks: 4s + 5s = 9s cycle, 2 cycle(s)  OK
          'NOW PLAYING' title for 2s at top-right on each track
```

So with a 14s media cycle, 14, 28 or 42 seconds are safe. 30 seconds is not — the loop would jump. If music is active, its cycle must divide the duration too, otherwise the last track is cut at the seam.

A crossfade does **not** add to the duration: the transition starts `fade` seconds before a dwell boundary and ends on it. The last transition runs from the final item back into item #1 and ends exactly on the loop seam, so there is no separate whole-frame fade at the end. Each video should fit its own slot a whole number of times — `--check` prints the media cycle and warns if a no-fade item will be cut.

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

**Choosing the output folder and file name.** Set them in the data file; the file is `<dir>/<basename>_<resolution>.mp4` (`dir` is relative to the data file, or absolute):

```json
"output": { "dir": "/home/me/Videos/kiosk", "basename": "ece-week1" }
```

→ `/home/me/Videos/kiosk/ece-week1_2k.mp4` and `ece-week1_4k.mp4`. Keep separate data files (e.g. `test-data.json`) with their own `basename` so builds don't overwrite each other.

---

## 8. Troubleshooting

| Symptom | Fix |
| --- | --- |
| Arabic shows as boxes | Install Noto Naskh Arabic / Amiri, or add `@font-face` in `MOCKUP.html` |
| Video window is black | Something opaque is covering `[data-video-slot]`; keep it transparent |
| Player won't play 4K | Use `codec: h264`, 30 fps, or build only 2K |
| Loop jumps at the end | Run `--check` and use one of the printed loop-safe durations, or set `main_video.cycles` and retime the other carousels to the printed LCM |
| Fade looks like a hard cut | `fade` needs at least two media items and must be shorter than every `dwell`; check the `Loop:` report |
| Missing media warnings | Put the file in `media/` and fix the path in `data.json` |
| "No announcements / quotes / media" appears | The list is empty; edit the matching `empty_text` in `data.json` |
| Playlist skips an item | Check its `path` and `type`, then run `--check` |
| No music in the MP4 | Check that `music.items` has a readable file and that there is at least one image slot; music is silent during video slots by design and resumes afterwards |
| Music title never shows | Check `show_title` and `title_duration` in `music`; the title appears only at the start of each track **during an image slot** |
| Wrong music-title corner | Use `top-left`, `top-right`, `bottom-left` or `bottom-right` for `music.title_position` |
| Playwright can't find Chromium | `python -m playwright install chromium` |

---

## 9. Before you copy to a USB stick

1. Replace all placeholder names, photos and logos in `data.json` / `media/`.
2. Put the real department clip(s) / photos in `media/` and list them under `main_video.items` (with `fade` / `cycles` if you want crossfades or playlist-driven length), or keep the single `main_video.path`. Add `music.items` whenever you want a soundtrack — it pauses automatically for video slots.
3. Run `python generator.py --check` — no warnings. The music line should say it pauses in the video slot(s) and resumes on image slots.
4. Run `python generator.py --preview` and watch a full loop in the browser.
5. Run `python generator.py` to build both MP4s.
6. Copy `output/kiosk_2k.mp4` (and `kiosk_4k.mp4` if the player supports it) to the USB drive.

That's it. Everything else is optional polish.
