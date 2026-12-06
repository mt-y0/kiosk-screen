#!/usr/bin/env python3
"""Kiosk video generator.

    python3 generator.py                 # build every resolution in data.json
    python3 generator.py --check         # validate data + loop report, no rendering
    python3 generator.py --preview       # live preview page (build/preview.html)
    python3 generator.py --still 12      # PNG still at t=12s
    python3 generator.py --res 4k        # only one resolution
    python3 generator.py --cycles 2      # duration = 2 × media playlist cycle
    python3 generator.py --fade 0.5      # override main_video.fade
    python3 generator.py --pipeline full # legacy whole-frame renderer
    python3 generator.py --sync lcm      # sections pipeline: exact LCM loop, no retiming

See CLAUDE.md and docs/ for the full documentation.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from concurrent.futures import ProcessPoolExecutor, as_completed
from fractions import Fraction
from multiprocessing import Value
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DESIGN_W, DESIGN_H = 1920, 1080

DEFAULTS = {
    "output": {
        "dir": "output", "basename": "kiosk", "fps": 30, "duration_seconds": 40,
        "resolutions": {"2k": [2560, 1440], "4k": [3840, 2160]},
        "codec": "h264", "crf": 18, "preset": "medium", "gpu": True,
        "pipeline": "sections", "section_sync": "fit",
    },
    "branding": {
        "university_name": "University Name", "college_name": "College of Engineering",
        "department_name": "Department Name", "department_name_ar": "",
        "university_logo": "", "college_logo": "", "department_logo": "",
    },
    "date": {"mode": "auto", "weekday_format": "%A", "date_format": "%d %B %Y", "weekday": "", "text": ""},
    "main_video": {
        "path": "", "items": [], "dwell": None,
        "cycles": 0, "fade": 0.0, "transition": "fade",
        "badge": "NOW PLAYING", "category": "", "title": "", "description": "",
        "fit": "cover", "audio": True,
        "empty_badge": "STANDBY", "empty_text": "No media available at the moment.",
        "empty_description": "",
    },
    "music": {
        "path": "", "items": [], "title_duration": 2.0, "title_position": "top-left",
        "show_title": True, "title_label": "NOW PLAYING", "pause_fade": 0.4,
    },
    "timetable": {"title": "Weekly Timetable", "subtitle": "", "to_text": "to", "dwell": 8,
                  "transition": 0.6, "effect": "slide", "offset": 0, "stages": []},
    "staff": {"title": "Faculty Members", "dwell": 8, "transition": 0.8, "effect": "fade",
              "offset": 0, "members": []},
    "announcements": {"title": "Announcements", "subtitle": "", "per_page": 5, "dwell": 15,
                      "transition": 0.6, "effect": "slide-up", "offset": 0, "entries": [],
                      "empty_text": "There are no announcements at the moment. Please check back later."},
    "quotes": {"title_ar": "مقولات العلماء", "subtitle": "Scientific Wisdom", "dwell": 10,
               "transition": 0.8, "effect": "fade", "offset": 0, "entries": [],
               "empty_text": "No quotes available at the moment."},
    "footer": {"website": "", "center_text": "", "email": "", "phone": ""},
}

TITLE_WORDS = {"dr", "prof", "professor", "mr", "mrs", "ms", "eng", "assoc", "asst", "assist"}
VIDEO_SUFFIXES = {".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi", ".ogv"}
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".avif"}
AUDIO_SUFFIXES = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".oga", ".opus",
                  ".aiff", ".aif", ".wma"}
TITLE_POSITIONS = {"top-left", "top-right", "bottom-left", "bottom-right"}
PIPELINES = ("sections", "full")
SECTION_SYNCS = ("fit", "lcm", "longest")


# ----------------------------------------------------------------------------- progress

class ProgressBar:
    """Small in-place terminal bar that works for both render and encode steps."""

    def __init__(self, label: str, total: int, width: int = 32):
        self.label = label
        self.total = max(1, int(total))
        self.width = width
        self.last = -1

    def draw(self, value: int) -> None:
        value = min(self.total, max(0, int(value)))
        if value == self.last:
            return
        self.last = value
        frac = value / self.total
        filled = int(self.width * frac)
        bar = "█" * filled + "░" * (self.width - filled)
        sys.stdout.write(f"\r    {self.label}: [{bar}] {value}/{self.total} ({frac * 100:5.1f}%)")
        sys.stdout.flush()

    def finish(self) -> None:
        self.draw(self.total)
        sys.stdout.write("\n")
        sys.stdout.flush()


# ----------------------------------------------------------------------------- data

def deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def resolve_path(base: Path, p: str) -> Path:
    pp = Path(p)
    return pp if pp.is_absolute() else (base / pp)


def media_url(base: Path, p: str, warnings: list, what: str) -> str:
    if not p:
        return ""
    path = resolve_path(base, p)
    if not path.exists():
        warnings.append(f"missing media for {what}: {path}")
        return ""
    return path.resolve().as_uri()


def make_initials(name: str) -> str:
    words = [w for w in re.split(r"\s+", name.strip()) if w and w.lower().strip(".") not in TITLE_WORDS]
    return "".join(w[0] for w in words[:2]).upper() or "?"


def carousel_cfg(sec: dict, count: int) -> dict:
    return {
        "dwell": float(sec.get("dwell") or 8),
        "transition": float(sec.get("transition", 0.6)),
        "effect": str(sec.get("effect", "fade")),
        "offset": float(sec.get("offset", 0)),
        "ease": str(sec.get("ease", "inOut")),
        "count": count,
    }


def normalize_media(mv: dict, base: Path, warnings: list) -> list:
    """Turn main_video (legacy `path` or new `items[]`) into one ordered item list.

    Every item gets the same shape so the template and ffmpeg only deal with one thing.
    A `dwell` of None means "fill the whole loop" and is resolved once the duration is known.
    """
    raw = mv.get("items")
    if not isinstance(raw, list):
        raw = []
    if not raw and mv.get("path"):
        raw = [{"path": mv["path"]}]          # backward-compatible single media file

    items = []
    for index, entry in enumerate(raw, start=1):
        if not isinstance(entry, dict):
            warnings.append(f"main_video.items[{index - 1}] is not an object; skipped")
            continue
        name = str(entry.get("path") or "").strip()
        if not name:
            warnings.append(f"main_video.items[{index - 1}] has no path; skipped")
            continue
        path = resolve_path(base, name)
        if not path.exists():
            warnings.append(f"main media file not found: {path} (item skipped)")
            continue
        kind = str(entry.get("type") or "").strip().lower()
        if kind not in ("video", "image"):
            ext = path.suffix.lower()
            kind = "video" if ext in VIDEO_SUFFIXES else ("image" if ext in IMAGE_SUFFIXES else "")
        if not kind:
            warnings.append(f"cannot tell if {name} is a video or an image; set its 'type'")
            continue
        fit = entry.get("fit", mv.get("fit", "cover"))
        if fit not in ("cover", "contain"):
            fit = "cover"
        dwell = entry.get("dwell", mv.get("dwell"))
        try:
            dwell = None if dwell is None or dwell == "" else float(dwell)
        except (TypeError, ValueError):
            warnings.append(f"invalid dwell for {name}; using the default")
            dwell = None
        if dwell is not None and dwell <= 0:
            warnings.append(f"dwell for {name} must be positive; using the default")
            dwell = None
        items.append({
            "type": kind,
            "path": name,
            "url": path.resolve().as_uri(),
            "_path": path.resolve(),
            "dwell": dwell,
            "badge": entry.get("badge", mv.get("badge", "")),
            "category": entry.get("category", mv.get("category", "")),
            "title": entry.get("title", mv.get("title", "")),
            "description": entry.get("description", mv.get("description", "")),
            "fit": fit,
            "audio": bool(entry.get("audio", mv.get("audio", True))) and kind == "video",
        })

    if not items:
        # Configurable empty state: no usable media at all.
        items = [{
            "type": "empty", "path": "", "url": "", "_path": None, "dwell": None,
            "badge": mv.get("empty_badge", "STANDBY"), "category": "",
            "title": mv.get("empty_text", ""), "description": mv.get("empty_description", ""),
            "fit": "cover", "audio": False,
        }]
    return items


def normalize_music(music: dict, base: Path, warnings: list) -> list:
    """Turn the music section into ordered audio items.

    A `dwell` of None means "use the file's own duration"; finalize_music() probes it
    once the frame rate is known. Music is mixed around video slots: video slots use
    their own audio while the music clock pauses, then music resumes on image slots.
    """
    raw = music.get("items")
    if not isinstance(raw, list):
        raw = []
    if not raw and music.get("path"):
        raw = [{"path": music["path"], "title": music.get("title", "")}]
    items = []
    for index, entry in enumerate(raw, start=1):
        if not isinstance(entry, dict):
            warnings.append(f"music.items[{index - 1}] is not an object; skipped")
            continue
        name = str(entry.get("path") or "").strip()
        if not name:
            warnings.append(f"music.items[{index - 1}] has no path; skipped")
            continue
        path = resolve_path(base, name)
        if not path.exists():
            warnings.append(f"music file not found: {path} (item skipped)")
            continue
        if path.suffix.lower() not in AUDIO_SUFFIXES:
            warnings.append(f"music file has an unusual extension: {name}; ffmpeg will try to read it")
        dwell = entry.get("dwell")
        try:
            dwell = None if dwell is None or dwell == "" else float(dwell)
        except (TypeError, ValueError):
            warnings.append(f"invalid dwell for music item {index}; using the file duration")
            dwell = None
        if dwell is not None and dwell <= 0:
            warnings.append(f"dwell for music item {index} must be positive; using the file duration")
            dwell = None
        items.append({
            "path": name,
            "title": str(entry.get("title") or path.stem),
            "dwell": dwell,
            "_path": path.resolve(),
        })
    return items


def snap_seconds(value, fps, warnings: list, what: str) -> float:
    """Turn a user-supplied number of seconds into a whole number of frames."""
    frame = 1.0 / float(fps)
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        warnings.append(f"invalid {what}; using 0")
        return 0.0
    if seconds < 0:
        warnings.append(f"{what} cannot be negative; using 0")
        return 0.0
    return round(seconds * float(fps)) / float(fps)


def media_transition_name(value) -> str:
    """Keep the xfade transition name simple so it is safe inside filter_complex."""
    name = str(value or "fade").strip().lower()
    return name if re.fullmatch(r"[a-z0-9_]+", name) else "fade"


def finalize_media(d: dict, duration_hint: float, fps, warnings: list, cycles: int = 0,
                   check_duration: bool = True) -> float:
    """Resolve dwell/fade, build the media carousel config, and return the loop duration.

    When `cycles` is set, duration is derived from the playlist: cycles × sum(dwells).
    Otherwise the old `output.duration_seconds` behaviour is kept.
    """
    items = d["media"]
    real = [it for it in items if it["type"] in ("video", "image")]
    frame = 1.0 / float(fps)
    for it in items:
        if it["dwell"] is None:
            # A single legacy item used to fill the whole loop. With cycles, every item
            # needs its own slot, so fall back to the normal 8s default instead.
            fill = cycles <= 0 and len(real) <= 1
            it["_fill"] = fill                 # sections pipeline re-fits it to the final loop
            it["dwell"] = duration_hint if fill else 8.0
        it["dwell"] = max(frame, snap_seconds(it["dwell"], fps, warnings, "media dwell"))
    d["has_media"] = bool(real)
    d["media_cycle"] = sum(it["dwell"] for it in items)
    for it in real:
        if it["type"] == "video" and it["audio"]:
            it["_has_audio"] = probe_has_audio(it["_path"])
            if not it["_has_audio"]:
                warnings.append(f"video {it['path']} has no audio stream; its slot will be silent")

    fade = snap_seconds(d["main_video"].get("fade", 0), fps, warnings, "main_video.fade")
    if len(real) < 2:
        if fade > 0:
            warnings.append("main_video.fade needs at least two media items; disabling it")
        fade = 0.0
    elif fade > 0:
        shortest = min(it["dwell"] for it in real)
        if fade > shortest:
            warnings.append(f"main_video.fade ({fade:g}s) is longer than the shortest "
                            f"dwell ({shortest:g}s); clamping it")
            fade = shortest
    d["media_fade"] = fade
    d["media_transition"] = media_transition_name(d["main_video"].get("transition", "fade"))

    d["carousels"]["media"] = {
        "dwell": 8.0,
        "dwells": [it["dwell"] for it in items],
        "transition": fade,
        "transition_at": "end" if fade > 0 else "start",
        "effect": "fade", "offset": 0, "ease": "inOut", "count": len(items),
    }

    duration = cycles * d["media_cycle"] if cycles > 0 else duration_hint
    d["output"]["duration_seconds"] = duration
    cycle = d["media_cycle"]
    if check_duration and real and abs(duration / cycle - round(duration / cycle)) > 1e-6:
        warnings.append(f"duration ({duration:g}s) is not a multiple of the media cycle ({cycle:g}s): "
                        f"the media will cut at the loop seam")
    return duration


def finalize_music(d: dict, fps, warnings: list) -> None:
    """Resolve music track dwells, title-card settings, and the paused music clock.

    Music is never switched off just because a video exists. Video slots play their
    own audio while the music clock is paused; image slots consume music time and
    the next image slot resumes from exactly the same music-clock offset.
    """
    m = d["music"]
    items = d.get("_music_items", [])
    media = [it for it in d["media"] if it["type"] in ("video", "image")]
    has_video = any(it["type"] == "video" for it in media)
    # Capture the user's title settings before normalising the section below.
    title_label = str(m.get("title_label", "NOW PLAYING"))
    show_title = bool(m.get("show_title", True))
    pos_raw = str(m.get("title_position", "top-left"))
    title_duration_raw = m.get("title_duration", 2)
    pause_fade_raw = m.get("pause_fade", 0.4)

    m.update({
        "active": False, "items": [], "dwells": [], "titles": [], "cycle": 0.0,
        "show_title": False, "title_duration": 0.0, "title_position": "top-left",
        "title_label": title_label,
        "has_video": has_video, "media_slots": [], "music_offsets": [],
        "media_cycle": 0.0, "music_span": 0.0, "fade": 0.0, "pause_fade": 0.0,
    })
    d["music_cycle"] = 0.0
    if not items:
        return

    frame = 1.0 / float(fps)
    for it in items:
        if it["dwell"] is None:
            probed = probe_duration(it["_path"])
            if not probed or probed <= 0:
                warnings.append(f"cannot probe music duration for {it['path']}; using 8s")
                probed = 8.0
            it["dwell"] = probed
        it["dwell"] = max(frame, snap_seconds(it["dwell"], fps, warnings, "music dwell"))

    pos = re.sub(r"[\s_]+", "-", pos_raw.strip().lower())
    if pos not in TITLE_POSITIONS:
        warnings.append(f"music.title_position '{pos}' is invalid; using top-left")
        pos = "top-left"
    title_duration = snap_seconds(title_duration_raw, fps, warnings, "music.title_duration")
    shortest = min(it["dwell"] for it in items)
    if show_title and title_duration > shortest:
        warnings.append(f"music.title_duration ({title_duration:g}s) is longer than the shortest "
                        f"track ({shortest:g}s); clamping it")
        title_duration = shortest
    if show_title and title_duration <= 0:
        warnings.append("music.title_duration is 0; the title card is disabled")
        show_title = False

    # A short fade makes the pause sound deliberate instead of like a hard stop
    # and restart. Keep it no longer than half the shortest media slot so both
    # sides of a video boundary have room to fade.
    pause_fade = 0.0
    if has_video and media:
        pause_fade = snap_seconds(pause_fade_raw, fps, warnings, "music.pause_fade")
        limit = min(it["dwell"] for it in media) / 2.0
        if pause_fade > limit:
            warnings.append(f"music.pause_fade ({pause_fade:g}s) is longer than half the shortest "
                             f"media slot ({limit:g}s); clamping it")
            pause_fade = snap_seconds(limit, fps, [], "music.pause_fade")

    # The music clock only advances over non-video slots. Video slots keep the
    # offset they inherited, so the next image resumes from the very same point.
    offsets, music_time = [], 0.0
    for it in media:
        offsets.append(music_time)
        if it["type"] != "video":
            music_time += it["dwell"]
    if media and music_time <= 0:
        warnings.append("every main media slot is a video; the music tracks will not be heard")

    m.update({
        "active": True,
        "items": [{"path": it["path"], "title": it["title"], "dwell": it["dwell"]} for it in items],
        "dwells": [it["dwell"] for it in items],
        "titles": [it["title"] for it in items],
        "cycle": sum(it["dwell"] for it in items),
        "show_title": show_title,
        "title_duration": title_duration,
        "title_position": pos,
        "title_label": str(m.get("title_label", "NOW PLAYING")),
        "media_slots": [{"dwell": it["dwell"], "video": it["type"] == "video"} for it in media],
        "music_offsets": offsets,
        "media_cycle": float(d.get("media_cycle", 0.0)),
        "music_span": music_time,
        "fade": float(d.get("media_fade", 0.0)),
        "pause_fade": pause_fade,
    })
    d["music_cycle"] = m["cycle"]


def load_data(path: Path, warnings: list) -> dict:
    raw = json.loads(path.read_text(encoding="utf-8"))
    d = deep_merge(DEFAULTS, raw)
    if "resolutions" in raw.get("output", {}):          # replace, don't merge
        d["output"]["resolutions"] = raw["output"]["resolutions"]
    if not isinstance(d.get("music"), dict):
        warnings.append("music section must be an object; using defaults")
        d["music"] = copy.deepcopy(DEFAULTS["music"])
    base = path.parent
    d["_base"] = base

    b = d["branding"]
    b["university_logo_url"] = media_url(base, b.get("university_logo", ""), warnings, "branding.university_logo")
    b["college_logo_url"] = media_url(base, b.get("college_logo", ""), warnings, "branding.college_logo")
    b["department_logo_url"] = media_url(base, b.get("department_logo", ""), warnings, "branding.department_logo")

    dd = d["date"]
    now = dt.datetime.now()
    if dd.get("mode", "auto") == "auto":
        dd["weekday_text"] = now.strftime(dd["weekday_format"])
        dd["date_text"] = now.strftime(dd["date_format"])
    else:
        dd["weekday_text"], dd["date_text"] = dd.get("weekday", ""), dd.get("text", "")

    d["media"] = normalize_media(d["main_video"], base, warnings)
    d["has_media"] = any(it["type"] in ("video", "image") for it in d["media"])
    d["_music_items"] = normalize_music(d["music"], base, warnings)

    for st in d["timetable"]["stages"]:
        if len(st.get("rows", [])) > 4:
            warnings.append(f"timetable '{st.get('label')}' has more than 4 rows; extra rows ignored")
            st["rows"] = st["rows"][:4]

    for m in d["staff"]["members"]:
        m["photo_url"] = media_url(base, m.get("photo", ""), warnings, f"staff '{m.get('name')}' photo")
        m["initials"] = m.get("initials") or make_initials(m.get("name", ""))
        m.setdefault("tags", [])

    a = d["announcements"]
    per = max(1, int(a.get("per_page", 5)))
    ents = a["entries"]
    a["pages"] = [ents[i:i + per] for i in range(0, len(ents), per)]

    o = d["output"]
    o["fps"] = float(o["fps"]) if float(o["fps"]) != int(float(o["fps"])) else int(o["fps"])
    d["carousels"] = {
        "tt": carousel_cfg(d["timetable"], len(d["timetable"]["stages"])),
        "staff": carousel_cfg(d["staff"], len(d["staff"]["members"])),
        "quotes": carousel_cfg(d["quotes"], len(d["quotes"]["entries"])),
        "ann": carousel_cfg(a, len(a["pages"])),
    }
    return d


# ----------------------------------------------------------------------------- loop report

def frac(x) -> Fraction:
    return Fraction(str(x)).limit_denominator(10000)


def lcm_frac(fs: list) -> Fraction:
    num = 1
    den = 0
    for f in fs:
        num = num * f.numerator // math.gcd(num, f.numerator)
        den = math.gcd(den, f.denominator)
    return Fraction(num, den or 1)


def probe_duration(path: Path):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True)
        return float(r.stdout.strip())
    except Exception:
        return None


def probe_has_audio(path: Path) -> bool:
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a",
                            "-show_entries", "stream=index", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True)
        return bool(r.stdout.strip())
    except Exception:
        return False


def loop_report(d: dict, duration: float, fps) -> tuple[list, list]:
    lines, warns = [], []
    cycles = []
    for name, c in d["carousels"].items():
        if name == "media":
            continue                          # reported separately below
        if c["count"] > 1:
            cyc = frac(c["count"]) * frac(c["dwell"])
            cycles.append(cyc)
            ok = (frac(duration) / cyc).denominator == 1
            lines.append(f"  {name:7s} {c['count']} slides x {c['dwell']:g}s = {float(cyc):g}s cycle  {'OK' if ok else 'NOT a divisor of duration'}")
            if not ok:
                warns.append(f"duration {duration:g}s is not a multiple of the '{name}' cycle ({float(cyc):g}s): the loop will jump")
        elif c["count"] == 1:
            lines.append(f"  {name:7s} 1 slide (static)")
        else:
            key = "announcements" if name == "ann" else name
            lines.append(f"  {name:7s} empty (using {key}.empty_text)")
    if cycles:
        L = lcm_frac(cycles)
        lines.append(f"  loop-safe durations: multiples of {float(L):g}s  ({float(L):g}, {float(2*L):g}, {float(3*L):g}, ...)")
    if abs(duration * float(fps) - round(duration * float(fps))) > 1e-6:
        warns.append(f"duration x fps ({duration * float(fps):g}) is not a whole number of frames")
    media = [it for it in d["media"] if it["type"] in ("video", "image")]
    if not media:
        lines.append("  media   empty (using main_video.empty_text)")
    else:
        cycle = d["media_cycle"]
        fade = d.get("media_fade", 0.0)
        kinds = "+".join(it["type"] for it in media)
        ok = abs(duration / cycle - round(duration / cycle)) <= 1e-6
        dwells = " + ".join(f"{it['dwell']:g}s" for it in media)
        cycles = int(round(duration / cycle)) if ok else 0
        suffix = f", {cycles} cycle(s)" if cycles else ""
        lines.append(f"  media   {len(media)} items ({kinds}): {dwells} = {cycle:g}s cycle"
                     f"{suffix}  {'OK' if ok else 'NOT a divisor of duration'}")
        if fade > 0:
            lines.append(f"          fade {fade:g}s at every boundary, including the wrap to item #1")
        for index, it in enumerate(media, start=1):
            if it["type"] != "video":
                continue
            vd = probe_duration(it["_path"])
            if not vd:
                continue
            slot = it["dwell"] + (fade if fade > 0 else 0)
            ratio = slot / vd
            note = " (fade borrows the next frames)" if fade > 0 else ""
            lines.append(f"          #{index} video {vd:g}s in {it['dwell']:g}s slot"
                         f" (+{fade:g}s fade) -> {ratio:g}x{note}")
            if fade == 0 and abs(ratio - round(ratio)) > 0.02:
                warns.append(f"media item #{index} ({vd:g}s video) does not fit its "
                             f"{slot:g}s slot a whole number of times: it will be cut")

    music = d.get("music", {})
    if music.get("active"):
        cycle = float(music["cycle"])
        dwells = " + ".join(f"{v:g}s" for v in music["dwells"])
        lines.append(f"  music   {len(music['dwells'])} tracks: {dwells} = {cycle:g}s cycle")
        if music.get("has_video") and music.get("media_slots"):
            slots = music["media_slots"]
            videos = sum(1 for s in slots if s.get("video"))
            span = float(music.get("music_span", 0.0))
            if span > 0:
                media_cycle = float(d.get("media_cycle", 0.0))
                repeats = 1
                if media_cycle > 0 and abs(duration / media_cycle - round(duration / media_cycle)) <= 1e-6:
                    repeats = max(1, int(round(duration / media_cycle)))
                image_total = repeats * span
                ok = cycle > 0 and abs(image_total / cycle - round(image_total / cycle)) <= 1e-6
                suffix = f", {int(round(image_total / cycle))} cycle(s)" if ok else ""
                lines.append(f"          pauses in {videos} video slot(s); {span:g}s of music per "
                             f"media cycle, {image_total:g}s over {repeats} media cycle(s){suffix}  "
                             f"{'OK' if ok else 'NOT a multiple of music cycle'}")
                pause_fade = float(music.get("pause_fade", 0.0))
                if pause_fade > 0:
                    lines.append(f"          {pause_fade:g}s audio fade at every video boundary "
                                 "(music holds its position while paused)")
                if not ok:
                    warns.append(f"total non-video media time ({image_total:g}s) is not a multiple "
                                 f"of the music cycle ({cycle:g}s): music will cut at the loop seam")
                if music.get("show_title"):
                    lines.append(f"          '{music.get('title_label', 'NOW PLAYING')}' title for "
                                 f"{music['title_duration']:g}s at {music['title_position']} "
                                 "(image slots only)")
            else:
                lines.append("          paused for the entire loop (all media slots are video)")
        else:
            ok = cycle > 0 and abs(duration / cycle - round(duration / cycle)) <= 1e-6
            n_cycles = int(round(duration / cycle)) if ok else 0
            suffix = f", {n_cycles} cycle(s)" if n_cycles else ""
            lines.append(f"          {duration:g}s of loop time{suffix}  "
                         f"{'OK' if ok else 'NOT a divisor of duration'}")
            if not ok:
                warns.append(f"duration {duration:g}s is not a multiple of the music cycle ({cycle:g}s): "
                             "the last track will be cut at the loop seam")
            if music.get("show_title"):
                lines.append(f"          '{music.get('title_label', 'NOW PLAYING')}' title for "
                             f"{music['title_duration']:g}s at {music['title_position']} on each track")
    else:
        lines.append("  music   none")
    return lines, warns


# ----------------------------------------------------------------------------- sections plan

CAROUSEL_NAMES = {"tt": "timetable", "ann": "announcements"}


def carousel_cycle(c: dict) -> float:
    if c.get("dwells"):
        return float(sum(c["dwells"]))
    return c["count"] * float(c["dwell"])


def lcm_int(values) -> int:
    out = 1
    for v in values:
        out = out * v // math.gcd(out, v)
    return out


def plan_sections(d: dict, fps, sync: str, explicit, warnings: list) -> tuple[float, list]:
    """Decide the loop length for the sections pipeline and, with sync=fit, retime carousels.

    Every moving section is rendered for exactly one of its own cycles and looped by
    ffmpeg, so the loop only has to be a whole multiple of each section cycle:
      fit      loop = longest section; other carousels get a slightly different dwell so
               they repeat a whole number of times inside it (default, shortest output)
      lcm      loop = LCM of every cycle; dwells untouched (can get very long)
      longest  loop = longest section; dwells untouched, others may jump at the seam
    Media (unless it is a single fill-the-loop item) and music without video are
    anchors: they are never retimed and the loop is rounded up to a multiple of them.
    Everything is done in whole frames so the section clips tile the loop exactly.
    """
    fps_f = float(fps)

    def frames(sec: float) -> int:
        return max(1, int(round(float(sec) * fps_f)))

    lines = []
    car = {n: c for n, c in d["carousels"].items() if n != "media" and c["count"] > 1}
    real = [it for it in d["media"] if it["type"] in ("video", "image")]
    fill = any(it.get("_fill") for it in real)
    anchors = {}
    if real and not fill:
        anchors["media"] = frames(d["media_cycle"])
    m = d.get("music", {})
    if m.get("active") and not m.get("has_video"):
        anchors["music"] = frames(m["cycle"])
    anchor = lcm_int(anchors.values()) if anchors else 0
    cyc = {n: frames(carousel_cycle(c)) for n, c in car.items()}
    every = list(cyc.values()) + list(anchors.values())

    if explicit:
        nd, how = frames(explicit), "fixed by --duration / main_video.cycles"
    elif not every:
        nd, how = frames(d["output"]["duration_seconds"]), "nothing moves; using output.duration_seconds"
    elif sync == "lcm":
        nd, how = lcm_int(every), "LCM of every section cycle"
    else:
        nd, how = max(every), "longest section"
        if anchor and nd % anchor:
            nd = -(-nd // anchor) * anchor
            how += ", rounded up to a whole number of media/music cycles"
    duration = nd / fps_f
    if sync == "lcm" and duration > 900:
        warnings.append(f"sync=lcm gives a {duration:g}s loop; consider --sync fit")
    lines.append(f"Sections plan (sync={sync}): loop = {duration:g}s ({how})")

    for n, c in car.items():
        label = CAROUSEL_NAMES.get(n, n)
        old_dwell, old_cyc = float(c["dwell"]), cyc[n] / fps_f
        if nd % cyc[n] == 0:
            lines.append(f"  {label:13s} {c['count']} x {old_dwell:g}s = {old_cyc:g}s, plays {nd // cyc[n]}x  OK")
            continue
        if sync != "fit":
            lines.append(f"  {label:13s} {c['count']} x {old_dwell:g}s = {old_cyc:g}s  jumps at the seam")
            warnings.append(f"{label} cycle ({old_cyc:g}s) does not divide the {duration:g}s loop: "
                            "it will jump at the seam (use --sync fit or lcm)")
            continue
        k0 = max(1, round(nd / cyc[n]))
        k = min((k for k in range(1, nd + 1) if nd % k == 0), key=lambda k: (abs(k - k0), k))
        new_cyc = nd // k
        new_dwell = new_cyc / fps_f / c["count"]
        c["dwell"] = new_dwell
        c["transition"] = min(float(c["transition"]), new_dwell)
        cyc[n] = new_cyc
        lines.append(f"  {label:13s} {c['count']} x {old_dwell:g}s = {old_cyc:g}s  ->  dwell {new_dwell:.4g}s "
                     f"= {new_cyc / fps_f:g}s, plays {k}x  (retimed)")

    for n, f in anchors.items():
        ok = nd % f == 0
        lines.append(f"  {n:13s} {f / fps_f:g}s cycle, plays {nd / f:g}x  {'OK' if ok else 'jumps at the seam'}")
        if not ok:
            warnings.append(f"{n} cycle ({f / fps_f:g}s) does not divide the {duration:g}s loop")

    if fill:
        for it in real:
            it["dwell"] = duration
        d["media_cycle"] = duration
        d["carousels"]["media"]["dwells"] = [duration] * len(d["media"])
        lines.append(f"  media         single item fills the {duration:g}s loop")
    d["output"]["duration_seconds"] = duration
    return duration, lines


# ----------------------------------------------------------------------------- html

def render_html(d: dict, preview: bool, template: str, out_path: Path, duration: float, fps) -> Path:
    from jinja2 import Environment, FileSystemLoader, select_autoescape
    env = Environment(loader=FileSystemLoader(str(ROOT)), autoescape=select_autoescape(["html", "xml"]),
                      trim_blocks=True, lstrip_blocks=True)
    ctx = {k: v for k, v in d.items() if not k.startswith("_")}
    m = d.get("music", {})
    ctx["kiosk_cfg"] = {
        "preview": preview, "duration": duration, "fps": float(fps), "carousels": d["carousels"],
        "static_bg": d.get("_pipeline") == "sections",
        "music": {
            "active": bool(m.get("active")),
            "show_title": bool(m.get("show_title")),
            "title_duration": float(m.get("title_duration", 0)),
            "title_position": str(m.get("title_position", "top-left")),
            "title_label": str(m.get("title_label", "NOW PLAYING")),
            "titles": list(m.get("titles", [])),
            "dwells": list(m.get("dwells", [])),
            "has_video": bool(m.get("has_video")),
            "media_slots": [dict(s) for s in m.get("media_slots", [])],
            "music_offsets": list(m.get("music_offsets", [])),
            "media_cycle": float(m.get("media_cycle", 0)),
            "music_span": float(m.get("music_span", 0)),
            "fade": float(m.get("fade", 0)),
            "pause_fade": float(m.get("pause_fade", 0)),
        },
    }
    html = env.get_template(template).render(preview=preview, **ctx)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")
    return out_path


# ----------------------------------------------------------------------------- playwright

LAUNCH_ARGS = ["--allow-file-access-from-files", "--force-color-profile=srgb", "--font-render-hinting=none"]


def _launch(p):
    """Playwright's own Chromium first; fall back to an installed Chrome (or $KIOSK_CHROME)."""
    exe = os.environ.get("KIOSK_CHROME") or None
    if exe:
        return p.chromium.launch(executable_path=exe, args=LAUNCH_ARGS)
    try:
        return p.chromium.launch(args=LAUNCH_ARGS)
    except Exception:
        for found in (shutil.which("google-chrome"), shutil.which("chromium"), shutil.which("chromium-browser")):
            if found:
                return p.chromium.launch(executable_path=found, args=LAUNCH_ARGS)
        raise


