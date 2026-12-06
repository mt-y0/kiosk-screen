# CLAUDE.md — kiosk-screen

Start here: this file is the entry point to the project documentation (for humans and AI sessions).
The full docs live in [`docs/`](docs/). `README.md` and `USAGE.md` are the user-facing guides.

## What this is

A digital-signage **video generator** for a university Electronics & Communications Engineering
department. You edit `data.json` (content + timings) and optionally `MOCKUP.html` (layout + effects),
run `python generator.py`, and get seamless looping **2K + 4K MP4s** for a wall screen fed from USB.

```
data.json + MOCKUP.html + media/ ─► generator.py ─► Chromium (Playwright) screenshots ─► ffmpeg ─► output/*.mp4
```

## Documentation map

| Doc | Read it when you need… |
| --- | --- |
| [docs/architecture.md](docs/architecture.md) | the big picture: files, data flow, `generator.py` function map, design decisions |
| [docs/pipelines.md](docs/pipelines.md) | how frames are produced: **sections pipeline** (default) vs legacy **full** pipeline, loop sync modes (`fit` / `lcm` / `longest`) |
| [docs/data-reference.md](docs/data-reference.md) | every `data.json` key and its default |
| [docs/template.md](docs/template.md) | editing `MOCKUP.html`: Jinja rules, carousel engine, `data-section`, video hole, `window.kiosk` API |
| [docs/media-and-music.md](docs/media-and-music.md) | main media playlist, crossfades, ffmpeg compositing, background music pause/resume |
| [docs/commands.md](docs/commands.md) | CLI options, setup, outputs, troubleshooting |
| [docs/status.md](docs/status.md) | what has been tested, known limitations, TODO |

## Quick commands

```bash
source .venv/bin/activate                       # deps: pip install -r requirements.txt; ffmpeg + chromium on PATH
python generator.py --check                     # validate + loop plan, no rendering
python generator.py --preview                   # build/preview.html in a browser
python generator.py                             # build every resolution (sections pipeline)
python generator.py --data test-data.json --res 2k
python generator.py --pipeline full             # legacy whole-frame renderer
```

## Rules for working in this repo

- **Keep the docs in sync — every time.** Any change to behaviour, CLI options, `data.json` keys,
  defaults, the template contract (`data-section`, `data-carousel`, `[data-video-slot]`, `window.kiosk`),
  the pipelines, or the test status **must update the matching file(s) in `docs/` in the same change**,
  plus `README.md` / `USAGE.md` when user-facing usage changes, and this file's map if a doc is added,
  renamed or removed. A change is not finished until the docs describe it.
- Users edit only `data.json` (and sometimes `MOCKUP.html`); keep `generator.py` free of layout knowledge.
  Section positions are read from the DOM at run time — never hard-code pixel boxes in Python.
- The page must stay a pure function of time `t` (`kiosk.setTime(t)`); anything time-dependent must feed
  the signatures or dedupe will freeze it.
- **Claude does not generate videos.** Never run a generating command yourself (a plain
  `python generator.py …`, `--still`, or any render/encode), and don't run them in the background either.
  The user runs generation so they can watch the progress and the output. Instead, give the user the
  exact command to run (with the right `--data`, `--res`, `--pipeline` / `--sync` flags) and say what output
  to expect. You may run only the non-rendering commands yourself: `--check` and `--preview`.
- After the user has generated, read the output they paste (or `output/`) to verify the result.
- Decisions recorded in [docs/architecture.md](docs/architecture.md#decisions-already-made) are settled;
  ask before reversing them.
- `build/` and `output/` are generated and gitignored; `.venv/` is the local virtualenv.
