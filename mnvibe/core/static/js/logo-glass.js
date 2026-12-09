// The glass capsule around the logo (site.css, .logo-glass; the #logo-lens filter in base.html): whatever the
// header shows behind it (a canvas, a video, plain CSS) is refracted through it, so it works over any background.
// A displacement map is drawn here for the capsule's size: each pixel says where to look instead. Near the rim a
// rounded (squircle) bevel bends the view by Snell's law; across the whole capsule a gentle magnifier pulls the
// view toward the middle. Red moves a pixel sideways, green up or down, 128 means stay put. Only browsers that take
// an SVG filter as a backdrop filter (Chrome, Edge) show the bending; the others see the tinted glass.
// On each beat the logo thumps (header-fx.js); the bending grows with the thump, so the glass magnifies on the hit.
(() => {
  const glass = document.querySelector("header .logo");
  const lens = document.getElementById("logo-lens");
  if (!glass || !lens) return;
  const image = lens.querySelector("feImage");
  const bend = lens.querySelector("feDisplacementMap");
  const MAGNIFY = 1.08; // the middle, at rest
  const GLASS = 1.5; // refractive index
  let rest = 0; // the filter scale at rest, in CSS pixels

  const squircle = (t) => Math.pow(1 - Math.pow(1 - t, 4), 0.25); // 0 at the rim, 1 where the glass goes flat

  const draw = () => {
    const w = Math.round(glass.offsetWidth), h = Math.round(glass.offsetHeight);
    if (!w || !h) return;
    const r = h / 2, bezel = r * 0.6, depth = r * 0.5; // bevel width and glass thickness
    const dx = new Float32Array(w * h), dy = new Float32Array(w * h);
    let most = 0;
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const px = x + 0.5, py = y + 0.5;
        const cx = Math.min(Math.max(px, r), w - r); // the nearest point on the capsule's middle line
        const ox = px - cx, oy = py - r, d = Math.hypot(ox, oy);
        const edge = r - d; // distance in from the rim
        if (edge <= 0) continue;
        // Magnifier: look a little closer to the middle than this pixel is.
        let vx = -(px - w / 2) * (1 - 1 / MAGNIFY), vy = -(py - h / 2) * (1 - 1 / MAGNIFY);
        if (edge < bezel && d > 0) {
          const t = edge / bezel, e = 0.001;
          const slope = ((squircle(Math.min(1, t + e)) - squircle(t)) / e) * (depth / bezel);
          const into = Math.atan(slope); // the angle the surface makes with the light coming straight down
          const out = Math.asin(Math.sin(into) / GLASS);
          const shift = (squircle(t) * depth) * Math.tan(into - out); // how far the ray drifts inside the glass
          vx -= (ox / d) * shift; vy -= (oy / d) * shift; // toward the middle
        }
        dx[y * w + x] = vx; dy[y * w + x] = vy;
        most = Math.max(most, Math.abs(vx), Math.abs(vy));
      }
    }
    const canvas = document.createElement("canvas");
    canvas.width = w; canvas.height = h;
    const ctx = canvas.getContext("2d");
    const pixels = ctx.createImageData(w, h);
    for (let i = 0; i < w * h; i++) {
      pixels.data[i * 4] = 128 + Math.round((dx[i] / most) * 127);
      pixels.data[i * 4 + 1] = 128 + Math.round((dy[i] / most) * 127);
      pixels.data[i * 4 + 2] = 128;
      pixels.data[i * 4 + 3] = 255;
    }
    ctx.putImageData(pixels, 0, 0);
    image.setAttribute("href", canvas.toDataURL());
    image.setAttribute("width", w);
    image.setAttribute("height", h);
    rest = most * 2; // 127/255 of the scale either way is the largest move
    bend.setAttribute("scale", rest.toFixed(2));
  };
  draw();
  new ResizeObserver(draw).observe(glass);

  // Tie the bending to the thump: read how far the beat has scaled the glass right now and bend harder to match.
  const html = document.documentElement;
  if (html.classList.contains("no-motion") || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  let last = -1;
  const follow = () => {
    const m = getComputedStyle(glass).transform;
    const a = m.startsWith("matrix(") ? m.slice(7).split(",").map(parseFloat) : [1, 0];
    const now = Math.hypot(a[0], a[1]); // the thump's current zoom, 1 between beats
    const scale = rest * (1 + (now - 1) * 12); // a 4% zoom bends half as much again
    if (Math.abs(scale - last) > 0.05) { bend.setAttribute("scale", scale.toFixed(2)); last = scale; }
    requestAnimationFrame(follow);
  };
  requestAnimationFrame(follow);
})();