def _open_page(p, html_url: str, scale: float):
    browser = _launch(p)
    ctx = browser.new_context(viewport={"width": DESIGN_W, "height": DESIGN_H}, device_scale_factor=scale)
    page = ctx.new_page()
    page.goto(html_url)
    page.wait_for_load_state("load")
    page.evaluate("document.fonts.ready.then(() => true)")
    page.wait_for_function("window.kiosk && window.kiosk.ready")
    return browser, page


def probe(html_url: str, times: list, dedupe: bool):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser, page = _open_page(p, html_url, 1)
        rect = page.evaluate("() => window.kiosk.slotRect()")
        sigs = page.evaluate("ts => window.kiosk.signatures(ts)", times) if dedupe else [str(i) for i in range(len(times))]
        browser.close()
    return rect, sigs


def probe_sections(html_url: str, d: dict, fps, n_frames: int, dedupe: bool, warnings: list):
    """Read the layout from the page itself: every dynamic [data-section], its box and its
    carousels. Nothing about the layout is hard-coded here, so editing MOCKUP.html (moving,
    resizing, adding panels) never breaks the generating sequence."""
    from playwright.sync_api import sync_playwright
    fps_f = float(fps)
    m = d.get("music", {})
    with sync_playwright() as p:
        browser, page = _open_page(p, html_url, 1)
        rect = page.evaluate("() => window.kiosk.slotRect()")
        infos = page.evaluate("() => window.kiosk.sections()")
        sections = []
        for info in infos:
            if not info["dynamic"]:
                continue
            periods = []
            for g in info["groups"]:
                c = d["carousels"].get(g)
                if c and c["count"] > 1:
                    periods.append(max(1, int(round(carousel_cycle(c) * fps_f))))
            if info["music"] and m.get("active") and m.get("show_title"):
                periods.append(n_frames)       # music clock pauses around videos: use the whole loop
            if not periods:
                continue
            nf = lcm_int(periods)
            if nf > n_frames:
                warnings.append(f"section '{info['name']}' cycle is longer than the loop; it is cut at the seam")
                nf = n_frames
            elif n_frames % nf:
                warnings.append(f"section '{info['name']}' ({nf / fps_f:g}s) does not divide the loop; "
                                "it jumps at the seam")
            times = [k / fps_f for k in range(nf)]
            sigs = (page.evaluate("([n, ts]) => window.kiosk.sectionSignatures(n, ts)", [info["name"], times])
                    if dedupe else [str(k) for k in range(nf)])
            sections.append({**info, "frames": nf, "times": times, "sigs": sigs})
        browser.close()
    return rect, sections


