Put your media here and point to it from data.json (paths are relative to data.json):

  university.png   university logo (square PNG, transparent background)
  college.png      college logo — supplied mark (currently testtttt-removebg-preview.png)
  department.png   department logo
  staff1.jpg ...   lecturer photos (portrait, about 3:4)
  intro.mp4        first clip for the main media playlist
  campus.jpg       still image for the main media playlist
  morning.mp3      background music track (pauses during video slots, resumes on images)
  campus.mp3       second background music track

The centre window can show one file ("main_video": {"path": "media/intro.mp4"}) or a playlist:

  "main_video": {
    "cycles": 2,
    "fade": 0.5,
    "transition": "fade",
    "items": [
      {"type": "video", "path": "media/intro.mp4", "dwell": 12, "title": "Our Department"},
      {"type": "image", "path": "media/campus.jpg", "dwell": 8, "title": "Our Campus"}
    ],
    "empty_text": "No media available at the moment."
  }

Videos loop inside their dwell; images hold for their dwell; the list cycles. `fade` crossfades between
items (including the last one back to the first at the loop seam) without adding to the duration.
`cycles` sets the loop length to cycles × sum(dwells); leave it 0 to use output.duration_seconds instead.
If a file is missing it is warned and skipped. If nothing usable remains, empty_text is shown instead.
Logos/photos without files fall back to placeholder emblems / initials.

Music tracks are listed separately and cycle through their own slots:

  "music": {
    "items": [
      {"path": "media/morning.mp3", "title": "Morning Ambient", "dwell": 30},
      {"path": "media/campus.mp3", "title": "Campus Sunrise", "dwell": 45}
    ],
    "title_duration": 2,
    "title_position": "top-right",
    "show_title": true,
    "title_label": "NOW PLAYING"
  }

Leave out `dwell` to use the file's own duration. The title appears at the start of each track for
`title_duration` seconds in the chosen corner (`top-left`, `top-right`, `bottom-left`, `bottom-right`),
only while music is audible. During a video slot the clip's own audio is used and the music clock pauses;
the next image resumes from the same point. Set `"audio": false` on a video if you want its slot silent —
music still stays paused for that slot.
