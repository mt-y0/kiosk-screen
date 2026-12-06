# `data.json` reference

Missing keys fall back to `DEFAULTS` in `generator.py` (deep-merged; `output.resolutions` is replaced,
not merged). Media paths are relative to the data file (absolute paths also work). Use `--data FILE` to
build from another file such as `test-data.json`.

| Section | Keys |
|---|---|
| `output` | `dir` (`output`), `basename` (`kiosk`), `fps` (30), `duration_seconds` (40; full pipeline), `resolutions` (`{"2k":[2560,1440],"4k":[3840,2160]}`), `codec` (`h264`/`h265`), `crf` (18), `preset` (`medium`), `gpu` (`true`: NVENC when available, else CPU), `pipeline` (`sections` \| `full`), `section_sync` (`fit` \| `lcm` \| `longest`) — see [pipelines.md](pipelines.md) |
| `branding` | `university_name`, `college_name`, `department_name`, `department_name_ar`, `university_logo`, `college_logo`, `department_logo` (missing file → generic emblem) |
| `date` | `mode` (`auto` = date at generation time, or `fixed`), `weekday_format`, `date_format` (strftime, auto mode), `weekday`, `text` (fixed mode) |
| `main_video` | **either** legacy `path` **or** `items[]`; shared `badge`, `category`, `title`, `description`, `dwell`, `fit` (`cover`/`contain`), `audio` (default `true`), `fade` (crossfade s, default 0), `transition` (xfade name, default `fade`), `cycles` (playlist repeats; 0 = not set); empty state `empty_badge`, `empty_text`, `empty_description`. Item: `{type: video\|image, path, dwell, badge?, category?, title?, description?, fit?, audio?}` — see [media-and-music.md](media-and-music.md) |
| `music` | `items[]` → `{path, title?, dwell?}` (dwell defaults to the probed file length), `title_duration` (2), `title_position` (`top-left`/`top-right`/`bottom-left`/`bottom-right`), `show_title` (true), `title_label` (`NOW PLAYING`), `pause_fade` (0.4). Legacy `path` + `title` also make one track |
| `timetable` | `title`, `subtitle`, `to_text`, carousel keys, `stages[]` → `{label, rows[]}`; rows → `{subject, room, start, end}` (max 4 rows, extras dropped with a warning) |
| `staff` | `title`, carousel keys, `members[]` → `{name, title, bio, photo, initials, tags[]}` (no photo → initials) |
| `announcements` | `title`, `subtitle`, `per_page` (5), carousel keys (per **page**), `entries[]` → `{level, tag, category, date, title, text}`; `level`: `urgent`, `change`, `deadline`, `event`, `notice`; `empty_text` |
| `quotes` | `title_ar`, `subtitle`, carousel keys, `entries[]` → `{ar, en, author, role}`, `empty_text` |
| `footer` | `website`, `center_text`, `email`, `phone` |

## Carousel keys

Timetable, staff, announcements and quotes accept:

- `dwell` — seconds per slide (with the sections pipeline and `section_sync: fit` this may be retimed
  slightly so the loop is seamless; `--check` shows the final value)
- `transition` — seconds of animation between slides
- `effect` — `fade`, `slide`, `slide-up`, `zoom`, `none` (or any CSS effect you add, see [template.md](template.md))
- `offset` — seconds; shifts the carousel's phase (staggers carousels)

Internal carousel names: `tt` (timetable), `staff`, `ann` (announcements), `quotes`, plus the generated
`media` carousel (captions; `dwells[]` per item, `transition` = `main_video.fade`, `transition_at: "end"`).

## Empty states

`normalize_media()` turns `main_video` into `d["media"]`, a list of uniform items (`video` / `image` /
`empty`). Missing files are warned and skipped. If nothing usable remains, one synthetic `empty` item is
made from `empty_badge` / `empty_text` / `empty_description`. Announcements and quotes show their
`.empty-state` slide with their `empty_text`. No wording is hard-coded in the template.

## Naming caveat

Avoid dict-method names as data keys (`items`, `keys`, `values`, …) in sections the template iterates —
Jinja would resolve the method. That is why lists are called `entries` / `members`
(`main_video.items` and `music.items` are only read by Python).
