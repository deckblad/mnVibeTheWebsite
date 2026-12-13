// The truchet floor (.bg-arcs, site.css), drawn with WebGL: smooth arcs (img/bg-arcs.svg) in a still blue-to-green
// gradient, tilted away so it vanishes towards the top left (TILT: rolled 3 degrees outside the perspective, pitched
// back 46 and yawed 6). It repeats without end to the sides and towards you; its far end (OVER times the window's
// size away) fades into a dark grey fog (FOG, HAZE) that carries on up to the horizon. One canvas fixed to the window: for each of its pixels a small shader works out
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
// and swallowed by the fog like the arcs. They're fast, little blips going by; one out of sight for a few seconds
// (AWAY) comes back somewhere else out of sight, heading into view (ENTER). Their speed follows the flight (the eases), but Hard Mode only makes them three times as fast (at fifty
// they'd be gone before anyone saw them), and they fade out as the flight stops. None for reduced motion.
(() => {
  const floor = document.querySelector(".bg-arcs");
  const script = document.currentScript;
  if (!floor || !script) return;
  const root = document.documentElement;
  const SLIDE = 80, FLY = 30, HARD = 50, TILE = 320;
  // The fog's dark blue-grey (r, g, b, and its strength at the far end and beyond, to the horizon) and how near it
  // reaches (a fraction of the floor).
  const HAZE = [22, 25, 34, 0.9], HAZE_TO = 0.75;
  // In Hard Mode the fog's blue grows stronger, so the colors turning (hard-motion.css's filter on the floor) turn it
  // too; a near grey would hardly change. Eased in and out with the speed.
  const HAZE_HARD = [26, 40, 66];
  const TILT = "rotateZ(3deg) perspective(880px) rotateX(46deg) rotateY(6deg)";
  const OVER = 2.2; // the plane's size against the window's, each way
  const FOG = [0.3, 0.46]; // the arcs: gone in the fog up to 30% of the plane from its far edge, clear from 46%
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
  const AWAY = 3, ENTER = [0.5, 2.5]; // racers: out of sight this long, they come back heading into sight soon
  const SATURATE = 1.35; // the racers' colors, this much more saturated than the palette
  const GAP = 14, HARD_TAIL = 4; // each racer drawn as a line through points GAP px apart along its tail; Hard
  // Mode's tails HARD_TAIL times as long (eased with the speed). How many points there's room for: set below.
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

  // Points a racer: as many as the graphics chip has room for (two uniforms each, a few left over), up to a long
  // Hard Mode tail's worth; at least 13 or no racers.
  const room = Math.floor((gl.getParameter(gl.MAX_FRAGMENT_UNIFORM_VECTORS) - 16) / (2 * COLORS.length));
  const DOTS = Math.max(2, Math.min(Math.ceil((TAIL * HARD_TAIL) / GAP) + 1, room));
  const racing = !reduce.matches && paths.length > 0 && room >= 13;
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
uniform vec3 haze;     // the fog's color (blue-grey, bluer in Hard Mode)
uniform sampler2D tile;
uniform vec4 dots[${COLORS.length * DOTS}];  // racers: x, y on the floor, radius, strength
uniform vec3 hues[${COLORS.length * DOTS}];
uniform int count;
uniform int per;   // points used a racer (its tail's length)
void main(){
  vec2 s = vec2(gl_FragCoord.x, view.y - gl_FragCoord.y) - view * .5;
  vec3 q = inv * vec3(s, 1.);
  // Past the horizon, or beyond the floor's far edge: all fog, so the floor fades into it up to the top. To the
  // sides and towards you the arcs just carry on (the tile repeats), however tall or wide the window.
  if (q.z <= 0.) { gl_FragColor = vec4(haze * ${HAZE[3]}, ${HAZE[3]}); return; }
  vec2 p = q.xy / q.z + plane * .5;
  if (p.y < 0.) { gl_FragColor = vec4(haze * ${HAZE[3]}, ${HAZE[3]}); return; }
  float depth = p.y / plane.y; // 0 at the far end
  float clear = clamp((depth - ${FOG[0]}) / ${(FOG[1] - FOG[0]).toFixed(2)}, 0., 1.);
  float a = clear * texture2D(tile, vec2(p.x, p.y - drift) / ${TILE}.).a;
  // The fog: a dark blue-grey haze, at its thickest where the arcs have faded out and on to the horizon, thinning towards
  // the near end.
  float h = ${HAZE[3]} * (1. - smoothstep(${FOG[0]}, ${HAZE_TO}, depth));
  if (a <= 0. && h <= 0.) discard;
  if (a <= 0.) { gl_FragColor = vec4(haze * h, h); return; } // fog only: no arcs, so no racers either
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
      if (j >= per - 1) break;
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
  gl_FragColor = vec4((glow.rgb + c * (1. - glow.a)) * a, a)
    + vec4(haze * h, h) * (1. - a);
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
    count: at("count"), per: at("per"), haze: at("haze") };
  const dots = new Float32Array(COLORS.length * DOTS * 4), hues = new Float32Array(COLORS.length * DOTS * 3);
  const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);

  // Where things are: the window, the floor, and the tilt (with the slide) taken back from the window onto the floor.
  // The tilt's matrix, flat on the floor, is a 3x3 one; its inverse takes a point in the window back onto the floor.
  let vw = 0, vh = 0, W = 0, H = 0, box = null, slideNow = null, fwd = null;
  const place = (slide) => {
    slideNow = slide;
    const m = new DOMMatrix(`translateY(${slide}px) ${TILT}`);
    const [a, b, c, d, e, f, g, i, k] = [m.m11, m.m21, m.m41, m.m12, m.m22, m.m42, m.m14, m.m24, m.m44];
    const inv = [e * k - f * i, c * i - b * k, b * f - c * e, f * g - d * k, a * k - c * g, c * d - a * f,
      d * i - e * g, b * g - a * i, a * e - b * d];
    gl.uniformMatrix3fv(u.inv, false, [inv[0], inv[3], inv[6], inv[1], inv[4], inv[7], inv[2], inv[5], inv[8]]);
    fwd = [a, b, c, d, e, f, g, i, k];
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
    box = xs.length ? { left: Math.min(...xs), right: Math.max(...xs), top: Math.max(fog, Math.min(...ys)),
      bottom: Math.max(...ys) } : null;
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
    // How far the page can scroll, against the floor's height, not the window's: a phone's address bar coming and
    // going changes the window's, and would move the floor.
    const room = root.scrollHeight - vh;
    return room > 0 && !still() ? -Math.min(1, scrollY / room) * SLIDE * Math.min(1, room / 2500) : 0;
  };
  const ease = (t) => (t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2);

  // More saturated than the palette: each channel pushed away from the color's grey.
  const vivid = (c) => { const grey = (c[0] + c[1] + c[2]) / 3; return c.map((v) => Math.min(1, Math.max(0, grey + (v - grey) * SATURATE))); };
  const racers = COLORS.map((color, i) => {
    const path = paths[i % paths.length]; // a path each
    return { path, color: vivid(rgb(color)), s: 0, dir: 1, ox: 0, oy: 0, away: 0, placed: false };
  });
  // Is a point on the floor in sight: in the window, and not lost in the fog?
  const inSight = (x, y) => {
    if (y < FOG[1] * H) return false;
    const X = x - W / 2, Y = y - H / 2, w = fwd[6] * X + fwd[7] * Y + fwd[8];
    if (w <= 0) return false;
    return Math.abs((fwd[0] * X + fwd[1] * Y + fwd[2]) / w) <= vw / 2 && Math.abs((fwd[3] * X + fwd[4] * Y + fwd[5]) / w) <= vh / 2;
  };
  // Put a racer somewhere on its path, moved by whole tiles (so it's still on the arcs): always out of sight, to
  // begin with too, but heading into it within ENTER seconds, the floor's own flow (``flow``, px a
  // second towards you) counted, so in Hard Mode they start far back in the fog and are carried into sight.
  const spawn = (r, pace, flow, tail) => {
    const reach = (SPEED * pace + flow) * ENTER[1];
    for (let tries = 0; tries < 80; tries++) {
      const s = Math.random() * r.path.length * 8, dir = Math.random() < 0.5 ? 1 : -1, [x0, y0] = point(r.path, s);
      const tx = box.left - reach + Math.random() * (box.right - box.left + 2 * reach);
      const ty = box.top - reach + Math.random() * (box.bottom - box.top + 2 * reach);
      const ox = Math.round((tx - x0) / TILE) * TILE, oy = Math.round((ty - y0 - drift) / TILE) * TILE;
      const at = (t) => { const [x, y] = point(r.path, s + dir * SPEED * pace * t); return inSight(x + ox, y + oy + drift + flow * t); };
      const seen = (back) => { const [x, y] = point(r.path, s - dir * back); return inSight(x + ox, y + oy + drift); };
      if ([0, 0.25, 0.5, 0.75, 1].some((f) => seen(f * tail))) continue; // none of it in sight yet, tail too
      if (![0.25, 0.5, 0.75, 1].some((f) => at(ENTER[0] + (ENTER[1] - ENTER[0]) * f))) continue;
      Object.assign(r, { s, dir, ox, oy, away: 0, placed: true });
      return;
    }
    // Nowhere found (a tiny window): anywhere near, as before.
    const [x0, y0] = point(r.path, r.s);
    Object.assign(r, { ox: Math.round((box.left - x0) / TILE) * TILE, oy: Math.round((box.top - y0 - drift) / TILE) * TILE, away: 0, placed: true });
  };
  // Out of sight for AWAY seconds: it times out and comes back somewhere else.
  const keep = (r, x, y, dt, pace, flow, tail) => {
    if (!r.placed) { spawn(r, pace, flow, tail); return; }
    r.away = inSight(x, y) ? 0 : r.away + dt;
    if (r.away > AWAY / Math.max(1, pace)) spawn(r, pace, flow, tail); // sooner the faster they go (Hard Mode)
  };
  const WHITE = [1, 1, 1];
  const race = (dt) => {
    const flight = noDrift() ? speed() : rate; // 0 to 1, or up to HARD
    const pace = flight <= 1 ? flight : 1 + ((flight - 1) * (RACER_HARD - 1)) / (HARD - 1);
    if (!racing || pace <= 0 || root.classList.contains("fx-no-racers")) return 0; // fx-no-racers: debug panel
    // The tail: shorter as the racers slow to a stop, HARD_TAIL times as long at Hard Mode's speed, eased between.
    const hard = Math.min(1, Math.max(0, (pace - 1) / (RACER_HARD - 1)));
    const fade = Math.min(1, pace), tail = Math.min(TAIL * (pace < 1 ? Math.sqrt(pace) : 1 + (HARD_TAIL - 1) * hard),
      (DOTS - 1) * GAP * 1.5); // with little room for points, no longer than they can follow the arcs
    const per = Math.max(2, Math.min(DOTS, Math.ceil(tail / GAP) + 1)), head = Math.min(1, 0.15 * TAIL / tail);
    const flow = noDrift() ? 0 : (rate * TILE) / FLY; // how fast the floor carries them, px a second
    let n = 0;
    racers.forEach((r, ri) => {
      r.s += r.dir * SPEED * pace * dt;
      const [x, y] = point(r.path, r.s);
      keep(r, x + r.ox, y + r.oy + drift, dt, pace, flow, tail);
      // Back along the path from the head, cooling smoothly from white (its first 30px or so) through the racer's
      // color to nothing.
      for (let i = 0; i < per; i++) {
        const t = i / (per - 1), [px, py] = point(r.path, r.s - r.dir * t * tail);
        const w = Math.min(1, t / head), white = 1 - w * w * (3 - 2 * w), at = ri * DOTS + i;
        dots.set([px + r.ox, py + r.oy + drift, 2.5 + 2 * (1 - t), fade * (1 - t) ** 1.6], at * 4);
        hues.set(r.color.map((c, k) => c + (WHITE[k] - c) * white), at * 3);
      }
      n = (ri + 1) * DOTS;
    });
    gl.uniform1i(u.per, per);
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
    if (!noDrift()) {
      const next = drift + (dt * rate * TILE) / FLY;
      drift = next % TILE;
      if (next >= TILE) for (const r of racers) r.oy += TILE; // the arcs start round again; the racers carry on
    }
    const k = Math.min(1, (now - easeAt) / SETTLE), target = slideFor();
    const slide = k < 1 ? easeFrom + (target - easeFrom) * ease(k) : target;
    if (slide !== slideNow) place(slide);
    const count = race(dt);
    const tint = Math.min(1, Math.max(0, (rate - 1) / (HARD - 1))); // 0 normally, 1 at Hard Mode's speed
    const haze = HAZE.slice(0, 3).map((v, i) => (v + (HAZE_HARD[i] - v) * tint) / 255);
    const look = `${drift} ${slideNow} ${vw}x${vh} ${tint}`;
    if (count || look !== shown) { // drawn again only when something's moved
      shown = look;
      gl.uniform1f(u.drift, drift);
      gl.uniform3fv(u.haze, haze);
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
  // Only a real change of size: not a phone's address bar, which the floor's height (site.css) doesn't follow.
  addEventListener("resize", () => {
    if (ready && (canvas.clientWidth !== vw || canvas.clientHeight !== vh)) { measure(); wake(); }
  });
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
