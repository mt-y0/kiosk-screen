# Main media and music

## Media playlist

`main_video` is either a legacy single `path` or an `items[]` playlist of videos and images. Each item has
a `type` (or it is inferred from the extension), a `path` and a `dwell`. Captions (`badge`, `category`,
`title`, `description`), `fit` and `audio` are inherited from the top level when omitted.

`finalize_media()`:

- snaps dwells and `fade` to whole frames; clamps `fade` to the shortest dwell; disables it for < 2 items;
- a single item without a dwell (and no `cycles`) **fills the loop** (`_fill`); in the sections pipeline
  it is resized to the final loop length after planning;
- computes `d["media_cycle"]` (sum of dwells — a fade overlaps slots and does not add time);
- builds the `media` caption carousel (`dwells[]`, `transition_at: "end"` so captions fade on the same
  boundaries as the picture);
- with `cycles > 0`, duration = `cycles × media_cycle`.

## Compositing (`encode()`)

Each item is an ffmpeg input (`-stream_loop -1` for videos, `-loop 1` for images), trimmed and scaled
(`cover` = scale + crop, `contain` = scale + pad) into the `[data-video-slot]` box:

- `fade == 0`: `concat` the segments trimmed to `dwell`;
- `fade > 0`: each segment is extended by `fade` and chained with
  `xfade=transition=<name>:duration=<fade>:offset=<boundary-fade>`; a short segment of item #1 is appended
  so the last fade ends exactly on the loop point.

One cycle is built per repeat (per-cycle filter graphs, no in-memory `loop`), concatenated to cover the
loop, then placed on a black canvas *under* the transparent PNG layer(s). `--still` trims at `t % media_cycle`.

Audio mirrors the same boundaries with `afade` + `adelay` + `amix` (or `concat` without fade). Real video
audio is split with `asplit` so a pad is never consumed twice; videos without an audio stream, or with
`audio: false`, get silence.

## Background music

`normalize_music()` validates `music.items[]`; `finalize_music()` probes durations when `dwell` is
omitted, snaps to frames, validates the title corner, clamps `title_duration` and `pause_fade`, and records:

- `media_slots[]`, `music_offsets[]` (music-clock position at each slot), `music_span` (non-video seconds per
  media cycle), `fade`, `pause_fade`, `active`.

Behaviour:

- With no video in the playlist, music plays continuously and cycles through its tracks.
- With video slots, the music **clock pauses** during each video (the clip's own audio, or silence, is
  heard) and the next image resumes from the same offset. `pause_fade` (default 0.4 s, ≤ half the shortest
  slot) ramps audio down/up at every video/image boundary so it sounds like a pause, not a restart.
- `-t n_frames/fps` bounds the AAC stream.
- The title card in `MOCKUP.html` uses the same slot data: it appears for `title_duration` seconds of
  *music time* at the start of each track, never during a video slot.

## Seamless loop rules

- Each carousel cycle is `count × dwell`; the media cycle is the sum of item dwells; the music cycle is the
  sum of track dwells.
- Full pipeline: the duration must be a multiple of **every** carousel cycle, of the media cycle and (images
  only) of the music cycle; with videos, the total image-only time over the loop must be a multiple of the
  music cycle. `--check` prints the LCM and warns.
- Sections pipeline: carousels are handled by `section_sync` ([pipelines.md](pipelines.md)); media and
  music-without-video are anchors and the loop is rounded up to a multiple of them. The music-with-video
  rule above still applies and is warned by `--check`.
- `duration × fps` must be an integer; each no-fade video should fit its slot a whole number of times.