_PROGRESS = None


def _init_progress(counter) -> None:
    global _PROGRESS
    _PROGRESS = counter


def _worker(args):
    html_url, scale, jobs, out_dir = args
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser, page = _open_page(p, html_url, scale)
        for sid, t in jobs:
            page.evaluate("t => window.kiosk.setTime(t)", t)
            page.screenshot(path=str(Path(out_dir) / f"{sid:06d}.png"), omit_background=True, type="png")
            if _PROGRESS is not None:
                with _PROGRESS.get_lock():
                    _PROGRESS.value += 1
        browser.close()
    return len(jobs)


def render_unique(html_url: str, scale: float, jobs: list, out_dir: Path, workers: int):
    out_dir.mkdir(parents=True, exist_ok=True)
    workers = max(1, min(workers, len(jobs)))
    chunks = [jobs[i::workers] for i in range(workers)]
    run_pool(_worker, [(html_url, scale, ch, str(out_dir)) for ch in chunks if ch], len(jobs))


def _section_worker(args):
    """Screenshot section frames. Jobs: (section name or None for the base, t, out path, clip)."""
    html_url, scale, jobs = args
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser, page = _open_page(p, html_url, scale)
        current = ()
        for section, t, out, clip in jobs:
            if section != current:
                page.evaluate("n => window.kiosk.isolate(n)", section)
                current = section
            page.evaluate("t => window.kiosk.setTime(t)", t)
            extra = {"clip": clip} if clip else {}
            page.screenshot(path=out, omit_background=True, type="png", **extra)
            if _PROGRESS is not None:
                with _PROGRESS.get_lock():
                    _PROGRESS.value += 1
        browser.close()
    return len(jobs)


