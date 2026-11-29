Put your media here and point to it from data.json (paths are relative to data.json):

  university.png   university logo (square PNG, transparent background)
  college.png      college logo — supplied mark (currently testtttt-removebg-preview.png)
  department.png   department logo
  staff1.jpg ...   lecturer photos (portrait, about 3:4)
  intro.mp4        first clip for the main media playlist
  campus.jpg       still image for the main media playlist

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
