// Filter panels (details.list-filter): clicked, a panel opens by growing into place, pushing the page below it down,
// and shuts by shrinking back, in 0.5s quart in-out; its arrow turns with it (site.css). What's in it squashes flat
// toward the top and fades out as it shuts, and the other way as it opens. Only a click does this: a
// panel that arrives open (Back and Forward, pages.js) is simply open. Clicked again while moving, it turns back
// from where it is. No motion for visitors who ask for less, or with motion graphics off. Its tooltip says what a
// click does next: Expand, or Collapse, which it says from the moment it starts opening until it starts shutting.
(() => {
  const EASE = "cubic-bezier(0.76, 0, 0.24, 1)";
  const calm = () => document.documentElement.classList.contains("no-motion") || matchMedia("(prefers-reduced-motion: reduce)").matches;
  const moving = new WeakMap();
  const label = (panel) => {
    panel.querySelector(":scope > summary").title = panel.open && !panel.classList.contains("shutting") ? "Collapse" : "Expand";
  };
  // Opened or shut any way: the browser, or kept open on Back and Forward (pages.js).
  document.addEventListener("toggle", (event) => { if (event.target.matches?.("details.list-filter")) label(event.target); }, true);

  document.addEventListener("click", (event) => {
    const summary = event.target.closest?.("details.list-filter > summary");
    if (!summary || calm()) return; // the browser opens and shuts it at once
    event.preventDefault();
    const panel = summary.parentElement;
    const body = [...panel.children].filter((child) => child !== summary);
    const from = panel.getBoundingClientRect().height;
    // Where the contents are now (part way, if it was moving), to carry on from there.
    const now = body.map((child) => {
      const style = getComputedStyle(child);
      return { scale: new DOMMatrix(style.transform === "none" ? undefined : style.transform).d, opacity: +style.opacity };
    });
    for (const motion of moving.get(panel) || []) motion.cancel();
    const opening = !panel.open || panel.classList.contains("shutting");
    // Its height shut and open, measured without drawing.
    panel.classList.remove("shutting");
    panel.open = false;
    const shut = panel.getBoundingClientRect().height;
    panel.open = true;
    const open = panel.getBoundingClientRect().height;
    panel.classList.add("struck"); // its arrow flashes as it turns (site.css)
    if (!opening) panel.classList.add("shutting");
    panel.style.overflow = panel.classList.contains("bar") ? "clip" : "hidden"; // a bar's square corners show past the clip (site.css)
    panel.style.boxSizing = "border-box"; // the heights measured include its padding
    label(panel);
    const timing = { duration: 500, easing: EASE };
    const motion = panel.animate({ height: [`${from}px`, `${opening ? open : shut}px`] }, timing);
    const squash = body.map((child, i) => {
      const start = moving.has(panel) ? now[i] : { scale: opening ? 0 : 1, opacity: opening ? 0 : 1 };
      return child.animate({
        transform: [`scaleY(${start.scale})`, `scaleY(${opening ? 1 : 0})`],
        opacity: [start.opacity, opening ? 1 : 0],
        transformOrigin: ["top", "top"],
      }, { ...timing, fill: "forwards" }); // held to the end, so nothing shows at full size before it shuts
    });
    moving.set(panel, [motion, ...squash]);
    motion.onfinish = () => {
      moving.delete(panel);
      for (const held of squash) held.cancel();
      panel.style.overflow = panel.style.boxSizing = "";
      if (!opening) { panel.classList.remove("shutting"); panel.open = false; }
    };
  });
})();
