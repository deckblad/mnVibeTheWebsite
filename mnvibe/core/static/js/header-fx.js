// Logo thump (site.css, logo-thump): a new direction and strength for every beat, so it doesn't repeat.
// The logo grows on wide screens, but it shakes by the same number of pixels on screen at any size:
// zoom and turn are measured against its smallest size (17rem), so they scale down as it grows.
(() => {
  const root = document.documentElement;
  const logo = document.querySelector("header .logo");
  if (!logo) return;
  const thumping = [logo, document.querySelector(".logo-shadow")].filter(Boolean); // the shadow thumps with it
  const moving = [logo.closest("header > p"), document.querySelector(".logo-shadow")].filter(Boolean); // Hard Mode's bounce
  // The float (site.css): five wrappers round the logo and five round its shadow, each a plain transform the graphics
  // chip animates. Hard Mode floats the holders instead (hard-motion.css), with its bigger turns. Both run on one
  // clock (floatStart), so switching between them doesn't jump.
  const wrappers = [...document.querySelectorAll(":is(header > p:first-child, .logo-shadow) :is(.fl-x, .fl-y, .fl-z, .fl-yaw, .fl-roll)")];
  const STILL = { "fl-yaw": "perspective(700px) rotateY(16deg)", "fl-roll": "rotate(-5deg)" }; // where each rests
  const FLOATS = /^(fl-(x|y|z|yaw|roll)|float-(x|y|z|yaw|roll|pitch))$/;
  const floats = () => [...wrappers, ...moving].flatMap((el) => el.getAnimations().filter((a) => FLOATS.test(a.animationName || "")));
  const startOf = (a) => a.startTime ?? document.timeline.currentTime - (a.currentTime || 0);
  let floatStart = null;
  const clock = () => { const a = floats()[0]; floatStart = a ? startOf(a) : null; };
  const inStep = () => { if (floatStart !== null) floats().forEach((a) => { a.startTime = floatStart; }); };
  // Hard Mode's stylesheet may still be loading: in step as soon as its float has started.
  const inStepSoon = (tries = 180) => {
    if (moving[0]?.getAnimations().some((a) => a.animationName === "float-x")) inStep();
    else if (tries) requestAnimationFrame(() => inStepSoon(tries - 1));
  };
  clock();
  let calmed = [];
  const top = document.querySelector(".site-top") || root;
  const between = (low, high) => low + Math.random() * (high - low);
  const side = () => (Math.random() < 0.5 ? -1 : 1);
  const off = () => root.classList.contains("no-motion"); // Account > Profile: motion off (CSS stops the thump)
  const moves = () => matchMedia("(prefers-reduced-motion: no-preference)").matches;
  // Hard Mode (css/hard-motion.css), on now; or just switched off (base.html or motion.js keeps its styles a
  // moment), winding down from where it was.
  let hard = root.classList.contains("hard-motion") && !("hardEnding" in root.dataset);
  let ending = false;
  // How far the wind-down has come, 0 to 1 over CALM milliseconds: a quick suck back, speeding up as it goes.
  const CALM = 1000;
  let calmFrom = 0;
  const calm = () => {
    const t = Math.min(1, (performance.now() - calmFrom) / CALM);
    return t * t * t;
  };
  // Hard Mode shakes everything half as hard again; winding down, the logo eases back to its usual shake (or to
  // none, for Off) and the sway fades to nothing.
  const SHAKE = () => (ending ? 1.5 + ((off() ? 0 : 1) - 1.5) * calm() : hard ? 1.5 : 1);
  const SWAY = () => (ending ? 1.5 * (1 - calm()) : 1.5);
  const beat = () => {
    const smallest = 17 * parseFloat(getComputedStyle(root).fontSize);
    const size = Math.min(1, smallest / logo.offsetWidth); // 1 at the smallest size, less as it grows
    const strength = between(0.6, 1) * SHAKE(); // some beats land softer than others
    // Zoom and turn move more pixels on a bigger logo, so they shrink by its size; the jolt is in pixels already.
    const thump = {
      "--thump-s": (1 + 0.04 * strength * size).toFixed(4),
      "--thump-x": `${(side() * between(1, 2.5) * strength).toFixed(2)}px`,
      "--thump-y": `${(side() * between(0.5, 1.5) * strength).toFixed(2)}px`,
      "--thump-r": `${(side() * between(0.3, 0.8) * strength * size).toFixed(2)}deg`,
    };
    thumping.forEach((el) => Object.entries(thump).forEach(([name, value]) => el.style.setProperty(name, value)));
  };
  // Switched to Off: the glass logo's float and thump ease down to its still place in a second, then stop. site.css
  // keeps them running while html[data-calming], scaled by --moving (1 down to 0).
  let settling = 0;
  const unsettle = () => {
    cancelAnimationFrame(settling);
    settling = 0;
    calmed.forEach((a) => a.cancel());
    calmed = [];
    delete root.dataset.calming;
    root.style.removeProperty("--moving");
  };
  const settle = (ease, easing) => {
    unsettle();
    if (!moves()) return;
    root.dataset.calming = "";
    // The wrappers glide from where they are to their still places (Hard Mode's holders use --moving instead).
    if (!root.classList.contains("hard-motion")) {
      calmed = wrappers.map((el) => el.animate([{ transform: getComputedStyle(el).transform },
        { transform: STILL[el.className] || "none" }], { duration: CALM, easing, fill: "forwards" }));
    }
    const from = performance.now();
    const step = (now) => {
      const t = Math.min(1, (now - from) / CALM);
      root.style.setProperty("--moving", (1 - ease(t)).toFixed(4));
      if (t < 1) settling = requestAnimationFrame(step);
      else unsettle();
    };
    root.style.setProperty("--moving", "1");
    settling = requestAnimationFrame(step);
  };
  // Hard Mode: the page's main parts sway on the same beat, each its own way, new every beat.
  // Big parts (the content cards, the menu bar) move less than small ones, so nothing swings far.
  const parts = () => (hard || ending
    ? [...document.querySelectorAll("header, main, .main-menu, .sys-id, .header-tools, main h1, main > p, main [role=alert], .content-card, .list-filter, .queue-controls, .row, footer")]
    : []);
  let swaying = parts();
  const sway = () => {
    for (const part of swaying) {
      const big = (part.offsetWidth > 600 ? 0.5 : 1) * SWAY();
      part.style.setProperty("--sway-s", (1 + between(0.003, 0.012) * big).toFixed(4));
      part.style.setProperty("--sway-x", `${(side() * between(0.8, 2.5) * big).toFixed(2)}px`);
      part.style.setProperty("--sway-y", `${(side() * between(0.5, 2) * big).toFixed(2)}px`);
      part.style.setProperty("--sway-r", `${(side() * between(0.15, 0.6) * big).toFixed(2)}deg`);
    }
  };
  // A new page swapped in (pages.js): its parts join the sway, started on the logo's beat rather than from now.
  document.addEventListener("mnv:page", () => {
    swaying = parts();
    sway();
    const thump = logo.getAnimations().find((a) => a.animationName === "logo-thump");
    if (!thump || thump.startTime === null) return;
    for (const part of [document.querySelector("main"), document.querySelector("body > footer")].filter(Boolean)) {
      for (const a of part.getAnimations({ subtree: true })) {
        if (a.animationName === "beat-sway") a.startTime = thump.startTime;
      }
    }
  });
  beat();
  sway();
  logo.addEventListener("animationiteration", () => { beat(); sway(); });

  // Hard Mode: the glass logo bounces round the window at a steady speed, like an old DVD player's logo, turning
  // back off each edge. It's moved from its place in the header (the header stays put at the top of the window), and
  // it carries on from page to page where it was, going the same way.
  const SPEED = 140; // pixels a second
  let kept = null;
  try { kept = JSON.parse(sessionStorage.getItem("hard-dvd")); } catch (e) {}
  let x = 0, y = 0, vx = 0, vy = 0, bouncing = false, then = 0, shownX = null, shownY = null, shownDrawer = 0, began = 0;
  // How far the header is slid up right now (menu.js), mid-slide included.
  const drawerNow = () => -parseFloat(getComputedStyle(top).translate.split(" ")[1]) || 0;
  // Starting from its place in the header while the page has slid the header away, it doesn't pop down into the
  // window: it eases down onto it over ARRIVE ms (its place counts less and less of the header's slide).
  const ARRIVE = 1000;
  let arriving = 0;
  const bounce = (now) => {
    if (!bouncing) return;
    const dt = Math.min(0.1, (now - then) / 1000);
    then = now;
    // It eases into its speed over the first 3 seconds of Hard Mode (when that began is kept for the session), so
    // it slowly leaves its place in the header; on later pages it's already at speed.
    const t = Math.min(1, (Date.now() - began) / 3000), ease = t * t * (3 - 2 * t);
    x += vx * dt * ease;
    y += vy * dt * ease;
    // Where the glass shows, turned and all, moved on to where it's going; it turns back where its own edge meets
    // the window's (the scrollbar not counted).
    const a = arriving ? Math.min(1, (now - arriving) / ARRIVE) : 1;
    if (a === 1) arriving = 0;
    const drawer = drawerNow() * a * a * (3 - 2 * a);
    if (shownX !== null) {
      // It bounces round the window, not the header: when the page slides the header away (menu.js), the glass
      // stays where it was in the window (moved back down by as much), so that move isn't counted here either.
      const glass = logo.getBoundingClientRect(), dx = x - shownX, dy = y - shownY + drawer - shownDrawer;
      const width = root.clientWidth, height = root.clientHeight;
      if (glass.left + dx < 0) { x -= glass.left + dx; vx = Math.abs(vx); }
      else if (glass.right + dx > width) { x -= glass.right + dx - width; vx = -Math.abs(vx); }
      if (glass.top + dy < 0 && !arriving) { y -= glass.top + dy; vy = Math.abs(vy); } // still coming down: not yet
      else if (glass.bottom + dy > height) { y -= glass.bottom + dy - height; vy = -Math.abs(vy); }
    }
    for (const el of moving) {
      el.style.setProperty("--dvd-x", `${x.toFixed(1)}px`);
      el.style.setProperty("--dvd-y", `${(y + drawer).toFixed(1)}px`);
    }
    shownX = x;
    shownY = y;
    shownDrawer = drawer;
    requestAnimationFrame(bounce);
  };
  const startBounce = (from) => {
    if (bouncing || !moves()) return;
    ({ x = 0, y = 0, vx = SPEED * side(), vy = SPEED * 0.75 * side() } = from || {});
    began = +sessionStorage.getItem("hard-since") || Date.now();
    then = performance.now();
    arriving = !from && drawerNow() > 0 ? then : 0; // from the header, slid away
    shownX = null;
    bouncing = true;
    requestAnimationFrame(bounce);
  };
  addEventListener("pagehide", () => {
    if (!bouncing) return;
    try { sessionStorage.setItem("hard-dvd", JSON.stringify({ x, y, vx, vy })); } catch (e) {}
  });

  // Winding down, in a second: the colors snap back from wherever they'd turned to (the short way round), the soft
  // focus clears, the logo glides home into the header and its tilt settles, and the stripe slows to its usual pace.
  // Then Hard Mode's class and styles go.
  let fading = [], done = 0;
  const finish = () => {
    clearTimeout(done);
    ending = false;
    swaying = parts();
    fading.forEach((a) => a.cancel());
    fading = [];
    for (const el of moving) { el.style.removeProperty("--dvd-x"); el.style.removeProperty("--dvd-y"); }
    if (hard) return; // Hard Mode is back on (motion.js): it keeps its styles and starts again
    root.classList.remove("hard-motion");
    delete root.dataset.hardEnding;
    document.querySelector("link[data-hard-ending]")?.remove();
    getComputedStyle(root).color; // let the stripe take its usual 15s loop, then put its pace back to normal
    inStep(); // the wrappers' float, carrying on from Hard Mode's
    document.getAnimations().find((a) => a.animationName === "stripe-slide")?.updatePlaybackRate(1);
    for (const name of [...root.style]) if (name === "--since" || name.startsWith("--turn-")) root.style.removeProperty(name);
    try { ["hard-since", "hard-turns", "hard-dvd"].forEach((k) => sessionStorage.removeItem(k)); } catch (e) {}
  };
  const windDown = () => {
    bouncing = false;
    hard = false;
    ending = true;
    calmFrom = performance.now();
    swaying = parts();
    if (!moves()) { finish(); return; } // nothing was moving: just switch
    if (off()) settle((t) => t * t * t, "cubic-bezier(0.32, 0, 0.67, 0)"); // as calm()
    const timing = { duration: CALM, easing: "cubic-bezier(0.32, 0, 0.67, 0)", fill: "forwards" }; // as calm()
    const now = getComputedStyle(root), from = {}, to = {};
    for (const name of [..."abcdef"].flatMap((g) => [`--hue-${g}`, `--lit-${g}`, `--sat-${g}`]).concat("--tint", "--soft")) {
      const value = parseFloat(now.getPropertyValue(name)) || 0;
      from[name] = value;
      // Hues to the nearest whole turn (the short way round); lightness, saturation, tint and blur back to 0. (Rounding
      // those down too sent a lightness or saturation just below 0 to -360: a black flash on the way out.)
      if (!name.startsWith("--hue")) to[name] = 0;
      else to[name] = value % 360 > 180 ? 360 * Math.ceil(value / 360) : 360 * Math.floor(value / 360);
    }
    fading = [root.animate([from, to], timing)];
    for (const el of moving) {
      const turned = getComputedStyle(el);
      fading.push(el.animate([
        { "--yaw-by": turned.getPropertyValue("--yaw-by"), "--roll-by": turned.getPropertyValue("--roll-by"),
          "--pitch-by": turned.getPropertyValue("--pitch-by") },
        { "--yaw-by": "3deg", "--roll-by": "2deg", "--pitch-by": "0deg" }], timing));
    }
    const fromX = x, fromY = y;
    const home = () => {
      if (!ending) return;
      const left = 1 - calm();
      for (const el of moving) {
        el.style.setProperty("--dvd-x", `${(fromX * left).toFixed(1)}px`);
        // Home is its place in the header, wherever the header is now (slid away, or sliding): no jump.
        el.style.setProperty("--dvd-y", `${((fromY + drawerNow()) * left).toFixed(1)}px`);
      }
      const stripe = document.getAnimations().find((a) => a.animationName === "stripe-slide");
      stripe?.updatePlaybackRate(1 - 0.875 * calm()); // down to an eighth: Hard Mode's 1.875s loop, slowed to 15s
      if (left > 0) requestAnimationFrame(home);
    };
    requestAnimationFrame(home);
    done = setTimeout(finish, CALM + 50);
  };

  // Account > Profile, saved in place (motion.js): Hard Mode on starts the bounce from the header; off winds it down.
  document.addEventListener("mnv:motion", ({ detail: { from, to } }) => {
    if (to !== "off") unsettle(); // back on mid-way: it carries on moving from where it was
    else if (from === "normal") settle((t) => t * t * (3 - 2 * t), "ease-in-out");
    if (from === "off") requestAnimationFrame(clock); // floating again from its still place: a new clock
    if (to === "hard") {
      hard = true; // first, so finish() keeps Hard Mode's styles
      if (ending) finish(); // still winding down from before: start again from the header
      swaying = parts();
      startBounce(null);
      inStepSoon(); // Hard Mode's float carries on from the wrappers'

    } else if (from === "hard") {
      windDown();
    }
    beat();
    sway();
  });

  if ("hardEnding" in root.dataset) {
    ({ x = 0, y = 0 } = kept || {});
    windDown();
  } else if (hard) {
    startBounce(kept);
  }
})();