def run_pool(worker, args: list, total: int):
    counter = Value("i", 0)
    bar = ProgressBar("rendering", total)
    stop = threading.Event()

    def monitor():
        while not stop.wait(0.15):
            bar.draw(counter.value)

    t0 = time.time()
    if len(args) == 1:
        _init_progress(counter)
        bar.draw(0)
        worker(args[0])
        bar.draw(counter.value)
    else:
        watcher = threading.Thread(target=monitor, daemon=True)
        watcher.start()
        try:
            with ProcessPoolExecutor(
                max_workers=len(args), initializer=_init_progress, initargs=(counter,)
            ) as ex:
                futures = [ex.submit(worker, a) for a in args]
                for future in as_completed(futures):
                    future.result()  # surface worker errors
        finally:
            stop.set()
            watcher.join(timeout=1)
            bar.draw(counter.value)
    bar.finish()
    print(f"    rendered {total} unique frame(s) in {time.time() - t0:.1f}s")


# ----------------------------------------------------------------------------- ffmpeg

def even(n: int) -> int:
    return n - (n % 2)


def ffmpeg_encoders() -> set:
    try:
        result = subprocess.run(
            ["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True
        )
        return {
            parts[1]
            for line in result.stdout.splitlines()
            if len((parts := line.split())) >= 2
        }
    except Exception:
        return set()


def nvidia_gpu() -> bool:
    if shutil.which("nvidia-smi"):
        result = subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True)
        if result.returncode == 0 and "GPU" in result.stdout:
            return True
    return Path("/dev/nvidia0").exists()


