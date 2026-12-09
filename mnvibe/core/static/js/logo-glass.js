// The glass around the logo (site.css, .logo; the #logo-lens filter in base.html): a solid glass cylinder lying on its
// side with half-sphere ends. Two things are drawn here for its size, both from the shape of its surface:
// - a displacement map, so whatever the header shows behind it (a canvas, a video, plain CSS) is refracted through
//   it by Snell's law, plus a gentle magnifier toward the middle. Red moves a pixel sideways, green up or down, 128
//   stays put. Only browsers that take an SVG filter as a backdrop filter (Chrome, Edge) show the bending.
// - a reflection of a photo (data-env on this script) bounced off the round glass, brightest at the top right, laid
//   over the glass so only its lights show. Everyone sees this.
// On each beat the logo thumps (header-fx.js); the bending grows with the thump, so the glass magnifies on the hit.
(() => {
  const glass = document.querySelector("header .logo");
  const lens = document.getElementById("logo-lens");
  const env = document.currentScript && document.currentScript.dataset.env;
  if (!glass || !lens) return;
  const image = lens.querySelector("feImage");
  const bend = lens.querySelector("feDisplacementMap");
  const MAGNIFY = 1.05; // the middle, at rest
  const GLASS = 1.5; // refractive index
  let rest = 0; // the filter scale at rest, in CSS pixels
  let photo = null; // the reflected photo's pixels

  // The surface at a point (px, py) of a w × h capsule: how far it is from the axis (ox, oy) and the radius,
  // or null outside the glass.
  const surface = (px, py, w, h) => {
    const r = h / 2, cx = Math.min(Math.max(px, r), w - r), ox = px - cx, oy = py - r;
    const d = Math.hypot(ox, oy);
    return d >= r ? null : { r, cx, ox, oy, d, nz: Math.sqrt(1 - (d / r) ** 2) };
  };

  const refraction = (w, h) => {
    const dx = new Float32Array(w * h), dy = new Float32Array(w * h);
    let most = 0;
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const s = surface(x + 0.5, y + 0.5, w, h);
        if (!s) continue;
        let vx = -(x + 0.5 - w / 2) * (1 - 1 / MAGNIFY), vy = -(y + 0.5 - h / 2) * (1 - 1 / MAGNIFY);
        if (s.d > 0) {
          const into = Math.min(Math.acos(s.nz), 1.35); // the angle between the surface and the light coming straight in
          const out = Math.asin(Math.sin(into) / GLASS);
          const shift = s.nz * s.r * Math.tan(into - out); // how far the ray drifts inside the glass
          vx -= (s.ox / s.d) * shift; vy -= (s.oy / s.d) * shift; // toward the axis
        }
        dx[y * w + x] = vx; dy[y * w + x] = vy;
        most = Math.max(most, Math.abs(vx), Math.abs(vy));
      }
    }
    const canvas = document.createElement("canvas");
    canvas.width = w; canvas.height = h;
    const ctx = canvas.getContext("2d"), pixels = ctx.createImageData(w, h);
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

  const smooth = (a, b, t) => { const k = Math.min(1, Math.max(0, (t - a) / (b - a))); return k * k * (3 - 2 * k); };

  // The reflection is redrawn on every frame of a beat, so the surface is worked out once per size (shape) and
  // only the look-up in the photo happens each frame (shine).
  const canvas = document.createElement("canvas");
  canvas.className = "logo-reflection";
  canvas.setAttribute("aria-hidden", "true");
  glass.append(canvas);
  const ctx = canvas.getContext("2d");
  let shape = null, out = null;

  const measure = (w, h) => {
    canvas.width = w; canvas.height = h; // CSS pixels: the reflection is soft, and this keeps each frame cheap
    out = ctx.createImageData(w, h);
    const at = [], turn = [], side = [], weight = [];
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const s = surface(x + 0.5, y + 0.5, w, h);
        if (!s) continue;
        // Bounce the view ray (straight into the screen) off the surface: R = D - 2(D·N)N. Along the cylinder the
        // surface only turns up and down, so the reflection there is the same all along (bands stretched along the
        // axis), packed tighter toward the top and bottom edges; only the round ends sweep side to side too.
        const nx = s.ox / s.r, ny = s.oy / s.r, nz = s.nz;
        at.push((y * w + x) * 4);
        turn.push(Math.atan2(2 * nz * ny, 2 * nz * nz - 1)); // up/down angle of the bounce: 0 straight back at us
        side.push(2 * nz * nx);
        // Brightest at the top right, and stronger where the glass turns away (glass reflects more at a glance).
        const fresnel = 0.45 + 0.55 * (1 - nz) ** 2;
        weight.push(Math.min(1, 1.15 * fresnel * smooth(-0.3, 0.75, x / w) * smooth(-1, 0.35, -ny)));
      }
    }
    shape = { at: Int32Array.from(at), turn: Float32Array.from(turn), side: Float32Array.from(side),
      weight: Float32Array.from(weight) };
  };

  // roll: the glass turned about its own axis (radians); yaw: its ends turned toward or away from us;
  // flash: how hard the beat has just hit (0 at rest).
  const shine = (roll = 0, yaw = 0, flash = 0) => {
    if (!photo || !shape) return;
    const d = out.data, pw = photo.width, ph = photo.height, px = photo.pixels;
    d.fill(0);
    const gain = 1.1 * (1 + flash);
    for (let i = 0; i < shape.at.length; i++) {
      // The scene stays put while the glass turns, so the reflection turns twice as far.
      const u = 0.29 + shape.side[i] * 0.18 + yaw * 0.35; // 0.29: the lit side of the photo's disco ball
      const v = 0.58 + (shape.turn[i] + 2 * roll) / (2 * Math.PI); // the ball near the top of the glass
      const p = (Math.min(ph - 1, Math.max(0, Math.round(v * (ph - 1)))) * pw
        + Math.min(pw - 1, Math.max(0, Math.round(u * (pw - 1))))) * 3;
      const r = px[p], g = px[p + 1], b = px[p + 2], top = Math.max(r, g, b, 1), o = shape.at[i];
      // Its lights as color, its darks as clear (much like laying it on with "screen", which would drop the
      // backdrop filter in Chrome).
      d[o] = (r * 255) / top; d[o + 1] = (g * 255) / top; d[o + 2] = (b * 255) / top;
      d[o + 3] = Math.min(255, top * gain * shape.weight[i]);
    }
    ctx.putImageData(out, 0, 0);
  };

  const draw = () => {
    const w = Math.round(glass.offsetWidth), h = Math.round(glass.offsetHeight);
    if (!w || !h) return;
    refraction(w, h);
    measure(w, h);
    shine();
  };
  draw();
  new ResizeObserver(draw).observe(glass);
  if (env) {
    const img = new Image();
    img.onload = () => {
      const c = document.createElement("canvas");
      c.width = 828; c.height = Math.round((828 * img.naturalHeight) / img.naturalWidth);
      const cx = c.getContext("2d");
      cx.drawImage(img, 0, 0, c.width, c.height);
      const raw = cx.getImageData(0, 0, c.width, c.height).data;
      // Softened side to side once here, so a band is the scene's light rather than one column's grain.
      const pixels = new Float32Array(c.width * c.height * 3);
      for (let y = 0; y < c.height; y++) {
        for (let x = 0; x < c.width; x++) {
          let r = 0, g = 0, b = 0, n = 0;
          for (let t = -12; t <= 12; t += 3) {
            const q = (y * c.width + Math.min(c.width - 1, Math.max(0, x + t))) * 4;
            r += raw[q]; g += raw[q + 1]; b += raw[q + 2]; n++;
          }
          const o = (y * c.width + x) * 3;
          pixels[o] = r / n; pixels[o + 1] = g / n; pixels[o + 2] = b / n;
        }
      }
      photo = { width: c.width, height: c.height, pixels };
      shine();
    };
    img.src = env;
  }

  // Follow the thump (header-fx.js) on every frame. Its zoom bends the view harder, so the glass magnifies on the
  // hit; its jolt and twist roll and turn the glass a little, so the reflection slides over it; the hit flashes it.
  const html = document.documentElement;
  if (html.classList.contains("no-motion") || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  let last = "";
  const follow = () => {
    const m = getComputedStyle(glass).transform;
    const [a, b, , , e, f] = m.startsWith("matrix(") ? m.slice(7).split(",").map(parseFloat) : [1, 0, 0, 1, 0, 0];
    const zoom = Math.hypot(a, b) - 1; // 0 between beats, up to about 0.04 on the hit
    const twist = Math.atan2(b, a); // radians, under a degree
    const key = `${zoom.toFixed(4)} ${e.toFixed(2)} ${f.toFixed(2)}`;
    if (key !== last) {
      last = key;
      bend.setAttribute("scale", (rest * (1 + zoom * 12)).toFixed(2)); // a 4% zoom bends half as much again
      shine(f * 0.14 + twist * 8, e * 0.03, zoom * 12);
    }
    requestAnimationFrame(follow);
  };
  requestAnimationFrame(follow);
})();
