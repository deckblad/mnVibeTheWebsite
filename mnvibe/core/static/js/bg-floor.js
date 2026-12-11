// The truchet floor (.bg-arcs, site.css) slides up the window as the page scrolls: at most SLIDE pixels over the
// whole page, less on shorter pages (all of it from about 2500px of scrolling), so its near edge never shows. Motion
// Off (<html class="no-motion">) or a system asking for reduced motion holds it still; switched on the page, it eases
// to its place over a second, like the logo.
// The arcs also fly: the texture drifts down the tilted plane (only the mask's arcs layer moves, not the plane or its
// fog), one 320px tile every FLY seconds, on the clock so it carries on from page to page. Held still, it slows to a
// stop over a second; let go, it picks up again. Hard Mode flies fifty times as fast, easing up to it and back the same.
// Light racers ride the floor's four endless paths (img/bg-arcs.svg, made by scripts/truchet_tile.py), one each, side to
// side across the floor: four bolides, a white-hot head cooling to one of the site's colors and a fading tail, drawn on a canvas inside the floor so its
// mask cuts them to the lines and its fog swallows them in the distance. They're fast, little blips going by, and
// keep to the part of the floor in the window; their speed follows the flight (the eases), but Hard Mode only makes
// them three times as fast (at fifty they'd be gone before anyone saw them), and they fade out as the flight stops.
// None for reduced motion.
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
  const TILE = 320;
  const fly = floor.animate([{ maskPosition: "0 0, 0 0" }, { maskPosition: `0 ${TILE}px, 0 0` }],
    { duration: FLY * 1000, iterations: Infinity });
  fly.playbackRate = wasSpeed || 1;
  fly.currentTime = (Date.now() * (wasSpeed || 1)) % (FLY * 1000);
  if (!wasSpeed) fly.pause();
  let ramp = 0;
  const throttle = (to) => { // ease the flight's speed to 0, 1 or HARD over a second
    cancelAnimationFrame(ramp);
    const from = fly.playState === "paused" ? 0 : fly.playbackRate, start = performance.now();
    if (to) { fly.playbackRate = from; fly.play(); race(); }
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

  // The racers. The tile's grid, row by row from the top left: "a" cells have arcs round their top-left and
  // bottom-right corners, "b" round the top-right and bottom-left (scripts/truchet_tile.py prints it).
  const GRID = "bbbbbaaabbbaaabaaabbbaaaaaaaaabaabbaaaababaababbababaababbabbabaaabbbaabbbaaaabbababababaaaaabbbabba";
  const N = 10, CELL = TILE / N, R = CELL / 2, ARC = (Math.PI * R) / 2;
  const TURN = { a: [3, 2, 1, 0], b: [1, 0, 3, 2] }; // sides 0 top, 1 right, 2 bottom, 3 left: the side each leads to
  const STEP = [[0, -1], [1, 0], [0, 1], [-1, 0]];
  const MID = [[R, 0], [CELL, R], [R, CELL], [0, R]]; // each side's middle, in its cell
  let racing = false, running = false, last = 0; // racers drawn at all (not for reduced motion); being drawn now
  const RACER_HARD = 3; // the racers' Hard Mode speed, against the flight's HARD
  const SPEED = 650, TAIL = 70, COLORS = ["#ef9762", "#ff6fa8", "#9fd880", "#7cc6f2"]; // px a second on the floor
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
  if (reduce.matches || !paths.length) return;
  const canvas = document.createElement("canvas");
  canvas.setAttribute("aria-hidden", "true");
  Object.assign(canvas.style, { position: "absolute", inset: "0", width: "100%", height: "100%" });
  floor.append(canvas);
  const pen = canvas.getContext("2d");
  const SCALE = 0.5; // the glow is soft anyway; the mask draws the lines' sharp edges
  let W = 0, H = 0, box = null;
  // The part of the floor in the window: the window's corners taken back through the tilt onto the floor (the
  // transform's matrix, flat on the floor, is a 3x3 one), no nearer than the fog lets anything be seen.
  const measure = () => {
    W = floor.offsetWidth; H = floor.offsetHeight;
    canvas.width = Math.round(W * SCALE); canvas.height = Math.round(H * SCALE);
    const m = new DOMMatrix(getComputedStyle(floor).transform);
    const h = [m.m11, m.m21, m.m41, m.m12, m.m22, m.m42, m.m14, m.m24, m.m44];
    const [a, b, c, d, e, f, g, i, k] = h;
    const inv = [e * k - f * i, c * i - b * k, b * f - c * e, f * g - d * k, a * k - c * g, c * d - a * f,
      d * i - e * g, b * g - a * i, a * e - b * d];
    const xs = [], ys = [];
    for (const [sx, sy] of [[0, 0], [innerWidth, 0], [0, innerHeight], [innerWidth, innerHeight]]) {
      const X = sx - innerWidth / 2, Y = sy - innerHeight / 2; // from the transform's origin, the window's middle
      const w = inv[6] * X + inv[7] * Y + inv[8];
      if (w <= 0) continue; // above the horizon
      xs.push((inv[0] * X + inv[1] * Y + inv[2]) / w + W / 2);
      ys.push((inv[3] * X + inv[4] * Y + inv[5]) / w + H / 2);
    }
    const fog = 0.3 * H; // site.css: the fog hides everything above 30% of the floor
    const whole = xs.length === 4; // all four corners on the floor (none past the horizon)
    box = { left: whole ? Math.max(0, Math.min(...xs)) : 0, right: whole ? Math.min(W, Math.max(...xs)) : W,
      top: whole ? Math.max(fog, Math.min(...ys)) : fog, bottom: Math.min(H, Math.max(...ys)) };
    if (!(box.right > box.left && box.bottom > box.top)) box = { left: 0, right: W, top: fog, bottom: H };
  };
  const tiles = (span) => Math.max(1, Math.ceil(span / TILE)) * TILE; // a whole number of tiles: still the same path
  const drift = () => ((fly.currentTime || 0) / (FLY * 1000)) * TILE; // the texture's flight so far
  const racers = COLORS.map((color, i) => {
    const path = paths[i % paths.length]; // a path each
    return { path, color, s: Math.random() * path.length, dir: Math.random() < 0.5 ? 1 : -1, ox: 0, oy: 0, placed: false };
  });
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
  const frame = (now) => {
    const flight = fly.playState === "paused" ? 0 : fly.playbackRate; // 0 to 1, or up to HARD
    const rate = flight <= 1 ? flight : 1 + ((flight - 1) * (RACER_HARD - 1)) / (HARD - 1);
    const dt = Math.min(0.1, (now - last) / 1000);
    last = now;
    pen.setTransform(SCALE, 0, 0, SCALE, 0, 0);
    pen.clearRect(0, 0, W, H);
    if (fly.playState === "paused") { running = false; return; } // stopped (not just starting up from 0)
    pen.globalCompositeOperation = "lighter";
    const fade = Math.min(1, rate), tail = TAIL * Math.min(4, Math.sqrt(rate)), down = drift();
    for (const r of racers) {
      r.s += r.dir * SPEED * rate * dt;
      let [x, y] = point(r.path, r.s);
      keep(r, x + r.ox, y + r.oy + down);
      // The tail: back along the path, cooling from white through the racer's color to nothing.
      for (let i = 12; i >= 0; i--) {
        const t = i / 12;
        [x, y] = point(r.path, r.s - r.dir * t * tail);
        pen.globalAlpha = fade * (1 - t) ** 1.6;
        pen.fillStyle = t < 0.12 ? "#fff" : r.color;
        pen.beginPath();
        pen.arc(x + r.ox, y + r.oy + down, 2.5 + 2 * (1 - t), 0, 2 * Math.PI);
        pen.fill();
      }
    }
    pen.globalAlpha = 1;
    requestAnimationFrame(frame);
  };
  racing = true;
  function race() {
    if (!racing || running || reduce.matches) return;
    running = true;
    last = performance.now();
    requestAnimationFrame(frame);
  }
  measure();
  addEventListener("resize", measure);
  if (wasSpeed) race();
})();
