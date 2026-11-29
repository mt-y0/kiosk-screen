/*
 * Kiosk layout controller.
 *
 * The renderer calls:
 *   await KVG.render(sceneData)     once per scene (sceneData.media is a URL)
 *   KVG.seek(progress, time, i)     once per frame
 *
 * Anything with [data-field="key"] is filled from sceneData.key, and #hero
 * displays sceneData.media. Edit this file freely as long as those two hooks
 * keep working (or remove them if you want a purely static layout).
 */
(function () {
  const $ = (selector) => document.querySelector(selector);
  const fields = [...document.querySelectorAll("[data-field]")];
  let mediaToken = 0;

  function clock(seconds) {
    const s = Math.max(0, Math.floor(seconds));
    return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
  }

  function setMedia(src) {
    const visual = $("#visual");
    const img = $("#hero");
    if (!visual || !img) return Promise.resolve();

    const token = ++mediaToken;
    if (!src) {
      visual.hidden = true;
      img.removeAttribute("src");
      return Promise.resolve();
    }

    visual.hidden = false;
    img.src = src;
    if (img.complete && img.naturalWidth > 0) return Promise.resolve();

    return new Promise((resolve) => {
      img.onload = img.onerror = () => {
        if (token === mediaToken) resolve();
      };
    });
  }

  async function render(data) {
    const d = data || {};
    document.documentElement.style.setProperty("--accent", d.accent || "#7c5cff");

    for (const el of fields) {
      const value = d[el.dataset.field];
      el.textContent = value == null ? "" : String(value);
    }

    const name = $("#scene-name");
    if (name) name.textContent = d.__scene__ || "";

    await setMedia(d.media);
  }

  function seek(progress, time) {
    const bar = $("#progress");
    if (bar) bar.style.transform = `scaleX(${Math.min(1, Math.max(0, progress || 0))})`;

    const label = $("#clock");
    if (label) label.textContent = clock(time || 0);
  }

  window.KVG = { render, seek };

  // Standalone browser preview (not used by the CLI renderer).
  if (!window.__KVG_CLI__) {
    render({
      brand: "KIOSK",
      eyebrow: "NOW SHOWING",
      title: "Your title here",
      body: "Open data.json to change the content, or edit this layout directly.",
      media: "../media/hero.svg",
      accent: "#7c5cff",
      __scene__: "layout preview",
    }).then(() => seek(0.35, 3.5));
  }
})();
