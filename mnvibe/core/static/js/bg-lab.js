// Background trials (feature/background, for the mood board), picked with ?bg= on any page (kept for the browser
// session; ?bg=off goes back to the scanlines). The vignette (site.css) stays on top.
// - xor, plasma, copper, blocks, dither, weave, truchet, grain: a repeating pixel tile (Round 20).
// - truchet1 to truchet4: smooth truchet arcs (an SVG tile, scrolling with the page) cut out of a gradient that stays
//   put in the window, so the lines blend from color to color across it (Round 21).
(() => {
  const TILES = ["xor", "plasma", "copper", "blocks", "dither", "weave", "truchet", "grain"];
  const BG = "#1c1f23";
  const ARCS = {
    truchet1: "linear-gradient(135deg, #2b3e50, #2b463a)",                          // blue to green, corner to corner
    truchet2: "linear-gradient(180deg, #2f3c4c, #26302c 55%, #2c4639)",            // blue top, grey middle, green foot
    truchet3: "radial-gradient(ellipse at 50% 0%, #34455a, #283a33 70%, #24292c)", // blue-lit from the top
    truchet4: "linear-gradient(90deg, #2b2f35, #2b3d4f 45%, #2c4638)",             // grey, blue, green, left to right
    truchet5: "linear-gradient(135deg, #2b3e50, #222f2a)",                          // CV, darker green, in perspective
    truchet6: "linear-gradient(135deg, #2b3e50, #222f2a)",                          // the same, steeper, with parallax
    truchet7: "linear-gradient(135deg, #2b3e50, #222f2a)",                          // pitched 40, vanishing top left
  };
  // Round 22: CV's arcs on a plane tilted away (pitched back 20 degrees, yawed left 15, rolled clockwise 7), so the top
  // left is farthest. The plane is fixed to the window and oversized to cover it; the arcs slide along it as the page
  // scrolls.
  const TILTED = { truchet5: "perspective(900px) rotateX(20deg) rotateY(-15deg) rotateZ(7deg)",
    truchet6: "perspective(900px) rotateX(65deg) rotateY(15deg) rotateZ(-7deg)",
    // Rolled last, outside the perspective: the view turns round the floor, not the floor under it.
    truchet7: "rotateZ(3deg) perspective(880px) rotateX(46deg) rotateY(6deg)" };
  // Fog on the floor itself (a second, still layer of its mask): the lines fade out towards its far end and vanish.
  // Its right side is far too (yawed right), so it fades there as well.
  const FOG = { truchet6: "linear-gradient(to bottom, transparent 30%, #000 46%), linear-gradient(to right, #000 68%, transparent 80%)",
    // Only the far end: yawed just 6 degrees, neither side is far enough to need it.
    truchet7: "linear-gradient(to bottom, transparent 30%, #000 46%)" };
  // Round 25: the whole floor slides up the window as the page scrolls, by at most SLIDE pixels over the full page,
  // less on shorter pages (all of it from about 2500px of scrolling), so its near edge never comes into view.
  const SLIDE = { truchet7: 80 };
  const PARALLAX = { truchet5: 1, truchet6: 0.3 }; // how fast the arcs scroll, against the page
  const SVG = { truchet5: "truchet1", truchet6: "truchet1", truchet7: "truchet1" };
  let pick = new URLSearchParams(location.search).get("bg");
  try {
    if (pick === "off") sessionStorage.removeItem("bg-lab");
    else if (pick) sessionStorage.setItem("bg-lab", pick);
    else pick = sessionStorage.getItem("bg-lab");
  } catch (e) { /* no session storage: this page only */ }
  const file = (name) => new URL(`../img/bg-lab/${name}`, document.currentScript.src);
  if (TILES.includes(pick)) {
    Object.assign(document.body.style, { background: `${BG} url("${file(pick + ".png")}") repeat`, imageRendering: "pixelated" });
    return;
  }
  if (!ARCS[pick]) return;
  // The page's color (site.css's --page-bg, or Hard Mode's turning one) without the scanlines.
  document.documentElement.style.setProperty("--page-bg", BG);
  for (const el of [document.documentElement, document.body]) el.style.backgroundImage = "none";
  document.body.style.position = "relative";
  const lines = document.createElement("div");
  lines.className = "bg-arcs"; // Hard Mode turns its colors (hard-motion.css)
  lines.setAttribute("aria-hidden", "true");
  const mask = `url("${file((SVG[pick] || pick) + ".svg")}") repeat` + (FOG[pick] ? `, ${FOG[pick]}` : "");
  Object.assign(lines.style, { position: "absolute", inset: "0", zIndex: "-2", pointerEvents: "none",
    background: ARCS[pick], backgroundAttachment: "fixed", mask, webkitMask: mask,
    maskComposite: "intersect", webkitMaskComposite: "source-in" });
  if (TILTED[pick]) {
    Object.assign(lines.style, { position: "fixed", inset: "-60%", backgroundAttachment: "scroll",
      transform: TILTED[pick], transformOrigin: "50% 50%" });
    let ticking = false;
    // Motion off, or the system asking for less: the floor stays put and only the page scrolls.
    const reduce = matchMedia("(prefers-reduced-motion: reduce)");
    const still = () => reduce.matches || document.documentElement.classList.contains("no-motion");
    let wasStill = still();
    const follow = () => {
      ticking = false;
      // Switched to Off (or back) on the page: the floor eases to its place over a second, like the logo.
      if (still() !== wasStill) {
        wasStill = still();
        lines.style.transition = "transform 1s ease-in-out";
        clearTimeout(follow.eased);
        follow.eased = setTimeout(() => { lines.style.transition = ""; }, 1000);
      }
      if (still() && !SLIDE[pick]) {
        lines.style.maskPosition = lines.style.webkitMaskPosition = "";
        return;
      }
      if (SLIDE[pick]) {
        const room = document.documentElement.scrollHeight - innerHeight; // how far the page can scroll
        const travel = SLIDE[pick] * Math.min(1, room / 2500);
        const by = room > 0 && !still() ? (scrollY / room) * travel : 0; // same functions either way, so it eases
        lines.style.transform = `translateY(${(-by).toFixed(1)}px) ${TILTED[pick]}`;
        return;
      }
      const at = `0 ${-scrollY * PARALLAX[pick]}px` + (FOG[pick] ? ", 0 0".repeat(FOG[pick].split("gradient(").length - 1) : "");
      lines.style.maskPosition = at;
      lines.style.webkitMaskPosition = at;
    };
    const later = () => { if (!ticking) { ticking = true; requestAnimationFrame(follow); } };
    addEventListener("scroll", later, { passive: true });
    addEventListener("resize", later);
    document.addEventListener("mnv:page", later); // a new page swapped in (pages.js): a new length
    reduce.addEventListener("change", later);
    new MutationObserver(later).observe(document.documentElement, { attributeFilter: ["class"] }); // motion switched
    follow();
  }
  document.body.prepend(lines);
})();
