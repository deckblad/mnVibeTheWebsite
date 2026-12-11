// The truchet floor (.bg-arcs, site.css), drawn with WebGL: smooth arcs (img/bg-arcs.svg) in a still blue-to-green
// gradient, on a plane oversized to cover the window (OVER times its size each way), tilted away so it vanishes towards
// the top left (TILT: rolled 3 degrees outside the perspective, pitched back 46 and yawed 6), with fog on the floor
// itself fading its far end out (FOG). One canvas fixed to the window: for each of its pixels a small shader works out
// where on the tilted floor it lands, looks up the arcs there and colors them; the texture's smaller copies (mipmaps)
// keep the far arcs smooth. Nothing for the page to restyle or repaint: drift, slide and racers are numbers handed to
// the shader each frame. Without WebGL, site.css draws the same floor with masks, still.
// It slides up the window as the page scrolls: at most SLIDE pixels over the whole page, less on shorter pages (all
// of it from about 2500px of scrolling), so its near edge never shows. Motion Off (<html class="no-motion">) or a
// system asking for reduced motion holds it still; switched on the page, it eases to its place over a second, like
// the logo.
// The arcs also fly: the texture drifts down the tilted plane (not the plane or its fog), one 320px tile every FLY
// seconds, on the clock so it carries on from page to page. Held still, it slows to a stop over a second; let go, it
// picks up again. Hard Mode flies fifty times as fast, easing up to it and back the same.
// Light racers ride the floor's four endless paths (made by scripts/truchet_tile.py), one each, side to side across
// the floor: four bolides, a white-hot head cooling to one of the site's colors and a fading tail, cut to the lines
// and swallowed by the fog like the arcs. They're fast, little blips going by, and keep to the part of the floor in
// the window; their speed follows the flight (the eases), but Hard Mode only makes them three times as fast (at fifty
// they'd be gone before anyone saw them), and they fade out as the flight stops. None for reduced motion.
(() => {
  const floor = document.querySelector(".bg-arcs");
  const script = document.currentScript;
  if (!floor || !script) return;
  const root = document.documentElement;
  const SLIDE = 80, FLY = 30, HARD = 50, TILE = 320;
  const TILT = "rotateZ(3deg) perspective(880px) rotateX(46deg) rotateY(6deg)";
  const OVER = 2.2; // the plane's size against the window's, each way
  const FOG = [0.3, 0.46]; // clear at 30% of the plane from its far edge, full fog by 46%
  const reduce = matchMedia("(prefers-reduced-motion: reduce)");
  const still = () => reduce.matches || root.classList.contains("no-motion");
  const speed = () => (still() ? 0 : root.classList.contains("hard-motion") && !("hardEnding" in root.dataset) ? HARD : 1);
  const noDrift = () => root.classList.contains("fx-no-floor"); // switched off in the debug panel (debug-fx.js)
  const hidden = () => root.classList.contains("fx-no-arcs"); // the whole floor, in the debug panel

  // The racers' paths. The tile's grid, row by row from the top left: "a" cells have arcs round their top-left and
  // bottom-right corners, "b" round the top-right and bottom-left (scripts/truchet_tile.py prints it).
  const GRID = "bbbbbaaabbbaaabaaabbbaaaaaaaaabaabbaaaababaababbababaababbabbabaaabbbaabbbaaaabbababababaaaaabbbabba";
  const N = 10, CELL = TILE / N, R = CELL / 2, ARC = (Math.PI * R) / 2;
  const TURN = { a: [3, 2, 1, 0], b: [1, 0, 3, 2] }; // sides 0 top, 1 right, 2 bottom, 3 left: the side each leads to
  const STEP = [[0, -1], [1, 0], [0, 1], [-1, 0]];
  const MID = [[R, 0], [CELL, R], [R, CELL], [0, R]]; // each side's middle, in its cell
  const RACER_HARD = 3; // the racers' Hard Mode speed, against the flight's HARD
  const SPEED = 325, TAIL = 210, COLORS = ["#ef9762", "#ff6fa8", "#9fd880", "#7cc6f2"]; // px a second on the floor
  const DOTS = 13; // each racer drawn as a line through 13 points, head to tail end
  // Follow every path once round; keep the endless ones (they don't end where they started, but a tile further on).
  const paths = [], seen = new Set();
  for (let cell = 0; cell < N * N; cell++) {
    for (let side = 0; side < 4; side++) {
      const id = (c, a, b) => `${c}:${Math.min(a, b)}${Math.max(a, b)}`;
      if (seen.has(id(cell, side, TURN[GRID[cell]][side]))) continue;
      const steps = [];
      let x = cell % N, y = Math.floor(cell / N), at = side;
      do {
        const here = ((y % N) + N) % N * N + ((x % N) + N) % N, out = TURN[GRID[here]][at];
        seen.add(id(here, at, out));
        steps.push({ x, y, from: at, to: out });
        x += STEP[out][0]; y += STEP[out][1]; at = (out + 2) % 4;
      } while (!(((x % N) + N) % N === cell % N && ((y % N) + N) % N === Math.floor(cell / N) && at === side));
      const dx = x - (cell % N), dy = y - Math.floor(cell / N);
      if (dx || dy) paths.push({ steps, dx: dx * CELL, dy: dy * CELL, length: steps.length * ARC });
    }
  }
  // Where on the floor (its own pixels, before the tilt) a path is, s pixels along it.
  const point = (path, s) => {
    const k = Math.floor(s / ARC), round = Math.floor(k / path.steps.length);
    const step = path.steps[k - round * path.steps.length], f = s / ARC - k;
    const cx = (step.from === 1 || step.to === 1 ? CELL : 0), cy = (step.from === 2 || step.to === 2 ? CELL : 0);
    const a0 = Math.atan2(MID[step.from][1] - cy, MID[step.from][0] - cx);
    let turn = Math.atan2(MID[step.to][1] - cy, MID[step.to][0] - cx) - a0;
    if (turn > Math.PI) turn -= 2 * Math.PI;
    if (turn < -Math.PI) turn += 2 * Math.PI;
    const a = a0 + turn * f;
    return [step.x * CELL + round * path.dx + cx + R * Math.cos(a), step.y * CELL + round * path.dy + cy + R * Math.sin(a)];
  };

  const canvas = document.createElement("canvas");
  canvas.setAttribute("aria-hidden", "true");
  const gl = canvas.getContext("webgl", { alpha: true, premultipliedAlpha: true, antialias: false, depth: false,
    stencil: false, powerPreference: "low-power" });
  if (!gl) return; // site.css's floor, still

  const racing = !reduce.matches && paths.length > 0
    && gl.getParameter(gl.MAX_FRAGMENT_UNIFORM_VECTORS) >= 2 * COLORS.length * DOTS + 16;
  const vs = "attribute vec2 p; void main(){ gl_Position = vec4(p, 0., 1.); }";
  const fs = `
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
uniform mat3 inv;      // the window (CSS pixels from its middle) back onto the floor
uniform vec2 view;     // the window, CSS pixels
uniform vec2 plane;    // the floor, CSS pixels
uniform float drift;   // how far the arcs have flown down the floor, 0 to ${TILE}
uniform sampler2D tile;
uniform vec4 dots[${COLORS.length * DOTS}];  // racers: x, y on the floor, radius, strength
uniform vec3 hues[${COLORS.length * DOTS}];
uniform int count;
void main(){
  vec2 s = vec2(gl_FragCoord.x, view.y - gl_FragCoord.y) - view * .5;
  vec3 q = inv * vec3(s, 1.);
  if (q.z <= 0.) discard; // past the horizon
  vec2 p = q.xy / q.z + plane * .5;
  if (p.x < 0. || p.y < 0. || p.x > plane.x || p.y > plane.y) discard;
  float a = clamp((p.y / plane.y - ${FOG[0]}) / ${(FOG[1] - FOG[0]).toFixed(2)}, 0., 1.)
    * texture2D(tile, vec2(p.x, p.y - drift) / ${TILE}.).a;
  if (a <= 0.) discard;
  // The gradient, at 135 degrees across the floor.
  float t = clamp(dot(p - plane * .5, vec2(.7071068)) / ((plane.x + plane.y) * .7071068) + .5, 0., 1.);
  vec3 c = mix(vec3(${[0x2b, 0x3f, 0x50].map((v) => (v / 255).toFixed(4))}), vec3(${[0x23, 0x2e, 0x2b].map((v) => (v / 255).toFixed(4))}), t);
  vec4 glow = vec4(0.);
  // Each racer: the nearest point on its line, with width, strength and color blended between the points, and a
  // soft edge that fades from its middle out.
  for (int r = 0; r < ${COLORS.length}; r++) {
    if (r * ${DOTS} >= count) break;
    float best = 0.;
    vec3 hue = vec3(0.);
    for (int j = 0; j < ${DOTS - 1}; j++) {
      vec4 d0 = dots[r * ${DOTS} + j], d1 = dots[r * ${DOTS} + j + 1];
      vec2 ab = d1.xy - d0.xy;
      float h = clamp(dot(p - d0.xy, ab) / max(dot(ab, ab), .0001), 0., 1.);
      float rad = mix(d0.z, d1.z, h);
      float k = mix(d0.w, d1.w, h) * (1. - smoothstep(rad * .2, rad + 3., distance(p, d0.xy + ab * h)));
      if (k > best) { best = k; hue = mix(hues[r * ${DOTS} + j], hues[r * ${DOTS} + j + 1], h); }
    }
    glow += vec4(hue * best, best); // racers added up, like light
  }
  glow = min(glow, 1.);
  gl_FragColor = vec4((glow.rgb + c * (1. - glow.a)) * a, a);
}`;
  const program = gl.createProgram();
  for (const [type, source] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.bindAttribLocation(program, 0, "p");
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return;
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW); // one triangle over it all
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  const at = (name) => gl.getUniformLocation(program, name);
  const u = { inv: at("inv"), view: at("view"), plane: at("plane"), drift: at("drift"), dots: at("dots"), hues: at("hues"),
    count: at("count") };
  const dots = new Float32Array(COLORS.length * DOTS * 4), hues = new Float32Array(COLORS.length * DOTS * 3);
  const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);

  // Where things are: the window, the floor, and the tilt (with the slide) taken back from the window onto the floor.
  // The tilt's matrix, flat on the floor, is a 3x3 one; its inverse takes a point in the window back onto the floor.
  let vw = 0, vh = 0, W = 0, H = 0, box = null, slideNow = null;
  const place = (slide) => {
    slideNow = slide;
    const m = new DOMMatrix(`translateY(${slide}px) ${TILT}`);
    const [a, b, c, d, e, f, g, i, k] = [m.m11, m.m21, m.m41, m.m12, m.m22, m.m42, m.m14, m.m24, m.m44];
    const inv = [e * k - f * i, c * i - b * k, b * f - c * e, f * g - d * k, a * k - c * g, c * d - a * f,
      d * i - e * g, b * g - a * i, a * e - b * d];
    gl.uniformMatrix3fv(u.inv, false, [inv[0], inv[3], inv[6], inv[1], inv[4], inv[7], inv[2], inv[5], inv[8]]);
    // The part of the floor in the window, for the racers: points round the window's edges taken back onto the
    // floor, leaving out those past the horizon or lost in the fog.
    const fog = FOG[1] * H, xs = [], ys = [];
    for (let j = 0; j <= 16; j++) {
      const f = j / 16;
      for (const [X, Y] of [[(f - 0.5) * vw, -vh / 2], [(f - 0.5) * vw, vh / 2], [-vw / 2, (f - 0.5) * vh], [vw / 2, (f - 0.5) * vh]]) {
        const w = inv[6] * X + inv[7] * Y + inv[8];
        if (w <= 0) continue; // past the horizon
        const x = (inv[0] * X + inv[1] * Y + inv[2]) / w + W / 2, y = (inv[3] * X + inv[4] * Y + inv[5]) / w + H / 2;
        if (y < fog) continue;
        xs.push(x); ys.push(y);
      }
    }
    box = xs.length ? { left: Math.max(0, Math.min(...xs)), right: Math.min(W, Math.max(...xs)), top: Math.max(fog, Math.min(...ys)),
      bottom: Math.min(H, Math.max(...ys)) } : null;
    if (!box || !(box.right > box.left && box.bottom > box.top)) box = { left: 0, right: W, top: fog, bottom: H };
  };
  const measure = () => {
    vw = canvas.clientWidth; vh = canvas.clientHeight; // CSS pixels: the floor is soft, and this keeps each frame cheap
    W = vw * OVER; H = vh * OVER;
    canvas.width = vw; canvas.height = vh;
    gl.viewport(0, 0, vw, vh);
    gl.uniform2f(u.view, vw, vh);
    gl.uniform2f(u.plane, W, H);
    place(slideNow ?? 0);
  };

  // The flight: how far the arcs have flown (0 to TILE) and how fast (0, 1 or HARD), easing between speeds over a
  // second. On the clock to begin with, so it carries on from page to page.
  let rate = speed(), from = rate, to = rate, rampAt = 0;
  let drift = ((Date.now() * (rate || 1)) % (FLY * 1000)) / (FLY * 1000) * TILE;
  const throttle = (next) => { from = rate; to = next; rampAt = performance.now(); wake(); };
  // The slide: where the floor is (eased over a second when motion's switched on or off on the page).
  const SETTLE = 1000;
  let easeFrom = 0, easeAt = -SETTLE;
  const slideFor = () => {
    const room = root.scrollHeight - innerHeight; // how far the page can scroll
    return room > 0 && !still() ? -(scrollY / room) * SLIDE * Math.min(1, room / 2500) : 0;
  };
  const ease = (t) => (t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2);

  const racers = COLORS.map((color, i) => {
    const path = paths[i % paths.length]; // a path each
    return { path, color: rgb(color), s: Math.random() * path.length, dir: Math.random() < 0.5 ? 1 : -1, ox: 0, oy: 0,
      placed: false };
  });
  const tiles = (span) => Math.max(1, Math.ceil(span / TILE)) * TILE; // a whole number of tiles: still the same path
  // Keep a racer in the window's part of the floor: off one side, it comes back in on the other (whole tiles over).
  const keep = (r, x, y) => {
    if (!r.placed) { // anywhere in it, to begin with
      r.ox += box.left - x + (((x - box.left) % TILE) + TILE) % TILE + Math.floor(Math.random() * tiles(box.right - box.left) / TILE) * TILE;
      r.oy += box.top - y + (((y - box.top) % TILE) + TILE) % TILE + Math.floor(Math.random() * tiles(box.bottom - box.top) / TILE) * TILE;
      r.placed = true;
      return;
    }
    if (x > box.right + TAIL) r.ox -= tiles(box.right - box.left + TAIL);
    else if (x < box.left - TAIL) r.ox += tiles(box.right - box.left + TAIL);
    if (y > box.bottom + TAIL) r.oy -= tiles(box.bottom - box.top + TAIL);
    else if (y < box.top - TAIL) r.oy += tiles(box.bottom - box.top + TAIL);
  };
  const WHITE = [1, 1, 1];
  const race = (dt) => {
    const flight = noDrift() ? speed() : rate; // 0 to 1, or up to HARD
    const pace = flight <= 1 ? flight : 1 + ((flight - 1) * (RACER_HARD - 1)) / (HARD - 1);
    if (!racing || pace <= 0 || root.classList.contains("fx-no-racers")) return 0; // fx-no-racers: debug panel
    const fade = Math.min(1, pace), tail = TAIL * Math.min(4, Math.sqrt(pace));
    let n = 0;
    for (const r of racers) {
      r.s += r.dir * SPEED * pace * dt;
      const [x, y] = point(r.path, r.s);
      keep(r, x + r.ox, y + r.oy + drift);
      // The tail: back along the path, cooling smoothly from white through the racer's color to nothing.
      for (let i = DOTS - 1; i >= 0; i--) {
        const t = i / (DOTS - 1), [px, py] = point(r.path, r.s - r.dir * t * tail);
        const w = Math.min(1, t / 0.3), white = 1 - w * w * (3 - 2 * w);
        dots.set([px + r.ox, py + r.oy + drift, 2.5 + 2 * (1 - t), fade * (1 - t) ** 1.6], n * 4);
        hues.set(r.color.map((c, k) => c + (WHITE[k] - c) * white), n * 3);
        n++;
      }
    }
    return n;
  };

  // Each frame: ease the speed and the slide, fly the arcs on, move the racers, draw. It sleeps while nothing moves
  // (still, or the floor switched off) and wakes when that changes.
  let frame = 0, last = 0, ready = false, shown = "";
  const draw = (now) => {
    frame = 0;
    const dt = last ? Math.min(0.1, (now - last) / 1000) : 0;
    last = now;
    if (!ready || hidden()) { last = 0; return; }
    const r = Math.min(1, (now - rampAt) / 1000);
    rate = from + (to - from) * ease(r);
    if (!noDrift()) drift = (drift + (dt * rate * TILE) / FLY) % TILE;
    const k = Math.min(1, (now - easeAt) / SETTLE), target = slideFor();
    const slide = k < 1 ? easeFrom + (target - easeFrom) * ease(k) : target;
    if (slide !== slideNow) place(slide);
    const count = race(dt);
    const look = `${drift} ${slideNow} ${vw}x${vh}`;
    if (count || look !== shown) { // drawn again only when something's moved
      shown = look;
      gl.uniform1f(u.drift, drift);
      if (count) { gl.uniform4fv(u.dots, dots); gl.uniform3fv(u.hues, hues); }
      gl.uniform1i(u.count, count);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    }
    if (rate > 0 || r < 1 || k < 1 || count) frame = requestAnimationFrame(draw);
    else last = 0;
  };
  const wake = () => { if (!frame) frame = requestAnimationFrame(draw); };

  // Motion switched on the page (Profile, motion.js; Hard Mode; the system setting): ease to the new speed and place.
  let wasStill = still(), wasSpeed = speed();
  const changed = () => {
    if (still() !== wasStill) { wasStill = still(); easeFrom = slideNow ?? 0; easeAt = performance.now(); }
    if (speed() !== wasSpeed) { wasSpeed = speed(); throttle(wasSpeed); }
    wake();
  };
  addEventListener("scroll", wake, { passive: true }); // the slide (asleep only when still, when it doesn't slide)
  addEventListener("resize", () => { if (ready) { measure(); wake(); } });
  document.addEventListener("mnv:page", wake); // a new page swapped in (pages.js): a new length
  document.addEventListener("mnv:fx", wake); // the debug panel (debug-fx.js)
  reduce.addEventListener("change", changed);
  new MutationObserver(changed).observe(root, { attributeFilter: ["class", "data-hard-ending"] });
  canvas.addEventListener("webglcontextlost", () => { ready = false; floor.classList.remove("gl"); canvas.remove(); });

  // The arcs: the tile drawn large (a power of two, so it repeats with mipmaps) for the shader to look up.
  const img = new Image();
  img.src = script.dataset.tile;
  img.decode().then(() => {
    const SIZE = 1024;
    const c = document.createElement("canvas");
    c.width = c.height = SIZE;
    c.getContext("2d").drawImage(img, 0, 0, SIZE, SIZE);
    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, c);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.REPEAT);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.generateMipmap(gl.TEXTURE_2D);
    const aniso = gl.getExtension("EXT_texture_filter_anisotropic"); // sharper where the floor is seen at a slant
    if (aniso) gl.texParameterf(gl.TEXTURE_2D, aniso.TEXTURE_MAX_ANISOTROPY_EXT, Math.min(8, gl.getParameter(aniso.MAX_TEXTURE_MAX_ANISOTROPY_EXT)));
    gl.clearColor(0, 0, 0, 0);
    floor.append(canvas);
    floor.classList.add("gl"); // site.css: the canvas instead of the masked floor
    measure();
    place(slideFor());
    ready = true;
    draw(performance.now());
  }, () => {}); // the tile didn't load: site.css's floor, still
})();
