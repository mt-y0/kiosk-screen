"""Serve the project locally and capture layout frames with headless Chromium."""

from __future__ import annotations

import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .data import Frame


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args: object) -> None:
        pass


class LocalServer:
    """Tiny static server so media/ and layout/ paths work exactly as in a browser."""

    def __init__(self, root: Path):
        handler = partial(_QuietHandler, directory=str(root))
        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)

    def __enter__(self) -> "LocalServer":
        self._thread.start()
        return self

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._httpd.server_port}/"

    def __exit__(self, *_exc: object) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
        self._thread.join(timeout=5)


class Renderer:
    """Drive window.KVG.render() / KVG.seek() and screenshot each frame."""

    def __init__(self, base_url: str, width: int, height: int):
        self.base_url = base_url.rstrip("/")
        self.width = width
        self.height = height
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None

    def __enter__(self) -> "Renderer":
        from playwright.sync_api import sync_playwright

        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(
            headless=True,
            args=["--force-color-profile=srgb", "--hide-scrollbars"],
        )
        self._context = self._browser.new_context(
            viewport={"width": self.width, "height": self.height},
            device_scale_factor=1,
            reduced_motion="no-preference",
        )
        self._context.add_init_script("window.__KVG_CLI__ = true;")
        self._page = self._context.new_page()
        self._page.goto(f"{self.base_url}/layout/index.html", wait_until="load")
        self._page.evaluate("() => document.fonts && document.fonts.ready")
        return self

    def render(self, frame: Frame, path: Path, image_format: str, quality: int) -> None:
        self._page.evaluate(
            """async (data) => {
              if (window.KVG && window.KVG.render) await window.KVG.render(data);
            }""",
            frame.data,
        )
        self._page.evaluate(
            """async ([progress, time, index]) => {
              if (window.KVG && window.KVG.seek) window.KVG.seek(progress, time, index);
              if (document.fonts && document.fonts.ready) await document.fonts.ready;
              await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
            }""",
            [frame.progress, frame.time, frame.scene_index],
        )

        kwargs: dict[str, object] = {
            "path": str(path),
            "type": "jpeg" if image_format == "jpg" else "png",
            "full_page": False,
        }
        if image_format == "jpg":
            kwargs["quality"] = quality
        self._page.screenshot(**kwargs)

    def __exit__(self, *_exc: object) -> None:
        if self._context:
            self._context.close()
        if self._browser:
            self._browser.close()
        if self._playwright:
            self._playwright.stop()
