/* The picture editor: a modal to crop a picture and turn it a quarter at a time.
 *
 * window.mnvibeImageEditor.open(src, saved, done, opener)
 *   src    the picture's address (a just-chosen file's object URL, or the file as uploaded)
 *   saved  an earlier edit to start from (an object, as below), or null
 *   done   called with the edit when Apply is pressed:
 *          {turns, x, y, width, height, source_width, source_height}, plus preview: a Blob of the result
 *   opener what gets the focus back when the editor closes
 *
 * Numbers are pixels of the picture once upright, then turned `turns` quarter turns clockwise (see
 * editing/images.py, which makes the edited copy from the file as uploaded when the form saves).
 */
(function () {
  "use strict";

  var SHAPES = [["Free", null], ["Square", 1], ["Portrait", 4 / 5], ["Landscape", 16 / 9]];
  var MIN = 16;  // smallest crop, in picture pixels

  function el(tag, attrs, text) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (key) { node.setAttribute(key, attrs[key]); });
    if (text) node.textContent = text;
    return node;
  }

  var dialog, canvas, stage, crop, sizeOut, shapeButtons = [], state, done, opener;

  function build() {
    dialog = el("dialog", { "class": "image-editor", "aria-labelledby": "image-editor-title" });
    var form = el("form", { method: "dialog" });
    form.appendChild(el("h2", { id: "image-editor-title" }, "Edit Picture"));

    stage = el("div", { "class": "image-editor-stage" });
    canvas = el("canvas", { "aria-hidden": "true" });
    crop = el("div", { "class": "image-editor-crop", tabindex: "0", role: "group", "aria-label": "Crop area",
                       "aria-describedby": "image-editor-keys" });
    ["n", "e", "s", "w", "ne", "se", "sw", "nw"].forEach(function (edge) {
      crop.appendChild(el("span", { "class": "handle handle-" + edge, "data-edge": edge, "aria-hidden": "true" }));
    });
    stage.appendChild(canvas);
    stage.appendChild(crop);
    form.appendChild(stage);
    form.appendChild(el("p", { id: "image-editor-keys", "class": "visually-hidden" },
      "Arrow keys move the crop area. Shift and the arrow keys change its size."));

    var tools = el("div", { "class": "image-editor-tools" });
    var turn = el("div", { role: "group", "aria-label": "Turn" });
    var left = el("button", { type: "button", "aria-label": "Turn left" }, "↺ Left");
    var right = el("button", { type: "button", "aria-label": "Turn right" }, "↻ Right");
    left.addEventListener("click", function () { rotate(-1); });
    right.addEventListener("click", function () { rotate(1); });
    turn.appendChild(left);
    turn.appendChild(right);
    tools.appendChild(turn);

    var shapes = el("div", { role: "group", "aria-label": "Shape" });
    SHAPES.forEach(function (shape) {
      var b = el("button", { type: "button", "aria-pressed": "false" }, shape[0]);
      b.addEventListener("click", function () { setShape(shape[1]); });
      b.shapeRatio = shape[1];
      shapeButtons.push(b);
      shapes.appendChild(b);
    });
    tools.appendChild(shapes);
    var reset = el("button", { type: "button" }, "Reset");
    reset.addEventListener("click", function () { start(null); });
    tools.appendChild(reset);
    form.appendChild(tools);

    sizeOut = el("p", { "class": "image-editor-size", "aria-live": "polite" });
    form.appendChild(sizeOut);

    var actions = el("p", { "class": "image-editor-actions" });
    var cancel = el("button", { type: "button" }, "Cancel");
    var apply = el("button", { type: "submit" }, "Apply");
    cancel.addEventListener("click", function () { close(); });
    actions.appendChild(cancel);
    actions.appendChild(apply);
    form.appendChild(actions);
    form.addEventListener("submit", function (e) { e.preventDefault(); finish(); });
    dialog.appendChild(form);
    dialog.addEventListener("cancel", function (e) { e.preventDefault(); close(); });
    document.body.appendChild(dialog);

    crop.addEventListener("pointerdown", dragStart);
    crop.addEventListener("keydown", keys);
    window.addEventListener("resize", function () { if (dialog.open) draw(); });
  }

  // --- The picture, turned -------------------------------------------------
  function dims() {  // the turned picture's size
    var w = state.img.naturalWidth, h = state.img.naturalHeight;
    return state.turns % 2 ? { w: h, h: w } : { w: w, h: h };
  }

  function draw() {
    var d = dims();
    var maxW = Math.min(window.innerWidth * 0.85, 900), maxH = Math.min(window.innerHeight * 0.6, 700);
    state.scale = Math.min(maxW / d.w, maxH / d.h, 1);
    canvas.width = Math.round(d.w * state.scale);
    canvas.height = Math.round(d.h * state.scale);
    var ctx = canvas.getContext("2d");
    paint(ctx, state.scale);
    stage.style.width = canvas.width + "px";
    stage.style.height = canvas.height + "px";
    place();
  }

  function paint(ctx, scale, box) {  // the turned picture (or the part in box) at scale
    var img = state.img, w = img.naturalWidth * scale, h = img.naturalHeight * scale;
    ctx.save();
    if (box) ctx.translate(-box.x * scale, -box.y * scale);
    var d = dims();
    ctx.translate(d.w * scale / 2, d.h * scale / 2);
    ctx.rotate(state.turns * Math.PI / 2);
    ctx.drawImage(img, -w / 2, -h / 2, w, h);
    ctx.restore();
  }

  function place() {
    var c = state.crop, s = state.scale;
    crop.style.left = c.x * s + "px";
    crop.style.top = c.y * s + "px";
    crop.style.width = c.w * s + "px";
    crop.style.height = c.h * s + "px";
    sizeOut.textContent = Math.round(c.w) + " × " + Math.round(c.h) + " px";
    crop.classList.toggle("locked", !!state.ratio);
  }

  function rotate(step) {
    var d = dims(), c = state.crop;
    state.crop = step > 0 ? { x: d.h - c.y - c.h, y: c.x, w: c.h, h: c.w } : { x: c.y, y: d.w - c.x - c.w, w: c.h, h: c.w };
    state.turns = (state.turns + step + 4) % 4;
    if (state.ratio) state.ratio = 1 / state.ratio;  // the box keeps its shape on the picture
    syncShapes();
    draw();
  }

  // --- The crop box ------------------------------------------------------
  function clamp(c) {
    var d = dims();
    c.w = Math.min(Math.max(c.w, MIN), d.w);
    c.h = Math.min(Math.max(c.h, MIN), d.h);
    c.x = Math.min(Math.max(c.x, 0), d.w - c.w);
    c.y = Math.min(Math.max(c.y, 0), d.h - c.h);
    return c;
  }

  function setShape(ratio) {
    state.ratio = ratio;
    syncShapes();
    if (ratio) {
      var d = dims(), c = state.crop;
      var cx = c.x + c.w / 2, cy = c.y + c.h / 2;
      var w = Math.min(d.w, d.h * ratio), h = w / ratio;
      state.crop = clamp({ x: cx - w / 2, y: cy - h / 2, w: w, h: h });
    }
    place();
  }

  function syncShapes() {
    shapeButtons.forEach(function (b) {
      var on = b.shapeRatio === null ? !state.ratio
        : !!state.ratio && (Math.abs(state.ratio - b.shapeRatio) < 0.001 || Math.abs(1 / state.ratio - b.shapeRatio) < 0.001);
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });
  }

  function resize(c0, edge, dx, dy) {
    var c = { x: c0.x, y: c0.y, w: c0.w, h: c0.h }, d = dims();
    if (edge.indexOf("e") >= 0) c.w = Math.min(c0.w + dx, d.w - c0.x);
    if (edge.indexOf("s") >= 0) c.h = Math.min(c0.h + dy, d.h - c0.y);
    if (edge.indexOf("w") >= 0) { var nx = Math.max(Math.min(c0.x + dx, c0.x + c0.w - MIN), 0); c.w = c0.x + c0.w - nx; c.x = nx; }
    if (edge.indexOf("n") >= 0) { var ny = Math.max(Math.min(c0.y + dy, c0.y + c0.h - MIN), 0); c.h = c0.y + c0.h - ny; c.y = ny; }
    c.w = Math.max(c.w, MIN);
    c.h = Math.max(c.h, MIN);
    if (state.ratio) {
      // Keep the shape: follow the larger change, anchored at the opposite corner.
      var r = state.ratio;
      var w = c.w, h = c.h;
      if (w / h > r) w = h * r; else h = w / r;
      var maxW = (edge.indexOf("w") >= 0 ? c0.x + c0.w : d.w - c0.x), maxH = (edge.indexOf("n") >= 0 ? c0.y + c0.h : d.h - c0.y);
      if (w > maxW) { w = maxW; h = w / r; }
      if (h > maxH) { h = maxH; w = h * r; }
      c.x = edge.indexOf("w") >= 0 ? c0.x + c0.w - w : c0.x;
      c.y = edge.indexOf("n") >= 0 ? c0.y + c0.h - h : c0.y;
      c.w = w;
      c.h = h;
    }
    return c;
  }

  function dragStart(e) {
    if (e.button !== 0) return;
    e.preventDefault();
    crop.focus();
    var edge = e.target.dataset ? e.target.dataset.edge : null;
    var from = { x: e.clientX, y: e.clientY }, c0 = Object.assign({}, state.crop);
    crop.setPointerCapture(e.pointerId);
    function move(ev) {
      var dx = (ev.clientX - from.x) / state.scale, dy = (ev.clientY - from.y) / state.scale;
      state.crop = edge ? resize(c0, edge, dx, dy) : clamp({ x: c0.x + dx, y: c0.y + dy, w: c0.w, h: c0.h });
      place();
    }
    function up() {
      crop.removeEventListener("pointermove", move);
      crop.removeEventListener("pointerup", up);
      crop.removeEventListener("pointercancel", up);
    }
    crop.addEventListener("pointermove", move);
    crop.addEventListener("pointerup", up);
    crop.addEventListener("pointercancel", up);
  }

  function keys(e) {
    var arrows = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
    var a = arrows[e.key];
    if (!a) return;
    e.preventDefault();
    var d = dims(), step = Math.max(1, Math.round(Math.max(d.w, d.h) / 100));
    var c = state.crop;
    if (e.shiftKey) {
      state.crop = resize(c, "se", a[0] * step, a[1] * step);
    } else {
      state.crop = clamp({ x: c.x + a[0] * step, y: c.y + a[1] * step, w: c.w, h: c.h });
    }
    place();
  }

  // --- Opening and closing -----------------------------------------------
  function start(saved) {
    var d0 = { w: state.img.naturalWidth, h: state.img.naturalHeight };
    state.turns = 0;
    state.ratio = null;
    state.crop = { x: 0, y: 0, w: d0.w, h: d0.h };
    if (saved && saved.source_width) {
      // Saved in the browser's pixels for the same picture; scale in case this copy differs.
      state.turns = saved.turns % 4;
      var turned = state.turns % 2;
      var sx = (turned ? d0.h : d0.w) / (turned ? saved.source_height : saved.source_width);
      var sy = (turned ? d0.w : d0.h) / (turned ? saved.source_width : saved.source_height);
      state.crop = clamp({ x: saved.x * sx, y: saved.y * sy, w: saved.width * sx, h: saved.height * sy });
    }
    syncShapes();
    draw();
  }

  function close() {
    dialog.close();
    if (opener) opener.focus();
  }

  function finish() {
    var c = state.crop, d = dims();
    var edit = { turns: state.turns, x: Math.round(c.x), y: Math.round(c.y),
                 width: Math.round(Math.min(c.w, d.w - Math.round(c.x))), height: Math.round(Math.min(c.h, d.h - Math.round(c.y))),
                 source_width: state.img.naturalWidth, source_height: state.img.naturalHeight };
    // A small picture of the result, for the form's preview.
    var scale = Math.min(1, 600 / Math.max(c.w, c.h));
    var out = document.createElement("canvas");
    out.width = Math.max(1, Math.round(c.w * scale));
    out.height = Math.max(1, Math.round(c.h * scale));
    paint(out.getContext("2d"), scale, c);
    var callback = done;
    out.toBlob(function (blob) { edit.preview = blob; callback(edit); }, "image/png");
    close();
  }

  window.mnvibeImageEditor = {
    open: function (src, saved, onDone, from) {
      if (!dialog) build();
      done = onDone;
      opener = from;
      var img = new Image();
      img.onload = function () {
        state = { img: img };
        dialog.showModal();
        start(saved);
        crop.focus();
      };
      img.src = src;
    }
  };
})();