// Header background: pink hot dogs turn, zoom and drift (a rotozoom), drawn with WebGL on a canvas
// behind the header's fade. The hot dog is drawn once into a small repeating texture; the turn, zoom
// and drift are worked out once a frame here, not once a pixel.
// It runs on the clock, not on the time since the page opened, so on the next page it carries on where it was.
// Without WebGL, or when the visitor asks for less motion, the header keeps its still CSS hot dogs.
(() => {
  const script = document.currentScript;
  const header = document.querySelector("header");
  const motion = window.matchMedia("(prefers-reduced-motion: no-preference)");
  if (!header || !script?.dataset.tile || !window.WebGLRenderingContext) return;
  const root = document.documentElement;
  const off = () => root.classList.contains("no-motion"); // Account > Profile: motion graphics off
  const hardOn = () => root.classList.contains("hard-motion") && !("hardEnding" in root.dataset);
  // Hard Mode: how far into its extremes, 0 to 1. It builds up over Hard Mode's first 3 seconds (like the logo's
  // bounce) and drops back in about a second when it's switched off (the wind-down), to the usual rotozoom, or for
  // Off to the still hot dogs.
  let wild = 0;
  try {
    const since = +sessionStorage.getItem("hard-since");
    wild = "hardEnding" in root.dataset ? 1 : hardOn() && since ? Math.min(1, (Date.now() - since) / 3000) : 0;
  } catch (e) { /* no session storage */ }
  let spun = 0, before = 0; // Hard Mode's extra spin, added up frame by frame
  // Switched to Off: how far it has eased into the still hot dogs (site.css), 0 to 1, in about a second (its turn in 3); then the
  // canvas goes and the still ones underneath match it. Back out of Off, it eases into its usual motion over 3 seconds.
  let calm = off() && !("hardEnding" in root.dataset) ? 1 : 0;
  let calmTurn = calm; // the turn, slower: 3 seconds each way
  // Where it's easing to (the still angle and place), picked once the short way round, so it can't jump a turn or a cell.
  let turnTo = null, driftTo = null;
  // Back out of Off: the turn and the drift start again from where they stood still, carrying on from there rather
  // than catching up with the clock (which kept going, many turns on, and spun it wildly). How far they're shifted
  // from the clock is kept for the session, so the next page carries on from the same place.
  let shift = { turn: 0, dx: 0, dy: 0 };
  try { shift = { ...shift, ...JSON.parse(sessionStorage.getItem("roto-shift")) }; } catch (e) { /* none yet */ }
  const wrap = (d, period) => ((d % period) + 1.5 * period) % period - period / 2; // the shorter way round

  const canvas = document.createElement("canvas");
  canvas.className = "header-fx";
  canvas.setAttribute("aria-hidden", "true");
  const gl = canvas.getContext("webgl", {
    alpha: false, antialias: false, depth: false, stencil: false, powerPreference: "low-power",
  });
  if (!gl) return;

  // The still pattern (img/header-hot-dogs.svg): a 16px hot dog in each 24px cell, turned -33deg,
  // a deeper pink (#ff4a9a) at 30% on dark violet.
  const CELL = 24, DOG = 16, TILE = 256, BASE_ANGLE = -33 * Math.PI / 180;
  const ZOOM_OUT = 1 + 2 / 3 * 0.8, ZOOM_IN = 1 / (3 * 1.2 * 1.5); // the test's range: out 80% as far, in 80% further
  const ZOOM_MID = (ZOOM_OUT + ZOOM_IN) / 2, ZOOM_SWING = (ZOOM_OUT - ZOOM_IN) / 2;
  const vs = "attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}";
  const fs = `
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
uniform vec2 centre;     // middle of the canvas, device pixels
uniform mat2 turn;       // turn and zoom, device pixels to pattern cells
uniform vec2 drift;      // pattern cells, kept within one cell
uniform sampler2D tile;  // one cell: the hot dog's shape in the alpha
void main(){
  float a = .30 * texture2D(tile, turn * (gl_FragCoord.xy - centre) + drift).a;
  gl_FragColor = vec4(mix(vec3(.0784, .0706, .0980), vec3(1., .2902, .6039), a), 1.);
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

  // One triangle that covers the whole canvas (cheaper than a two-triangle square).
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  const at = (name) => gl.getUniformLocation(program, name);
  const uCentre = at("centre"), uTurn = at("turn"), uDrift = at("drift");

  // The texture: one cell with the hot dog in the middle, repeating, with smaller copies (mipmaps)
  // so it stays smooth when zoomed out. Flipped, because WebGL counts rows from the bottom.
  const loadTile = async () => {
    const img = new Image();
    img.src = script.dataset.tile;
    await img.decode();
    const cell = document.createElement("canvas");
    cell.width = cell.height = TILE;
    const size = TILE * DOG / CELL;
    cell.getContext("2d").drawImage(img, (TILE - size) / 2, (TILE - size) / 2, size, size);
    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, cell);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.generateMipmap(gl.TEXTURE_2D);
  };

  let ratio = 1, frame = 0, last = 0;
  // A new canvas size wipes the canvas, and the next frame is a tick away: redraw at once (resize
  // observers run before the browser paints), or each step of a window resize shows a blank frame.
  const resize = () => {
    ratio = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.round(canvas.clientWidth * ratio), h = Math.round(canvas.clientHeight * ratio);
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
      gl.viewport(0, 0, w, h);
      gl.uniform2f(uCentre, w / 2, h / 2);
      if (frame) render(last);
    }
  };

  const render = (ms) => {
    const dt = before ? Math.min(0.1, (ms - before) / 1000) : 0;
    before = ms;
    last = ms;
    const resuming = calm >= 1 && calmTurn >= 1 && !off(); // stood still till now
    wild = hardOn() ? Math.min(1, wild + dt / 3) : Math.max(0, wild - dt);
    const w = wild * wild * (3 - 2 * wild); // eased
    calm = off() ? Math.min(1, calm + dt) : Math.max(0, calm - dt / 3);
    calmTurn = off() ? Math.min(1, calmTurn + dt / 3) : Math.max(0, calmTurn - dt / 3);
    const k = calm * calm * (3 - 2 * calm), kTurn = calmTurn * calmTurn * (3 - 2 * calmTurn); // eased
    const t = (performance.timeOrigin + ms) / 1000; // clock seconds, the same moment on every page
    // Zooming between 0.65 and 5.4 times the still hot dogs' size (zoom is pattern pixels per screen pixel, so
    // 1.533 is the smallest and 0.185 the biggest), in and out every 10.5 seconds. Turning at a speed that drifts smoothly between about 1.1 radians a
    // second one way and 0.8 the other (two slow waves, neither tied to the zoom's); the angle is that speed
    // added up, worked out from the clock. Drifting right and bobbing up and down.
    // Hard Mode on top, by w: a spin up to about 5.5 radians a second either way, reversing as it goes; a second,
    // slower zoom taking it about four times further in and up to 1.6 times further out; and sweeps hundreds of
    // pixels left and right, up and down.
    spun += w * (4 * Math.sin(0.19 * t) + 1.5 * Math.sin(0.53 * t + 2)) * dt;
    const spin = 0.15 * t - 0.6 / 0.13 * Math.cos(0.13 * t) - 0.35 / 0.047 * Math.cos(0.047 * t + 1);
    let angle = BASE_ANGLE + spin + spun + shift.turn; // not wrapped, so easing to still never jumps a turn
    let zoom = (ZOOM_MID + ZOOM_SWING * Math.sin(t * 0.6)) * Math.exp(w * (0.95 * Math.sin(0.41 * t + 2) - 0.45));
    const sweepX = w * 900 * Math.sin(0.27 * t), sweepY = w * 700 * Math.sin(0.35 * t + 1);
    let dx = (t * 12.8 + sweepX) / CELL + shift.dx, dy = (Math.sin(t * 0.5) * 32 + sweepY) / CELL + shift.dy;
    // Off's still hot dogs, lined up with the header's top left corner: where the drift stands still.
    const bc = Math.cos(BASE_ANGLE), bs = Math.sin(BASE_ANGLE);
    const hx = canvas.width / 2, hy = -canvas.height / 2; // from the top left corner to the middle, device pixels
    const stillX = (bc * hx - bs * hy) / (ratio * CELL), stillY = (bs * hx + bc * hy) / (ratio * CELL);
    if (resuming) {
      shift = { turn: shift.turn + BASE_ANGLE - angle, dx: shift.dx + stillX - dx, dy: shift.dy + stillY - dy };
      try { sessionStorage.setItem("roto-shift", JSON.stringify(shift)); } catch (e) { /* this page only */ }
      angle = turnTo = BASE_ANGLE;
      dx = stillX; dy = stillY;
      driftTo = [stillX, stillY];
    }
    if (kTurn <= 0) turnTo = null;
    if (k <= 0) driftTo = null;
    if (k > 0 || kTurn > 0) {
      // Easing into Off's still hot dogs: turned -33deg, still size, lined up with the header's top left corner.
      if (turnTo === null) turnTo = angle + wrap(BASE_ANGLE - angle, 2 * Math.PI);
      angle += kTurn * (turnTo - angle);
      zoom = Math.exp((1 - k) * Math.log(zoom));
      if (k > 0 && driftTo === null) {
        driftTo = [dx + wrap(stillX - dx, 1), dy + wrap(stillY - dy, 1)];
      }
      if (k > 0) {
        dx += k * (driftTo[0] - dx);
        dy += k * (driftTo[1] - dy);
      }
    }
    zoom /= ratio;
    const c = Math.cos(angle) * zoom, s = Math.sin(angle) * zoom;
    gl.uniformMatrix2fv(uTurn, false, [c / CELL, s / CELL, -s / CELL, c / CELL]);
    gl.uniform2f(uDrift, dx % 1, dy % 1);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  };
  // Not drawn while the header's drawer has slid it out of the window; 30 frames a second on a phone or tablet,
  // which also halves the work of the glass logo's lens bending it (logo-glass.js).
  let seen = true, shown = 0;
  new IntersectionObserver(([entry]) => { seen = entry.isIntersecting; }).observe(canvas);
  const touch = matchMedia("(pointer: coarse)");
  const draw = (ms) => {
    if (off() && calm >= 1 && calmTurn >= 1 && wild <= 0) { stop(); return; } // switched to Off: gone once it has eased to still
    if (root.classList.contains("fx-no-roto")) { stop(); return; } // switched off in the debug panel (debug-fx.js)
    if (!seen || (touch.matches && ms - shown < 30)) { frame = requestAnimationFrame(draw); return; }
    shown = ms;
    render(ms);
    if (!header.classList.contains("fx-on")) header.classList.add("fx-on");
    frame = requestAnimationFrame(draw);
  };

  const observer = new ResizeObserver(resize);
  const start = () => {
    if (root.classList.contains("fx-no-roto")) return; // switched off in the debug panel (debug-fx.js)
    if (frame || !motion.matches || (off() && calm >= 1 && calmTurn >= 1 && wild <= 0)) return;
    before = 0;
    header.append(canvas); // last, so the header's first-child rules still find the logo
    observer.observe(canvas);
    resize();
    frame = requestAnimationFrame(draw);
  };
  const stop = () => {
    cancelAnimationFrame(frame);
    frame = 0;
    observer.disconnect();
    header.classList.remove("fx-on");
    canvas.remove();
  };

  loadTile().then(() => {
    motion.addEventListener("change", () => (motion.matches ? start() : stop()));
    document.addEventListener("mnv:motion", () => start()); // Profile, saved in place (motion.js); draw() stops it for Off
    document.addEventListener("mnv:fx", () => start()); // switched back on in the debug panel
    canvas.addEventListener("webglcontextlost", stop);
    start();
  }, () => {}); // the picture didn't load: keep the still hot dogs
})();

// The system line, top right: when the header first loads, all of it scrambles into random characters for about
// two seconds, each character settling back at its own random moment. Off when motion is off (Account > Profile,
// or the browser's reduce-motion).
(() => {
  const sys = document.querySelector(".sys-id");
  if (!sys || document.documentElement.classList.contains("no-motion")
      || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const lines = [...sys.childNodes].filter((n) => n.nodeType === Node.TEXT_NODE); // each line, between the <br>s
  const kept = lines.map((n) => n.textContent);
  const NOISE = "0123456789ABCDEFGHJKLMNPRSTUVWXYZ#%&*/<>?";
  const noise = () => NOISE[Math.floor(Math.random() * NOISE.length)];
  const FRAME = 45, FRAMES = 44; // about two seconds
  const glitch = () => {
    let frame = 0;
    // The frame each character settles back on, at random: they come back in no particular order.
    const settles = kept.map((text) => [...text].map(() => 1 + Math.floor(Math.random() * FRAMES)));
    const tick = setInterval(() => {
      frame += 1;
      lines.forEach((node, i) => {
        node.textContent = [...kept[i]].map((c, at) => (frame >= settles[i][at] || !/[0-9A-Z.]/i.test(c) ? c : noise()))
          .join("");
      });
      if (frame >= FRAMES) {
        clearInterval(tick);
        lines.forEach((node, i) => { node.textContent = kept[i]; });
      }
    }, FRAME);
  };
  glitch(); // the header persists across pages (pages.js), so this is once per full page load
})();