def choose_video_encoder(o: dict) -> tuple[str, bool]:
    """Prefer NVENC when a GPU and the codec are available; else fall back cleanly."""
    want_h265 = o.get("codec", "h264") == "h265"
    if o.get("gpu", True) and nvidia_gpu():
        name = "hevc_nvenc" if want_h265 else "h264_nvenc"
        if name in ffmpeg_encoders():
            return name, True
    return ("libx265" if want_h265 else "libx264"), False


def media_fit_filter(w: int, h: int, fit: str) -> str:
    if fit == "contain":
        return (f"scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos,"
                f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black")
    return f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}"


def encode(d: dict, seq_dir: Path, W: int, H: int, fps, n_frames: int, rect: dict,
           out_path: Path, still: bool, t: float = 0.0, layers: list | None = None):
    """Composite media/music under the transparent overlay layer(s), then encode.

    `layers` (sections pipeline): [{path, x, y}] stacked in order; each is looped
    (`-loop 1`) so a short section clip repeats for the whole loop. Without it the
    single full-frame sequence in `seq_dir` is used (full pipeline / stills).
    """
    o = d["output"]
    fps_f = float(fps)
    s = W / DESIGN_W
    bleed = 2
    x0 = max(0, int(math.floor(rect["x"] * s)) - bleed)
    y0 = max(0, int(math.floor(rect["y"] * s)) - bleed)
    x1 = min(W, int(math.ceil((rect["x"] + rect["w"]) * s)) + bleed)
    y1 = min(H, int(math.ceil((rect["y"] + rect["h"]) * s)) + bleed)
    w, h = even(x1 - x0), even(y1 - y0)

    media = [it for it in d["media"] if it["type"] in ("video", "image") and it.get("_path")]
    music_cfg = d.get("music", {})
    music_items = list(d.get("_music_items", [])) if music_cfg.get("active") else []
    has_video = any(it["type"] == "video" for it in media)
    video_audio = bool(has_video and any(it["audio"] for it in media if it["type"] == "video"))
    music_span = float(music_cfg.get("music_span", 0.0))
    # With video slots the music clock only runs over image time. If there is no
    # image time, the tracks stay paused and the video soundtrack is the only audio.
    music_audio = bool(music_items) and (not has_video or music_span > 0)
    fade = float(d.get("media_fade", 0.0))
    effect = d.get("media_transition", "fade") or "fade"
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-progress", "pipe:1"]
    for it in media:
        if it["type"] == "video":
            cmd += ["-stream_loop", "-1", "-i", str(it["_path"])]
        else:
            cmd += ["-loop", "1", "-framerate", str(fps_f), "-i", str(it["_path"])]
    music_start = len(media)
    for it in music_items:
        cmd += ["-stream_loop", "-1", "-i", str(it["_path"])]
    layer_start = music_start + len(music_items)
    if layers is None:
        layers = [{"path": seq_dir / "%06d.png", "x": 0, "y": 0, "shortest": True}]
    for layer in layers:
        if not layer.get("shortest"):
            cmd += ["-loop", "1"]
        cmd += ["-framerate", str(fps_f), "-i", str(layer["path"])]
    lavfi_start = layer_start + len(layers)

    chains = []
    repeats = min(200, max(1, math.ceil((n_frames / fps_f) / d["media_cycle"] - 1e-9))) if media else 0
    cumulative, acc = [], 0.0
    for it in media:
        acc += it["dwell"]
        cumulative.append(acc)

    cycle_labels = []
    for rep in range(repeats):
        segments = []
        for idx, it in enumerate(media):
            label = f"m{rep}_{idx}"
            chains.append(
                f"[{idx}:v]trim=duration={it['dwell'] + fade:.6f},setpts=PTS-STARTPTS,fps={fps_f},"
                f"{media_fit_filter(w, h, it['fit'])},setsar=1,format=yuv420p[{label}]"
            )
            segments.append(label)

        if fade > 0 and len(media) > 1:
            # Each transition *ends* on a dwell boundary. The extra segment at the end
            # is the first item again, so the last fade lands exactly on the loop point.
            wrap = f"w{rep}"
            chains.append(
                f"[0:v]trim=duration={fade:.6f},setpts=PTS-STARTPTS,fps={fps_f},"
                f"{media_fit_filter(w, h, media[0]['fit'])},setsar=1,format=yuv420p[{wrap}]"
            )
            segments.append(wrap)
            current = segments[0]
            for step in range(1, len(segments)):
                offset = max(0.0, cumulative[step - 1] - fade)
                out = f"x{rep}_{step}"
                chains.append(f"[{current}][{segments[step]}]xfade=transition={effect}:"
                              f"duration={fade:.6f}:offset={offset:.6f}[{out}]")
                current = out
            cycle_labels.append(current)
        else:
            cycle = f"c{rep}"
            chains.append("".join(f"[{s}]" for s in segments)
                          + f"concat=n={len(segments)}:v=1:a=0[{cycle}]")
            cycle_labels.append(cycle)

    if media:
        if len(cycle_labels) > 1:
            chains.append("".join(f"[{c}]" for c in cycle_labels)
                          + f"concat=n={len(cycle_labels)}:v=1:a=0[t]")
            track = "t"
        else:
            track = cycle_labels[0]
        if still:
            local = t % d["media_cycle"]
            chains.append(f"[{track}]trim=start={local:.6f}:duration={1 / fps_f:.6f},"
                          f"setpts=PTS-STARTPTS[track_cut]")
            track = "track_cut"
        chains.append(f"color=c=black:s={W}x{H}:r={fps_f}[bg]")
        chains.append(f"[bg][{track}]overlay={x0}:{y0}[b1]")
        under = "b1"
    else:
        chains.append(f"color=c=black:s={W}x{H}:r={fps_f}[bg]")
        under = "bg"
    for li, layer in enumerate(layers):
        out = "o" if li == len(layers) - 1 else f"l{li}"
        opts = ":shortest=1" if layer.get("shortest") else ""
        chains.append(f"[{under}][{layer_start + li}:v]overlay={layer['x']}:{layer['y']}:format=auto{opts}[{out}]")
        under = out

    audio_inputs = 0
    audio = (video_audio or music_audio) and not still

    def silent_source(duration: float) -> str:
        nonlocal audio_inputs, cmd
        cmd += ["-f", "lavfi", "-t", f"{duration:.6f}", "-i", "anullsrc=r=48000:cl=stereo"]
        src = f"[{lavfi_start + audio_inputs}:a]"
        audio_inputs += 1
        return src

    combined = audio and has_video and music_audio
    if combined:
        # Mixed playlist: video slots use their own audio while the music clock is
        # paused; image slots trim from the music position they inherit, so the next
        # image slot resumes from exactly where the music stopped. A short fade at
        # each video boundary makes it sound like a pause instead of a hard cut.
        cycle = float(music_cfg["cycle"])
        offsets = list(music_cfg.get("music_offsets", []))
        while len(offsets) < len(media):
            offsets.append(0.0)
        fade_audio = fade > 0 and len(media) > 1
        pause_fade = float(music_cfg.get("pause_fade", 0.0))
        smooth = pause_fade > 0
        seg_durs = [(it["dwell"] if (fade_audio and idx == 0) else it["dwell"] + fade)
                    for idx, it in enumerate(media)]

        image_plan = []                      # (music-clock start, duration)
        for rep in range(repeats):
            for idx, it in enumerate(media):
                if it["type"] == "image":
                    image_plan.append((rep * music_span + offsets[idx], seg_durs[idx]))
            if fade_audio and media[0]["type"] == "image":
                image_plan.append((rep * music_span + music_span, fade))
        needed = repeats * music_span + max([dur for _, dur in image_plan], default=0.0)
        music_repeats = min(200, max(1, math.ceil(needed / cycle - 1e-9))) if cycle > 0 else 1

        mpads = {}
        for idx in range(len(music_items)):
            src = f"[{music_start + idx}:a]"
            if music_repeats <= 1:
                mpads[idx] = [src]
            else:
                labels = [f"cms{idx}_{k}" for k in range(music_repeats)]
                chains.append(f"{src}asplit={music_repeats}" + "".join(f"[{l}]" for l in labels))
                mpads[idx] = [f"[{l}]" for l in labels]
        for rep in range(music_repeats):
            segments = []
            for idx, it in enumerate(music_items):
                label = f"cu{rep}_{idx}"
                chains.append(
                    f"{mpads[idx][rep]}atrim=duration={it['dwell']:.6f},asetpts=PTS-STARTPTS,"
                    f"aformat=sample_rates=48000:channel_layouts=stereo[{label}]"
                )
                segments.append(label)
            chains.append("".join(f"[{s}]" for s in segments)
                          + f"concat=n={len(segments):d}:v=0:a=1[cu{rep}]")
        if music_repeats > 1:
            chains.append("".join(f"[cu{r}]" for r in range(music_repeats))
                          + f"concat=n={music_repeats}:v=0:a=1[music_full]")
        else:
            chains.append("[cu0]anull[music_full]")
        if len(image_plan) == 1:
            music_pads = ["[music_full]"]
        else:
            labels = [f"cmp{k}" for k in range(len(image_plan))]
            chains.append(f"[music_full]asplit={len(image_plan)}"
                          + "".join(f"[{l}]" for l in labels))
            music_pads = [f"[{l}]" for l in labels]
        music_next = 0

        wrap_video = fade_audio and media[0]["type"] == "video"
        video_pads = {}
        for idx, it in enumerate(media):
            if it["type"] != "video" or not it["audio"] or not it.get("_has_audio", True):
                continue
            count = repeats * (2 if wrap_video and idx == 0 else 1)
            if count <= 1:
                video_pads[idx] = [f"[{idx}:a]"]
            else:
                labels = [f"cva{idx}_{k}" for k in range(count)]
                chains.append(f"[{idx}:a]asplit={count}" + "".join(f"[{l}]" for l in labels))
                video_pads[idx] = [f"[{l}]" for l in labels]
        video_next = {idx: 0 for idx in video_pads}

        def video_source(index: int, duration: float) -> str:
            if index in video_pads:
                pad = video_pads[index][video_next[index]]
                video_next[index] += 1
                return pad
            return silent_source(duration)

        def music_source(start: float, duration: float) -> str:
            nonlocal music_next
            pad = music_pads[music_next]
            music_next += 1
            return (f"{pad}atrim=start={max(0.0, start):.6f}:duration={duration:.6f},"
                    f"asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo")

        def prev_type(index: int) -> str:
            return media[index - 1]["type"] if index > 0 else media[-1]["type"]

        def next_type(index: int) -> str:
            return media[index + 1]["type"] if index + 1 < len(media) else media[0]["type"]

        def fade_in_at(start: float, duration: float) -> str:
            """Silent until `start`, then a linear ramp to full volume."""
            end = start + duration
            expr = (f"if(lt(t,{start:.6f}),0,"
                    f"if(lt(t,{end:.6f}),(t-{start:.6f})/{duration:.6f},1))")
            return f",volume=volume='{expr}':eval=frame"

        def add_pause_fades(filt: str, index: int, it: dict) -> str:
            if not smooth:
                return filt
            start = 0.0 if index == 0 else fade
            end = start + it["dwell"]
            if prev_type(index) != it["type"]:
                filt += fade_in_at(start, pause_fade)
            if next_type(index) != it["type"]:
                filt += f",afade=t=out:st={max(0.0, end - pause_fade):.6f}:d={pause_fade:.6f}"
            return filt

        for rep in range(repeats):
            audio_segments = []
            for idx, it in enumerate(media):
                seg_dur = seg_durs[idx]
                if it["type"] == "image":
                    src = music_source(rep * music_span + offsets[idx], seg_dur)
                    filt = ",anull"          # music_source already applied aformat
                else:
                    src = video_source(idx, seg_dur)
                    filt = (f"atrim=duration={seg_dur:.6f},asetpts=PTS-STARTPTS,"
                            f"aformat=sample_rates=48000:channel_layouts=stereo")
                if fade_audio:
                    if idx == 0:
                        if not smooth or prev_type(idx) == it["type"]:
                            filt += f",afade=t=out:st={max(0.0, it['dwell'] - fade):.6f}:d={fade:.6f}"
                    else:
                        if not smooth or prev_type(idx) == it["type"]:
                            filt += f",afade=t=in:st=0:d={fade:.6f}"
                        if idx == len(media) - 1 and (not smooth or next_type(idx) == it["type"]):
                            filt += f",afade=t=out:st={it['dwell']:.6f}:d={fade:.6f}"
                filt = add_pause_fades(filt, idx, it)
                if fade_audio:
                    delay = 0.0 if idx == 0 else cumulative[idx - 1] - fade
                    if delay > 0:
                        filt += f",adelay={int(round(delay * 1000))}:all=1"
                label = f"ca{rep}_{idx}"
                chains.append(f"{src}{filt}[{label}]")
                audio_segments.append(label)

            if fade_audio:
                wrap_delay = d["media_cycle"] - fade
                first = media[0]
                wrap_same = not smooth or prev_type(0) == first["type"]
                if first["type"] == "image":
                    wrap_src = music_source(rep * music_span + music_span, fade)
                    if wrap_same:
                        wrap_filt = f"afade=t=in:st=0:d={fade:.6f}"
                    else:
                        wrap_filt = "volume=0"
                else:
                    wrap_src = video_source(0, fade)
                    wrap_filt = (f"atrim=duration={fade:.6f},asetpts=PTS-STARTPTS,"
                                 f"aformat=sample_rates=48000:channel_layouts=stereo")
                    wrap_filt += (f",afade=t=in:st=0:d={fade:.6f}" if wrap_same else ",volume=0")
                wrap_filt += f",adelay={int(round(wrap_delay * 1000))}:all=1"
                chains.append(f"{wrap_src}{wrap_filt}[ca{rep}_w]")
                audio_segments.append(f"ca{rep}_w")
                chains.append("".join(f"[{s}]" for s in audio_segments)
                              + f"amix=inputs={len(audio_segments)}:duration=longest:normalize=0[ca{rep}]")
            else:
                chains.append("".join(f"[{s}]" for s in audio_segments)
                              + f"concat=n={len(audio_segments)}:v=0:a=1[ca{rep}]")

        if repeats > 1:
            chains.append("".join(f"[ca{r}]" for r in range(repeats))
                          + f"concat=n={repeats}:v=0:a=1[a]")
        else:
            chains.append("[ca0]anull[a]")

    elif audio and video_audio:
        # Video only (no audible music): video items own the soundtrack and image
        # slots get generated silence so the timeline keeps its shape.
        fade_audio = fade > 0 and len(media) > 1
        video_pads = {}
        for idx, it in enumerate(media):
            if it["type"] != "video" or not it["audio"] or not it.get("_has_audio", True):
                continue
            count = repeats * (2 if fade_audio and idx == 0 else 1)
            if count <= 1:
                video_pads[idx] = [f"[{idx}:a]"]
            else:
                labels = [f"va{idx}_{k}" for k in range(count)]
                chains.append(f"[{idx}:a]asplit={count}" + "".join(f"[{lbl}]" for lbl in labels))
                video_pads[idx] = [f"[{lbl}]" for lbl in labels]
        video_next = {idx: 0 for idx in video_pads}

        def video_audio_source(index: int, duration: float) -> str:
            if index in video_pads:
                pad = video_pads[index][video_next[index]]
                video_next[index] += 1
                return pad
            return silent_source(duration)

        for rep in range(repeats):
            audio_segments = []
            for idx, it in enumerate(media):
                seg_dur = it["dwell"] if (fade_audio and idx == 0) else it["dwell"] + fade
                src = video_audio_source(idx, seg_dur)
                filt = (f"atrim=duration={seg_dur:.6f},asetpts=PTS-STARTPTS,"
                        f"aformat=sample_rates=48000:channel_layouts=stereo")
                if fade_audio:
                    if idx == 0:
                        filt += f",afade=t=out:st={max(0.0, it['dwell'] - fade):.6f}:d={fade:.6f}"
                    else:
                        filt += f",afade=t=in:st=0:d={fade:.6f}"
                        if idx == len(media) - 1:
                            filt += f",afade=t=out:st={it['dwell']:.6f}:d={fade:.6f}"
                    delay = 0.0 if idx == 0 else cumulative[idx - 1] - fade
                    if delay > 0:
                        filt += f",adelay={int(round(delay * 1000))}:all=1"
                label = f"a{rep}_{idx}"
                chains.append(f"{src}{filt}[{label}]")
                audio_segments.append(label)

            if fade_audio:
                wrap_delay = d["media_cycle"] - fade
                wrap_src = video_audio_source(0, fade)
                chains.append(
                    f"{wrap_src}atrim=duration={fade:.6f},asetpts=PTS-STARTPTS,"
                    f"aformat=sample_rates=48000:channel_layouts=stereo,"
                    f"afade=t=in:st=0:d={fade:.6f},adelay={int(round(wrap_delay * 1000))}:all=1"
                    f"[a{rep}_w]"
                )
                audio_segments.append(f"a{rep}_w")
                chains.append("".join(f"[{s}]" for s in audio_segments)
                              + f"amix=inputs={len(audio_segments)}:duration=longest:normalize=0[a{rep}]")
            else:
                chains.append("".join(f"[{s}]" for s in audio_segments)
                              + f"concat=n={len(audio_segments)}:v=0:a=1[a{rep}]")

        if repeats > 1:
            chains.append("".join(f"[a{r}]" for r in range(repeats))
                          + f"concat=n={repeats}:v=0:a=1[a]")
        else:
            chains.append("[a0]anull[a]")

    elif audio and music_audio:
        # No video: cycle the music tracks to cover the whole loop. Each track owns
        # one fixed slot; the title card in the overlay is driven by the same dwells.
        cycle = float(d["music"]["cycle"])
        music_repeats = min(200, max(1, math.ceil((n_frames / fps_f) / cycle - 1e-9)))
        pads = {}
        for idx in range(len(music_items)):
            src = f"[{music_start + idx}:a]"
            if music_repeats <= 1:
                pads[idx] = [src]
            else:
                labels = [f"ms{idx}_{k}" for k in range(music_repeats)]
                chains.append(f"{src}asplit={music_repeats}" + "".join(f"[{lbl}]" for lbl in labels))
                pads[idx] = [f"[{lbl}]" for lbl in labels]

        for rep in range(music_repeats):
            segments = []
            for idx, it in enumerate(music_items):
                label = f"u{rep}_{idx}"
                chains.append(
                    f"{pads[idx][rep]}atrim=duration={it['dwell']:.6f},asetpts=PTS-STARTPTS,"
                    f"aformat=sample_rates=48000:channel_layouts=stereo[{label}]"
                )
                segments.append(label)
            chains.append("".join(f"[{s}]" for s in segments)
                          + f"concat=n={len(segments)}:v=0:a=1[u{rep}]")
        if music_repeats > 1:
            chains.append("".join(f"[u{r}]" for r in range(music_repeats))
                          + f"concat=n={music_repeats}:v=0:a=1[a]")
        else:
            chains.append("[u0]anull[a]")

    if still:
        chains.append("[o]format=rgb24[out]")
    else:
        chains.append("[o]scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[out]")
    cmd += ["-filter_complex", ";".join(chains), "-map", "[out]"]
    if audio:
        cmd += ["-map", "[a]", "-c:a", "aac", "-b:a", "192k", "-t", f"{n_frames / fps_f:.6f}"]
    cmd += ["-frames:v", str(1 if still else n_frames)]

    if not still:
        encoder, using_gpu = choose_video_encoder(o)
        print(f"    encoder: {encoder} ({'GPU' if using_gpu else 'CPU fallback'})", flush=True)
        if using_gpu:
            nv_preset = {"fast": "p3", "medium": "p4", "slow": "p5"}.get(o.get("preset", "medium"), "p4")
            cmd += ["-c:v", encoder, "-preset", nv_preset, "-cq", str(o["crf"]), "-b:v", "0"]
            if o.get("codec", "h264") == "h265":
                cmd += ["-tag:v", "hvc1"]
        elif o.get("codec", "h264") == "h265":
            cmd += ["-c:v", "libx265", "-preset", o["preset"], "-crf", str(o["crf"]), "-tag:v", "hvc1",
                    "-x265-params", "log-level=error"]
        else:
            cmd += ["-c:v", "libx264", "-preset", o["preset"], "-crf", str(o["crf"]), "-profile:v", "high"]
        cmd += ["-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709",
                "-color_trc", "bt709", "-color_range", "tv", "-r", str(fps), "-movflags", "+faststart"]
        if not audio:
            cmd += ["-an"]
    cmd += [str(out_path)]

    bar = ProgressBar("encoding", 1 if still else n_frames)
    bar.draw(0)
    process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    for line in process.stdout:
        if line.startswith("frame="):
            try:
                bar.draw(int(line.split("=", 1)[1].strip()))
            except ValueError:
                pass
    errors = process.stderr.read()
    return_code = process.wait()
    bar.finish()
    if return_code != 0:
        raise RuntimeError("ffmpeg failed:\n" + errors.strip()[-4000:])


