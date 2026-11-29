#!/usr/bin/env python3
"""Kiosk video generator.

    python3 generator.py                 # build every resolution in data.json
    python3 generator.py --check         # validate data + loop report, no rendering
    python3 generator.py --preview       # live preview page (build/preview.html)
    python3 generator.py --still 12      # PNG still at t=12s
    python3 generator.py --res 4k        # only one resolution

See AGENT.md for the full documentation.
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
    },
    "branding": {
        "university_name": "University Name", "college_name": "College of Engineering",
        "department_name": "Department Name", "department_name_ar": "",
        "university_logo": "", "college_logo": "", "department_logo": "",
    },
    "date": {"mode": "auto", "weekday_format": "%A", "date_format": "%d %B %Y", "weekday": "", "text": ""},
    "main_video": {
        "path": "", "badge": "NOW PLAYING", "category": "", "title": "", "description": "",
        "fit": "cover", "audio": False,
    },
    "timetable": {"title": "Weekly Timetable", "subtitle": "", "dwell": 8, "transition": 0.6,
                  "effect": "slide", "offset": 0, "stages": []},
    "staff": {"title": "Faculty Members", "dwell": 8, "transition": 0.8, "effect": "fade",
              "offset": 0, "members": []},
    "announcements": {"title": "Announcements", "subtitle": "", "per_page": 5, "dwell": 15,
                      "transition": 0.6, "effect": "slide-up", "offset": 0, "entries": []},
    "quotes": {"title_ar": "مقولات العلماء", "subtitle": "Scientific Wisdom", "dwell": 10,
               "transition": 0.8, "effect": "fade", "offset": 0, "entries": []},
    "footer": {"website": "", "center_text": "", "email": "", "phone": ""},
}

TITLE_WORDS = {"dr", "prof", "professor", "mr", "mrs", "ms", "eng", "assoc", "asst", "assist"}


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
        "dwell": float(sec.get("dwell", 8)),
        "transition": float(sec.get("transition", 0.6)),
        "effect": str(sec.get("effect", "fade")),
        "offset": float(sec.get("offset", 0)),
        "ease": str(sec.get("ease", "inOut")),
        "count": count,
    }


def load_data(path: Path, warnings: list) -> dict:
    raw = json.loads(path.read_text(encoding="utf-8"))
    d = deep_merge(DEFAULTS, raw)
    if "resolutions" in raw.get("output", {}):          # replace, don't merge
        d["output"]["resolutions"] = raw["output"]["resolutions"]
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

    mv = d["main_video"]
    mv["_path"] = None
    mv["url"] = ""
    if mv.get("path"):
        p = resolve_path(base, mv["path"])
        if p.exists():
            mv["_path"], mv["url"] = p.resolve(), p.resolve().as_uri()
        else:
            warnings.append(f"main video not found: {p} (using placeholder)")
    if mv.get("fit") not in ("cover", "contain"):
        mv["fit"] = "cover"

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


def loop_report(d: dict, duration: float, fps) -> tuple[list, list]:
    lines, warns = [], []
    cycles = []
    for name, c in d["carousels"].items():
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
            lines.append(f"  {name:7s} empty")
    if cycles:
        L = lcm_frac(cycles)
        lines.append(f"  loop-safe durations: multiples of {float(L):g}s  ({float(L):g}, {float(2*L):g}, {float(3*L):g}, ...)")
    if abs(duration * float(fps) - round(duration * float(fps))) > 1e-6:
        warns.append(f"duration x fps ({duration * float(fps):g}) is not a whole number of frames")
    vp = d["main_video"].get("_path")
    if vp:
        vd = probe_duration(vp)
        if vd:
            ratio = duration / vd
            lines.append(f"  main video {vd:g}s  -> loops {ratio:g}x in {duration:g}s")
            if abs(ratio - round(ratio)) > 0.02 or round(ratio) < 1:
                warns.append(f"main video ({vd:g}s) does not fit the duration ({duration:g}s) a whole number of times: "
                             f"it will cut at the loop seam")
    return lines, warns


# ----------------------------------------------------------------------------- html

def render_html(d: dict, preview: bool, template: str, out_path: Path, duration: float, fps) -> Path:
    from jinja2 import Environment, FileSystemLoader, select_autoescape
    env = Environment(loader=FileSystemLoader(str(ROOT)), autoescape=select_autoescape(["html", "xml"]),
                      trim_blocks=True, lstrip_blocks=True)
    ctx = {k: v for k, v in d.items() if not k.startswith("_")}
    ctx["kiosk_cfg"] = {"preview": preview, "duration": duration, "fps": float(fps), "carousels": d["carousels"]}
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
    args = [(html_url, scale, ch, str(out_dir)) for ch in chunks if ch]

    counter = Value("i", 0)
    bar = ProgressBar("rendering", len(jobs))
    stop = threading.Event()

    def monitor():
        while not stop.wait(0.15):
            bar.draw(counter.value)

    t0 = time.time()
    if len(args) == 1:
        _init_progress(counter)
        bar.draw(0)
        _worker(args[0])
        bar.draw(counter.value)
    else:
        watcher = threading.Thread(target=monitor, daemon=True)
        watcher.start()
        try:
            with ProcessPoolExecutor(
                max_workers=len(args), initializer=_init_progress, initargs=(counter,)
            ) as ex:
                futures = [ex.submit(_worker, a) for a in args]
                for future in as_completed(futures):
                    future.result()  # surface worker errors
        finally:
            stop.set()
            watcher.join(timeout=1)
            bar.draw(counter.value)
    bar.finish()
    print(f"    rendered {len(jobs)} unique frame(s) in {time.time() - t0:.1f}s")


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


def encode(d: dict, seq_dir: Path, W: int, H: int, fps, n_frames: int, rect: dict, out_path: Path, still: bool):
    mv = d["main_video"]
    vpath = mv.get("_path")
    o = d["output"]
    s = W / DESIGN_W
    bleed = 2
    x0 = max(0, int(math.floor(rect["x"] * s)) - bleed)
    y0 = max(0, int(math.floor(rect["y"] * s)) - bleed)
    x1 = min(W, int(math.ceil((rect["x"] + rect["w"]) * s)) + bleed)
    y1 = min(H, int(math.ceil((rect["y"] + rect["h"]) * s)) + bleed)
    w, h = even(x1 - x0), even(y1 - y0)

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-progress", "pipe:1"]
    if vpath:
        cmd += ["-stream_loop", "-1", "-i", str(vpath)]
    cmd += ["-framerate", str(fps), "-i", str(seq_dir / "%06d.png")]
    ov = "[1:v]" if vpath else "[0:v]"

    chains = []
    if vpath:
        if mv.get("fit") == "contain":
            fit_f = (f"scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos,"
                     f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black")
        else:
            fit_f = f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}"
        chains.append(f"[0:v]fps={fps},{fit_f},setsar=1[v]")
        chains.append(f"color=c=black:s={W}x{H}:r={fps}[bg]")
        chains.append(f"[bg][v]overlay={x0}:{y0}[b1]")
        chains.append(f"[b1]{ov}overlay=0:0:format=auto:shortest=1[o]")
    else:
        chains.append(f"color=c=black:s={W}x{H}:r={fps}[bg]")
        chains.append(f"[bg]{ov}overlay=0:0:format=auto:shortest=1[o]")
    if still:
        chains.append("[o]format=rgb24[out]")
    else:
        chains.append("[o]scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[out]")
    cmd += ["-filter_complex", ";".join(chains), "-map", "[out]"]

    audio = bool(vpath and mv.get("audio") and not still)
    if audio:
        cmd += ["-map", "0:a?", "-c:a", "aac", "-b:a", "192k", "-t", f"{n_frames / float(fps):.6f}"]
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
    encode(d, work / "seq", W, H, fps, 1, rect1, out, still=True)
    shutil.rmtree(work, ignore_errors=True)
    print(f"[{name}] still at t={t:g}s -> {out}")


def main():
    ap = argparse.ArgumentParser(description="Generate the kiosk loop video(s) from data.json + MOCKUP.html")
    ap.add_argument("--data", default=str(ROOT / "data.json"))
    ap.add_argument("--template", default="MOCKUP.html")
    ap.add_argument("--res", action="append", help="resolution name from data.json (repeatable), e.g. 4k")
    ap.add_argument("--duration", type=float, help="override output.duration_seconds")
    ap.add_argument("--fps", type=float, help="override output.fps")
    ap.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 2))
    ap.add_argument("--check", action="store_true", help="validate and print loop report only")
    ap.add_argument("--preview", action="store_true", help="write build/preview.html and open it")
    ap.add_argument("--still", type=float, metavar="T", help="render a PNG still at time T seconds")
    ap.add_argument("--no-dedupe", action="store_true", help="screenshot every frame (slow)")
    ap.add_argument("--no-gpu", action="store_true", help="disable GPU encoding even if a GPU is available")
    ap.add_argument("--keep-temp", action="store_true")
    args = ap.parse_args()

    warnings: list = []
    d = load_data(Path(args.data).resolve(), warnings)
    o = d["output"]
    if args.no_gpu:
        o["gpu"] = False
    duration = args.duration if args.duration is not None else float(o["duration_seconds"])
    fps = args.fps if args.fps is not None else o["fps"]
    if isinstance(fps, float) and fps == int(fps):
        fps = int(fps)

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
