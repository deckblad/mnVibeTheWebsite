// Logo thump (site.css, logo-thump): a new direction and strength for every beat, so it doesn't repeat.
// The logo grows on wide screens, but it shakes by the same number of pixels on screen at any size:
// zoom and turn are measured against its smallest size (17rem), so they scale down as it grows.
(() => {
  const logo = document.querySelector("header .logo");
  if (!logo || document.documentElement.classList.contains("no-motion")) return; // Account > Profile: motion off
  const thumping = [logo, document.querySelector(".logo-shadow")].filter(Boolean); // the shadow thumps with it
  const between = (low, high) => low + Math.random() * (high - low);
  const side = () => (Math.random() < 0.5 ? -1 : 1);
  const hard = document.documentElement.classList.contains("hard-motion");
  const SHAKE = hard ? 1.5 : 1; // Hard Mode (css/hard-motion.css) shakes everything half as hard again
  const beat = () => {
    const smallest = 17 * parseFloat(getComputedStyle(document.documentElement).fontSize);
    const size = Math.min(1, smallest / logo.offsetWidth); // 1 at the smallest size, less as it grows
    const strength = between(0.6, 1) * SHAKE; // some beats land softer than others
    // Zoom and turn move more pixels on a bigger logo, so they shrink by its size; the jolt is in pixels already.
    const thump = {
      "--thump-s": (1 + 0.04 * strength * size).toFixed(4),
      "--thump-x": `${(side() * between(1, 2.5) * strength).toFixed(2)}px`,
      "--thump-y": `${(side() * between(0.5, 1.5) * strength).toFixed(2)}px`,
      "--thump-r": `${(side() * between(0.3, 0.8) * strength * size).toFixed(2)}deg`,
    };
    thumping.forEach((el) => Object.entries(thump).forEach(([name, value]) => el.style.setProperty(name, value)));
  };
  // Hard Mode (css/hard-motion.css): the page's main parts sway on the same beat, each its own way, new every beat.
  // Big parts (the content cards, the menu bar) move less than small ones, so nothing swings far.
  const parts = () => hard
    ? [...document.querySelectorAll("header, main, .main-menu, .sys-id, .header-tools, main h1, main > p, main > div[role=status], main [role=alert], .content-card, .list-filter, .queue-controls, .row, footer")]
    : [];
  let swaying = parts();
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
  const sway = () => {
    for (const part of swaying) {
      const big = (part.offsetWidth > 600 ? 0.5 : 1) * SHAKE;
      part.style.setProperty("--sway-s", (1 + between(0.003, 0.012) * big).toFixed(4));
      part.style.setProperty("--sway-x", `${(side() * between(0.8, 2.5) * big).toFixed(2)}px`);
      part.style.setProperty("--sway-y", `${(side() * between(0.5, 2) * big).toFixed(2)}px`);
      part.style.setProperty("--sway-r", `${(side() * between(0.15, 0.6) * big).toFixed(2)}deg`);
    }
  };
  beat();
  sway();
  logo.addEventListener("animationiteration", () => { beat(); sway(); });

  // Hard Mode: the glass logo bounces round the window at a steady speed, like an old DVD player's logo, turning
  // back off each edge. It's moved from its place in the header (the header stays put at the top of the window), and
  // it carries on from page to page where it was, going the same way.
  if (!hard || !matchMedia("(prefers-reduced-motion: no-preference)").matches) return;
  const moving = [logo.parentElement, document.querySelector(".logo-shadow")].filter(Boolean);
  const top = document.querySelector(".site-top") || document.documentElement;
  const SPEED = 140; // pixels a second
  let kept = null;
  try { kept = JSON.parse(sessionStorage.getItem("hard-dvd")); } catch (e) {}
  let { x = 0, y = 0, vx = SPEED * side(), vy = SPEED * 0.75 * side() } = kept || {};
  let then = performance.now(), shownX = null, shownY = null, shownDrawer = 0;
  const began = +sessionStorage.getItem("hard-since") || Date.now();
  const bounce = (now) => {
    const dt = Math.min(0.1, (now - then) / 1000);
    then = now;
    // It eases into its speed over the first 3 seconds of Hard Mode (base.html keeps when that began), so it slowly
    // leaves its place in the header; on later pages it's already at speed.
    const t = Math.min(1, (Date.now() - began) / 3000), ease = t * t * (3 - 2 * t);
    x += vx * dt * ease;
    y += vy * dt * ease;
    // Where the glass shows, turned and all, moved on to where it's going; it turns back where its own edge meets
    // the window's (the scrollbar not counted).
    // How far the header is slid up right now (menu.js), mid-slide included.
    const drawer = -parseFloat(getComputedStyle(top).translate.split(" ")[1]) || 0;
    if (shownX !== null) {
      // It bounces round the window, not the header: when the page slides the header away (menu.js), the glass
      // stays where it was in the window (moved back down by as much), so that move isn't counted here either.
      const glass = logo.getBoundingClientRect(), dx = x - shownX, dy = y - shownY + drawer - shownDrawer;
      const width = document.documentElement.clientWidth, height = document.documentElement.clientHeight;
      if (glass.left + dx < 0) { x -= glass.left + dx; vx = Math.abs(vx); }
      else if (glass.right + dx > width) { x -= glass.right + dx - width; vx = -Math.abs(vx); }
      if (glass.top + dy < 0) { y -= glass.top + dy; vy = Math.abs(vy); }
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
  addEventListener("pagehide", () => {
    try { sessionStorage.setItem("hard-dvd", JSON.stringify({ x, y, vx, vy })); } catch (e) {}
  });
  requestAnimationFrame(bounce);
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
  if (document.documentElement.classList.contains("no-motion")) return; // Account > Profile: motion graphics off

  const canvas = document.createElement("canvas");
  canvas.className = "header-fx";
  canvas.setAttribute("aria-hidden", "true");
  const gl = canvas.getContext("webgl", {
    alpha: false, antialias: false, depth: false, stencil: false, powerPreference: "low-power",
  });
  if (!gl) return;

  // The still pattern (img/header-hot-dogs.svg): a 16px hot dog in each 24px cell, turned -33deg,
  // pink at 22% on dark violet.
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
  float a = .22 * texture2D(tile, turn * (gl_FragCoord.xy - centre) + drift).a;
  gl_FragColor = vec4(mix(vec3(.1137, .1020, .1490), vec3(1., .4353, .6588), a), 1.);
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
    last = ms;
    const t = (performance.timeOrigin + ms) / 1000; // clock seconds, the same moment on every page
    // Zooming between 0.65 and 5.4 times the still hot dogs' size (zoom is pattern pixels per screen pixel, so
    // 1.533 is the smallest and 0.185 the biggest), in and out every 10.5 seconds. Turning at a speed that drifts smoothly between about 1.1 radians a
    // second one way and 0.8 the other (two slow waves, neither tied to the zoom's); the angle is that speed
    // added up, worked out from the clock. Drifting right and bobbing up and down.
    const spin = 0.15 * t - 0.6 / 0.13 * Math.cos(0.13 * t) - 0.35 / 0.047 * Math.cos(0.047 * t + 1);
    const angle = (BASE_ANGLE + spin) % (2 * Math.PI);
    const zoom = (ZOOM_MID + ZOOM_SWING * Math.sin(t * 0.6)) / ratio;
    const c = Math.cos(angle) * zoom, s = Math.sin(angle) * zoom;
    gl.uniformMatrix2fv(uTurn, false, [c / CELL, s / CELL, -s / CELL, c / CELL]);
    gl.uniform2f(uDrift, (t * 12.8 / CELL) % 1, (Math.sin(t * 0.5) * 32 / CELL) % 1);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  };
  const draw = (ms) => {
    render(ms);
    if (!header.classList.contains("fx-on")) header.classList.add("fx-on");
    frame = requestAnimationFrame(draw);
  };

  const observer = new ResizeObserver(resize);
  const start = () => {
    if (frame || !motion.matches) return;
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
    canvas.addEventListener("webglcontextlost", stop);
    start();
  }, () => {}); // the picture didn't load: keep the still hot dogs
})();