# ----------------------------------------------------------------------------- build

def link_or_copy(src: Path, dst: Path):
    try:
        os.link(src, dst)
    except OSError:
        shutil.copyfile(src, dst)


def build_one(name: str, size, d: dict, html_path: Path, args, duration: float, fps, rect1, sigs, times):
    W, H = int(size[0]), int(size[1])
    if W * DESIGN_H != H * DESIGN_W:
        print(f"  ! {name}: {W}x{H} is not 16:9 — the layout will not fill the frame")
    scale = W / DESIGN_W
    work = ROOT / "build" / f"tmp_{name}"
    if work.exists():
        shutil.rmtree(work)
    uniq, seq = work / "unique", work / "seq"
    seq.mkdir(parents=True)

    ids, jobs, frame_ids = {}, [], []
    for t, sg in zip(times, sigs):
        if sg not in ids:
            ids[sg] = len(ids)
            jobs.append((ids[sg], t))
        frame_ids.append(ids[sg])
    print(f"[{name}] {W}x{H} @ {fps}fps, {len(frame_ids)} frames, {len(jobs)} unique states")

    render_unique(html_path.resolve().as_uri(), scale, jobs, uniq, args.workers)
    for k, sid in enumerate(frame_ids, start=1):
        link_or_copy(uniq / f"{sid:06d}.png", seq / f"{k:06d}.png")

    out_dir = d["_base"] / d["output"]["dir"]
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{d['output']['basename']}_{name}.mp4"
    print(f"    encoding {out.name} ...")
    t0 = time.time()
    encode(d, seq, W, H, fps, len(frame_ids), rect1, out, still=False)
    print(f"    done in {time.time() - t0:.1f}s -> {out}  ({out.stat().st_size / 1e6:.1f} MB)")
    if not args.keep_temp:
        shutil.rmtree(work, ignore_errors=True)


