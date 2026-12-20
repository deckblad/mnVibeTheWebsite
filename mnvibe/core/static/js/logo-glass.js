// The glass around the logo (site.css, .logo; the #logo-lens filter in base.html): a solid glass cylinder lying on its
// side with half-sphere ends. Two things are drawn here for its size, both from the shape of its surface:
// - a displacement map, so whatever the header shows behind it (a canvas, a video, plain CSS) is refracted through
//   it by Snell's law, going in at the front and out of the back, like a glass rod. Red moves a pixel sideways, green up or down, 128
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
  const bends = [...lens.querySelectorAll("feDisplacementMap")]; // red, green and blue, each bent by its own amount
  const setBend = (scale) => { for (const b of bends) b.setAttribute("scale", (scale * b.dataset.spread).toFixed(2)); };
  const GLASS = 1.5; // refractive index
  const BEHIND = 0; // how far behind the glass the header's background is, in radii (0: touching)
  let rest = 0; // the filter scale at rest, in CSS pixels
  let photo = null; // the reflected photo's pixels

  // The surface at a point (px, py) of a w × h capsule: how far it is from the axis (ox, oy) and the radius,
  // or null outside the glass.
  const surface = (px, py, w, h) => {
    const r = h / 2, cx = Math.min(Math.max(px, r), w - r), ox = px - cx, oy = py - r;
    const d = Math.hypot(ox, oy);
    return d >= r ? null : { r, cx, ox, oy, d, nz: Math.sqrt(1 - (d / r) ** 2) };
  };

  // Trace a ray looking straight in through solid glass with a round cross-section: bent going in at the front,
  // again coming out of the back, then on to the background. h is how far off the middle it enters (in radii, along
  // the cross-section: up/down on the body, outward from the centre on the round ends); returns where it lands.
  // Light bends both ways, so the glass is a lens: on the body it magnifies across the rod and not along it, and
  // the ends magnify every way, like a marble.
  const refract = (d, n, eta) => { // d: the ray, n: the surface facing it, eta: index before / after
    const cos = -(d[0] * n[0] + d[1] * n[1]), k = 1 - eta * eta * (1 - cos * cos);
    if (k < 0) return null; // reflected back inside
    const f = eta * cos - Math.sqrt(k);
    return [eta * d[0] + f * n[0], eta * d[1] + f * n[1]];
  };
  const trace = (h) => {
    const front = [h, Math.sqrt(1 - h * h)]; // (across, toward us); on the unit circle, so it's also the normal
    const inside = refract([0, -1], front, 1 / GLASS);
    if (!inside) return h;
    const run = -2 * (front[0] * inside[0] + front[1] * inside[1]); // to the other side of the circle
    const back = [front[0] + inside[0] * run, front[1] + inside[1] * run];
    const out = refract(inside, [-back[0], -back[1]], GLASS);
    if (!out || out[1] >= 0) return h;
    const go = (-(1 + BEHIND) - back[1]) / out[1];
    return back[0] + out[0] * go;
  };

  const refraction = (w, h) => {
    const dx = new Float32Array(w * h), dy = new Float32Array(w * h);
    let most = 0;
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const s = surface(x + 0.5, y + 0.5, w, h);
        if (!s || s.d === 0) continue;
        const off = s.d / s.r, move = (trace(off) - off) * s.r; // along the cross-section, in pixels
        const vx = (s.ox / s.d) * move, vy = (s.oy / s.d) * move;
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
    setBend(rest);
  };

  const SMALL = 400; // CSS pixels wide: a phone's logo
  // A logo that small stays in its resting pose: following the beat repaints the glass on every frame of every
  // thump, for changes too small to see there (the logo itself still floats and thumps).
  let small = false;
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
    canvas.width = w; canvas.height = h; // CSS pixels (half on a phone): the reflection is soft, and this keeps each frame cheap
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
      const v = 0.47 + (shape.turn[i] + 2 * roll) / (2 * Math.PI); // the photo's level beam across the B's upper hole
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

  // The logo, painted on the outside of the glass: laid well round the curve, so from the front its top and bottom
  // rows squeeze; its upright strokes bowed by the glass's turn; shaded by how the surface faces the light; and raised a touch, so the edges
  // facing the light (top right) catch a thin highlight, the far edges darken and it casts a hairline shadow. The
  // light comes round as the glass rolls on the beat, so the highlight slides with the reflection.
  // It's on the outside, so it isn't refracted. The <img> stays for its alt text and as the logo without script.
  const logo = glass.querySelector("img");
  const paint = document.createElement("canvas");
  paint.className = "logo-paint";
  paint.setAttribute("aria-hidden", "true");
  glass.append(paint);
  const layer = (w, h) => { const c = document.createElement("canvas"); c.width = w; c.height = h; return c; };
  const painted = () => {
    const ratio = Math.min(2, window.devicePixelRatio || 1);
    const w = glass.offsetWidth, h = glass.offsetHeight;
    if (!w || !h || !logo.complete || !logo.naturalWidth) return;
    const W = Math.round(w * ratio), H = Math.round(h * ratio);
    paint.width = W; paint.height = H;
    const r = H / 2;
    // Where the flat logo sits now, in canvas pixels; the painted one spans the same width on screen.
    const lx = logo.offsetLeft * ratio, lw = Math.round(logo.offsetWidth * ratio);
    // It's painted a long way round the glass, centered on its front: its top and bottom reach EDGE of the radius on
    // screen, so the rows near them squeeze hard as they turn away.
    const EDGE = 0.86, arc = Math.asin(EDGE);
    const flatH = Math.round(arc * 2 * r * 0.9); // its painted (unrolled) height
    const flat = layer(lw, flatH), fx = flat.getContext("2d");
    fx.drawImage(logo, 0, 0, lw, flatH);
    const src = fx.getImageData(0, 0, lw, flatH).data;
    // Each row squeezed and lit, not yet bowed; bend() lays them out with the bow of the glass's current turn.
    const rows = layer(lw, H), rc = rows.getContext("2d"), out = rc.createImageData(lw, H), px = out.data;
    const SHADE = 0.75;
    const LIGHT = [-0.55, 0.76]; // up and toward us (y, z), from the top right
    const bows = []; // [y, how far the row bows, as a share of the radius]
    for (let y = Math.floor(r - EDGE * r); y < Math.ceil(r + EDGE * r); y++) {
      const sin = (y + 0.5 - r) / r;
      if (Math.abs(sin) >= EDGE) continue;
      const turn = Math.asin(sin), nz = Math.cos(turn);
      const row = Math.min(flatH - 1, Math.max(0, Math.round(((turn + arc) / (2 * arc)) * (flatH - 1))));
      // Lit by how much the curve faces the light: brighter facing up and out, darker as it turns under.
      const lit = 1 - SHADE + SHADE * (0.25 + 0.95 * Math.max(0, LIGHT[0] * sin + LIGHT[1] * nz));
      for (let x = 0; x < lw; x++) {
        const q = (row * lw + x) * 4;
        if (!src[q + 3]) continue;
        const o = (y * lw + x) * 4;
        px[o] = Math.min(255, src[q] * lit); px[o + 1] = Math.min(255, src[q + 1] * lit);
        px[o + 2] = Math.min(255, src[q + 2] * lit); px[o + 3] = src[q + 3];
      }
      bows.push([y, nz - 0.5]);
    }
    rc.putImageData(out, 0, 0);
    const lh = 2 * EDGE * r;
    const o = Math.max(1, ratio * 0.9);
    coated = { rows, bows, lx, lw, coat: layer(W, H), shadow: layer(W, H), W, H, o, top: r - lh / 2, bottom: r + lh / 2, r,
      lit: layer(W, H), dark: layer(W, H), bow: null };
    bend(bowNow);
    glass.classList.add("painted");
    lightPaint();
  };
  // The glass is turned with its left end nearer (site.css), so the front of the curve, nearer than its top and
  // bottom, sits further right: upright strokes bow out to the right in the middle, like ")". The bow grows and
  // shrinks with the turn (sin of the yaw), as the glass floats; at rest (16 degrees) it's half the radius.
  const REST_YAW = 16;
  let bowNow = 0.5;
  const bowFor = (yaw) => 0.5 * Math.sin((yaw * Math.PI) / 180) / Math.sin((REST_YAW * Math.PI) / 180);
  const bend = (bow) => {
    if (!coated) return;
    const { rows, bows, lx, lw, coat, shadow, W, H, o, r } = coated;
    coated.bow = bow;
    const cc = coat.getContext("2d");
    cc.clearRect(0, 0, W, H);
    for (const [y, k] of bows) cc.drawImage(rows, 0, y, lw, 1, lx + bow * r * k, y, lw, 1);
    const sx = shadow.getContext("2d");
    sx.globalCompositeOperation = "copy"; sx.drawImage(coat, o * 0.8, o * 1.3);
    sx.globalCompositeOperation = "source-in"; sx.fillStyle = "rgb(0 0 0 / 0.35)"; sx.fillRect(0, 0, W, H);
  };
  // The light on the paint's raised edges: what's left of the paint after taking away a copy nudged from the light's
  // side. roll (radians) turns the glass, so the light comes round with it and the highlight slides.
  let coated = null;
  const lightPaint = (roll = 0) => {
    if (!coated) return;
    const { coat, shadow, W, H, o, top, bottom, r, lit, dark } = coated;
    const angle = Math.PI / 4 + roll * 3; // from the top right, turned by the roll
    const dx = Math.cos(angle) * o * 1.4, dy = Math.sin(angle) * o * 1.4;
    const rim = (c, nx, ny, color) => {
      const x = c.getContext("2d");
      x.globalCompositeOperation = "copy"; x.drawImage(coat, 0, 0);
      x.globalCompositeOperation = "destination-out"; x.drawImage(coat, nx, ny);
      x.globalCompositeOperation = "source-in"; x.fillStyle = color; x.fillRect(0, 0, W, H);
      return x;
    };
    const lx = rim(lit, -dx, dy, "rgb(255 244 228 / 0.95)"); // edges facing the light
    rim(dark, dx, -dy, "rgb(40 14 0 / 0.55)"); // edges facing away
    // Strongest where the surface turns to the light, which moves up or down the glass as it rolls.
    lx.globalCompositeOperation = "destination-in";
    const shift = roll * r * 2;
    const fade = lx.createLinearGradient(0, top + shift, 0, bottom + shift);
    fade.addColorStop(0, "rgb(0 0 0 / 1)"); fade.addColorStop(1, "rgb(0 0 0 / 0.35)");
    lx.fillStyle = fade; lx.fillRect(0, 0, W, H);
    const pc = paint.getContext("2d");
    pc.clearRect(0, 0, W, H);
    pc.drawImage(shadow, 0, 0); pc.drawImage(coat, 0, 0); pc.drawImage(dark, 0, 0); pc.drawImage(lit, 0, 0);
  };
  if (logo) logo.decode().then(painted, painted);

  const draw = () => {
    const w = Math.round(glass.offsetWidth), h = Math.round(glass.offsetHeight);
    if (!w || !h) return;
    refraction(w, h);
    // A phone's small logo reflects at half resolution: a quarter of the pixels to look up on every frame, and the
    // reflection is soft anyway (stretched back to full size by site.css).
    small = w < SMALL;
    if (small) bowNow = bowFor(REST_YAW); // painted() below lays the paint at rest
    const k = small ? 0.5 : 1;
    measure(Math.round(w * k), Math.round(h * k));
    shine();
    if (logo) painted();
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
  // The float's turn (and Hard Mode's bigger one) bows the paint more or less.
  // It stops when motion is off (Account > Profile; the logo is still), and starts again if it's switched back on
  // in place (motion.js). Just switched to Off, it follows the logo easing still (html[data-calming], header-fx.js).
  const html = document.documentElement;
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const still = () => html.classList.contains("no-motion") && !html.classList.contains("hard-motion") && !("calming" in html.dataset);
  let last = "", following = false, seen = true, before = 0;
  const holder = glass.closest("header > p"); // Hard Mode floats it (hard-motion.css), so it carries the turn then
  const turner = glass.closest(".fl-yaw"); // otherwise this wrapper turns it (site.css)
  // Nothing to draw while the glass is out of the window (the page scrolled the header away). On a phone or tablet,
  // 30 frames a second: each one reads the styles and repaints the reflection and paint.
  new IntersectionObserver(([entry]) => { seen = entry.isIntersecting; }).observe(glass);
  const touch = matchMedia("(pointer: coarse)");
  const follow = (ms) => {
    if (still() || html.classList.contains("fx-no-glass")) { following = false; return; } // fx-no-glass: debug panel
    if (!seen || small || (touch.matches && ms - before < 30)) { last = ""; requestAnimationFrame(follow); return; }
    before = ms;
    const m = getComputedStyle(glass).transform;
    const [a, b, , , e, f] = m.startsWith("matrix(") ? m.slice(7).split(",").map(parseFloat) : [1, 0, 0, 1, 0, 0];
    const zoom = Math.hypot(a, b) - 1; // 0 between beats, up to about 0.04 on the hit
    const twist = Math.atan2(b, a); // radians, under a degree
    // The turn: the wrapper's (its rotateY, from its matrix), or in Hard Mode, where the wrapper stands straight,
    // the holder's.
    const spun = turner ? getComputedStyle(turner).transform : "none";
    let yaw;
    if (spun !== "none") {
      const t = new DOMMatrix(spun);
      yaw = (Math.atan2(-t.m13, t.m11) * 180) / Math.PI;
    } else {
      const turned = getComputedStyle(holder);
      const moving = turned.getPropertyValue("--moving").trim(); // easing still (header-fx.js), 1 down to 0
      yaw = REST_YAW + (parseFloat(turned.getPropertyValue("--float-yaw")) || 0) * (parseFloat(turned.getPropertyValue("--yaw-by")) || 0)
        * (moving ? +moving : 1);
    }
    const bow = bowFor(yaw);
    const key = `${zoom.toFixed(3)} ${e.toFixed(1)} ${f.toFixed(1)} ${bow.toFixed(2)}`; // only a change that shows
    if (key !== last) {
      last = key;
      if (coated && Math.abs(bow - coated.bow) >= 0.005) { bowNow = bow; bend(bow); }
      setBend(rest * (1 + zoom * 12)); // a 4% zoom bends half as much again
      const roll = f * 0.14 + twist * 8;
      shine(roll * 0.5, e * 0.015, zoom * 12); // the reflection shakes half as far as the glass
      lightPaint(roll);
    }
    requestAnimationFrame(follow);
  };
  const go = () => {
    if (following || still() || html.classList.contains("fx-no-glass")) return;
    following = true;
    requestAnimationFrame(follow);
  };
  document.addEventListener("mnv:motion", go);
  document.addEventListener("mnv:fx", go); // switched back on in the debug panel (debug-fx.js)
  go();
})();
