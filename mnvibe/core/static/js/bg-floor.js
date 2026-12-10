// The truchet floor (.bg-arcs, site.css) slides up the window as the page scrolls: at most SLIDE pixels over the
// whole page, less on shorter pages (all of it from about 2500px of scrolling), so its near edge never shows. Motion
// Off (<html class="no-motion">) or a system asking for reduced motion holds it still; switched on the page, it eases
// to its place over a second, like the logo.
// The arcs also fly: the texture drifts down the tilted plane (only the mask's arcs layer moves, not the plane or its
// fog), one 256px tile every FLY seconds, on the clock so it carries on from page to page. Held still, it slows to a
// stop over a second; let go, it picks up again. Hard Mode flies fifty times as fast, easing up to it and back the same.
(() => {
  const floor = document.querySelector(".bg-arcs");
  if (!floor) return;
  const SLIDE = 80;
  const reduce = matchMedia("(prefers-reduced-motion: reduce)");
  const still = () => reduce.matches || document.documentElement.classList.contains("no-motion");
  let wasStill = still(), ticking = false, eased;
  const FLY = 30, HARD = 50;
  const root = document.documentElement;
  const speed = () => (still() ? 0 : root.classList.contains("hard-motion") && !("hardEnding" in root.dataset) ? HARD : 1);
  let wasSpeed = speed();
  const fly = floor.animate([{ maskPosition: "0 0, 0 0" }, { maskPosition: "0 256px, 0 0" }],
    { duration: FLY * 1000, iterations: Infinity });
  fly.playbackRate = wasSpeed || 1;
  fly.currentTime = (Date.now() * (wasSpeed || 1)) % (FLY * 1000);
  if (!wasSpeed) fly.pause();
  let ramp = 0;
  const throttle = (to) => { // ease the flight's speed to 0, 1 or HARD over a second
    cancelAnimationFrame(ramp);
    const from = fly.playState === "paused" ? 0 : fly.playbackRate, start = performance.now();
    if (to) { fly.playbackRate = from; fly.play(); }
    const step = (now) => {
      const t = Math.min(1, (now - start) / 1000), e = t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2;
      fly.playbackRate = from + (to - from) * e;
      if (t < 1) ramp = requestAnimationFrame(step);
      else if (!to) fly.pause();
    };
    ramp = requestAnimationFrame(step);
  };
  const follow = () => {
    ticking = false;
    if (still() !== wasStill) {
      wasStill = still();
      floor.classList.add("easing");
      clearTimeout(eased);
      eased = setTimeout(() => floor.classList.remove("easing"), 1000);
    }
    if (speed() !== wasSpeed) { wasSpeed = speed(); throttle(wasSpeed); }
    const room = document.documentElement.scrollHeight - innerHeight; // how far the page can scroll
    const by = room > 0 && !wasStill ? (scrollY / room) * SLIDE * Math.min(1, room / 2500) : 0;
    floor.style.setProperty("--floor-slide", `${(-by).toFixed(1)}px`);
  };
  const later = () => { if (!ticking) { ticking = true; requestAnimationFrame(follow); } };
  addEventListener("scroll", later, { passive: true });
  addEventListener("resize", later);
  document.addEventListener("mnv:page", later); // a new page swapped in (pages.js): a new length
  reduce.addEventListener("change", later);
  new MutationObserver(later).observe(document.documentElement, { attributeFilter: ["class", "data-hard-ending"] }); // motion switched
  follow();
})();