def build_sections(name: str, size, d: dict, html_path: Path, args, fps, n_frames: int, rect1, sections):
    """Sections pipeline: one static base PNG + one short looping clip per moving section."""
    W, H = int(size[0]), int(size[1])
    if W * DESIGN_H != H * DESIGN_W:
        print(f"  ! {name}: {W}x{H} is not 16:9 — the layout will not fill the frame")
    scale = W / DESIGN_W
    work = ROOT / "build" / f"tmp_{name}"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    base = work / "base.png"
    jobs = [(None, 0.0, str(base), None)]
    layers = [{"path": base, "x": 0, "y": 0}]
    seqs = []
    print(f"[{name}] {W}x{H} @ {fps}fps, {n_frames} frames, base + {len(sections)} moving section(s)")
    for sec in sections:
        r = sec["rect"]
        # Snap to even device pixels: yuv420 overlay positions are rounded to even values.
        x0 = int(math.floor(r["x"] * scale)) & ~1
        y0 = int(math.floor(r["y"] * scale)) & ~1
        x1 = min(W, int(math.ceil((r["x"] + r["w"]) * scale)))
        y1 = min(H, int(math.ceil((r["y"] + r["h"]) * scale)))
        clip = {"x": x0 / scale, "y": y0 / scale, "width": (x1 - x0) / scale, "height": (y1 - y0) / scale}
        uniq, seq = work / sec["name"] / "unique", work / sec["name"] / "seq"
        uniq.mkdir(parents=True)
        seq.mkdir(parents=True)
        ids, frame_ids = {}, []
        for t, sg in zip(sec["times"], sec["sigs"]):
            if sg not in ids:
                ids[sg] = len(ids)
                jobs.append((sec["name"], t, str(uniq / f"{ids[sg]:06d}.png"), clip))
            frame_ids.append(ids[sg])
        seqs.append((uniq, seq, frame_ids))
        layers.append({"path": seq / "%06d.png", "x": x0, "y": y0})
        print(f"    {sec['name']:13s} {x1 - x0}x{y1 - y0} at ({x0},{y0}), {sec['frames']} frames "
              f"({sec['frames'] / float(fps):g}s cycle), {len(ids)} unique")

    workers = max(1, min(args.workers, len(jobs)))
    chunks = [jobs[i::workers] for i in range(workers)]
    run_pool(_section_worker, [(html_path.resolve().as_uri(), scale, ch) for ch in chunks if ch], len(jobs))
    for uniq, seq, frame_ids in seqs:
        for k, sid in enumerate(frame_ids, start=1):
            link_or_copy(uniq / f"{sid:06d}.png", seq / f"{k:06d}.png")

    out_dir = d["_base"] / d["output"]["dir"]
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{d['output']['basename']}_{name}.mp4"
    print(f"    encoding {out.name} ...")
    t0 = time.time()
    encode(d, work, W, H, fps, n_frames, rect1, out, still=False, layers=layers)
    print(f"    done in {time.time() - t0:.1f}s -> {out}  ({out.stat().st_size / 1e6:.1f} MB)")
    if not args.keep_temp:
        shutil.rmtree(work, ignore_errors=True)


