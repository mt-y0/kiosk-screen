# Status, tests and TODO

## Tested (Linux, system Chromium + ffmpeg)

- [x] Template, data file and generator: `--check`, `--still`, 12 s test encodes at 2K and 4K (correct
      sizes and frame counts; 180 frames needed 56 screenshots). Seam verified at t = 0/40/80.
- [x] Media playlist (videos + images, per-item dwell, cycling) and configurable empty states
      (2-item playlist; all three lists empty).
- [x] `main_video.fade` / `transition` xfade incl. wrap, and `cycles`-driven duration (4 s video + 10 s image,
      0.5 s fade, 2 cycles = 28 s, full 60 fps 2K render; fade ramps verified at 4 s, 14 s and the seam).
- [x] Background music playlist with title card (two tones, image-only 18 s loop; title verified in pixels).
- [x] Music pause/resume around video slots (880/440/660 Hz test; muted video slot stays silent).
- [x] Music `pause_fade` ramps (measured 0.4 s ramps at the expected boundaries).
- [x] **Sections pipeline** (2026-12-06): 960×540 @ 5 fps, 42 s loop, 6 moving sections (timetable,
      quotes, media captions, staff, announcements, music card), 3-item media playlist with 0.4 s fade +
      music. 78 small screenshots (vs 111 full-page ones for the full pipeline), 4.5 s total. Video frames
      matched full-page stills at t = 2, 10.8, 13.8, 19, 26.2, 41.8 s (≈40 dB PSNR, codec noise only);
      video + AAC streams both 42 s. `--pipeline full` still builds.
- [x] `test-data.json` full 2K + 4K build with the sections pipeline (120 s @ 60 fps, fit sync, CPU x264): 774 unique section shots rendered in 16–25 s per resolution; 420 s total, almost all of it encoding. 2K = 8.3 MB, 4K = 14.2 MB.

Observed speed: CPU libx264 at 4K is the slowest step; rendering is no longer the bottleneck with the
sections pipeline.

## Not yet tested

- Windows/macOS; `codec: h265`; NVENC on this machine (no NVIDIA GPU); music with real MP3s over long loops.

## Known limitations

- Sections pipeline: background colour drift is off (static background).
- `music` section period is the whole loop (the paused music clock is not periodic per media cycle), so
  long loops with music cost more music-card screenshots (still small strips, mostly deduped).
- `media/nomedia.jpeg` referenced by `test-data.json` does not exist; the media empty state is shown.

## Owner to supply

Real lecturer photos, staff/announcement content, main media files, music; `media/uni.png`,
`media/dept.png`, `media/college.png` are present.

## TODO / ideas

- [ ] Caption timeline within one video.
- [ ] Optional: render section clips straight to an alpha video (e.g. qtrle/ProRes 4444) instead of PNG
      sequences, to cut disk I/O for very long section periods.
- [ ] Optional: reintroduce background drift in the sections pipeline as its own full-frame layer with a
      few keyframes.