def build_still(name: str, size, d: dict, html_path: Path, t: float, workers: int, rect1, fps):
    W, H = int(size[0]), int(size[1])
    work = ROOT / "build" / f"still_{name}"
    if work.exists():
        shutil.rmtree(work)
    (work / "seq").mkdir(parents=True)
    render_unique(html_path.resolve().as_uri(), W / DESIGN_W, [(0, t)], work / "unique", 1)
    link_or_copy(work / "unique" / "000000.png", work / "seq" / "000001.png")
    out_dir = d["_base"] / d["output"]["dir"]
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"still_{name}.png"
    encode(d, work / "seq", W, H, fps, 1, rect1, out, still=True, t=t)
    shutil.rmtree(work, ignore_errors=True)
    print(f"[{name}] still at t={t:g}s -> {out}")


def main():
    ap = argparse.ArgumentParser(description="Generate the kiosk loop video(s) from data.json + MOCKUP.html")
    ap.add_argument("--data", default=str(ROOT / "data.json"))
    ap.add_argument("--template", default="MOCKUP.html")
    ap.add_argument("--res", action="append", help="resolution name from data.json (repeatable), e.g. 4k")
    ap.add_argument("--duration", type=float, help="override output.duration_seconds")
    ap.add_argument("--cycles", type=int, help="playlist cycles; duration = cycles × media cycle")
    ap.add_argument("--fade", type=float, help="override main_video.fade in seconds")
    ap.add_argument("--fps", type=float, help="override output.fps")
    ap.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 2))
    ap.add_argument("--check", action="store_true", help="validate and print loop report only")
    ap.add_argument("--preview", action="store_true", help="write build/preview.html and open it")
    ap.add_argument("--still", type=float, metavar="T", help="render a PNG still at time T seconds")
    ap.add_argument("--no-dedupe", action="store_true", help="screenshot every frame (slow)")
    ap.add_argument("--no-gpu", action="store_true", help="disable GPU encoding even if a GPU is available")
    ap.add_argument("--keep-temp", action="store_true")
    ap.add_argument("--pipeline", choices=PIPELINES,
                    help="sections (default): render each moving section once and composite; "
                         "full: legacy whole-frame render")
    ap.add_argument("--sync", choices=SECTION_SYNCS,
                    help="sections pipeline loop rule: fit (default), lcm or longest")
    args = ap.parse_args()

    warnings: list = []
    d = load_data(Path(args.data).resolve(), warnings)
    o = d["output"]
    if args.no_gpu:
        o["gpu"] = False
    if args.fade is not None:
        d["main_video"]["fade"] = args.fade
    pipeline = args.pipeline or str(o.get("pipeline", "sections"))
    if pipeline not in PIPELINES:
        warnings.append(f"output.pipeline '{pipeline}' is unknown; using sections")
        pipeline = "sections"
    sync = args.sync or str(o.get("section_sync", "fit"))
    if sync not in SECTION_SYNCS:
        warnings.append(f"output.section_sync '{sync}' is unknown; using fit")
        sync = "fit"
    d["_pipeline"] = pipeline

    cycles = args.cycles if args.cycles is not None else d["main_video"].get("cycles", 0)
    try:
        cycles = int(cycles)
    except (TypeError, ValueError):
        warnings.append(f"invalid main_video.cycles ({cycles!r}); using duration_seconds instead")
        cycles = 0
    if cycles < 0:
        warnings.append("main_video.cycles cannot be negative; using duration_seconds instead")
        cycles = 0
    if cycles > 0 and args.duration is not None:
        warnings.append("--duration is ignored when cycles is set")

    duration_hint = args.duration if args.duration is not None else float(o["duration_seconds"])
    fps = args.fps if args.fps is not None else o["fps"]
    if isinstance(fps, float) and fps == int(fps):
        fps = int(fps)
    duration = finalize_media(d, duration_hint, fps, warnings, cycles=cycles,
                              check_duration=pipeline == "full")
    finalize_music(d, fps, warnings)
    print(f"Pipeline: {pipeline}")
    if pipeline == "sections":
        explicit = duration if cycles > 0 else args.duration
        had_fill = any(it.get("_fill") for it in d["media"])
        duration, plan_lines = plan_sections(d, fps, sync, explicit, warnings)
        if had_fill:
            finalize_music(d, fps, [])     # media slot length changed; refresh the music clock
        print("\n".join(plan_lines))

    lines, loop_warns = loop_report(d, duration, fps)
    warnings += loop_warns
    print(f"Loop: {duration:g}s @ {fps}fps")
    print("\n".join(lines))

    res = o["resolutions"]
    wanted = args.res or list(res.keys())
    for r in wanted:
        if r not in res:
            sys.exit(f"unknown resolution '{r}'. Available: {', '.join(res)}")

    html_path = render_html(d, False, args.template, ROOT / "build" / "page.html", duration, fps)

    if args.preview:
        pv = render_html(d, True, args.template, ROOT / "build" / "preview.html", duration, fps)
        print(f"Preview written: {pv}")
        webbrowser.open(pv.resolve().as_uri())

    for w in warnings:
        print(f"WARNING: {w}")
    if args.check or args.preview:
        return

    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg not found on PATH. Install ffmpeg first.")
    try:
        import playwright  # noqa: F401
    except ImportError:
        sys.exit("Playwright missing: pip install -r requirements.txt && playwright install chromium")

    n_frames = int(round(duration * float(fps)))
    if pipeline == "sections" and args.still is None:
        warns: list = []
        try:
            rect1, sections = probe_sections(html_path.resolve().as_uri(), d, fps, n_frames,
                                             not args.no_dedupe, warns)
        except Exception as e:
            sys.exit(f"Could not probe the page sections in Chromium: {e}\n"
                     "If Chromium is missing run: playwright install chromium")
        for w in warns:
            print(f"WARNING: {w}")
        t0 = time.time()
        for r in wanted:
            build_sections(r, res[r], d, html_path, args, fps, n_frames, rect1, sections)
        print(f"All done in {time.time() - t0:.1f}s")
        return

    times = [k / float(fps) for k in range(n_frames)]
    try:
        rect1, sigs = probe(html_path.resolve().as_uri(), times, not args.no_dedupe)
    except Exception as e:
        sys.exit(f"Could not start Chromium: {e}\nRun: playwright install chromium")

    if args.still is not None:
        for r in wanted:
            build_still(r, res[r], d, html_path, args.still, args.workers, rect1, fps)
        return

    t0 = time.time()
    for r in wanted:
        build_one(r, res[r], d, html_path, args, duration, fps, rect1, sigs, times)
    print(f"All done in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
