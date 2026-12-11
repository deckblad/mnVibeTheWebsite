// The debug panel (base.html, ?fx): frames a second and the slowest frame of the last half second, and a switch for
// each moving part, to find what slows a phone down. A part switched off gets <html class="fx-no-…">: site.css
// stops the CSS ones, and the scripts that draw the others watch for "mnv:fx" to stop or start in place. The switches
// last for the browser session; closing the panel turns everything back on.
(() => {
  const root = document.documentElement;
  const PARTS = [["roto", "Rotozoom"], ["lens", "Glass lens"], ["glass", "Glass follows the beat"], ["thump", "Logo thump"],
    ["float", "Logo float"], ["stripe", "Header stripe"], ["floor", "Floor drift"], ["racers", "Racers"], ["arcs", "Floor"],
    ["drawer", "Header drawer"]];
  const changed = () => {
    const off = PARTS.map(([name]) => name).filter((name) => root.classList.contains("fx-no-" + name));
    try { sessionStorage.setItem("mnv-fx", off.join(",")); } catch (e) { /* this page only */ }
    document.dispatchEvent(new CustomEvent("mnv:fx"));
  };
  const panel = document.createElement("div");
  panel.className = "fx-panel";
  panel.setAttribute("role", "group");
  panel.setAttribute("aria-label", "Debug");
  const top = document.createElement("div");
  const fps = document.createElement("output");
  const close = Object.assign(document.createElement("button"), { type: "button", textContent: "\u00d7" });
  close.setAttribute("aria-label", "Close debug panel");
  top.append(fps, close);
  panel.append(top);
  for (const [name, text] of PARTS) {
    const label = document.createElement("label");
    const box = Object.assign(document.createElement("input"), { type: "checkbox", checked: !root.classList.contains("fx-no-" + name) });
    box.addEventListener("change", () => { root.classList.toggle("fx-no-" + name, !box.checked); changed(); });
    label.append(box, " " + text);
    panel.append(label);
  }
  close.addEventListener("click", () => {
    PARTS.forEach(([name]) => root.classList.remove("fx-no-" + name));
    try { sessionStorage.removeItem("mnv-debug"); sessionStorage.removeItem("mnv-fx"); } catch (e) { /* nothing kept */ }
    document.dispatchEvent(new CustomEvent("mnv:fx"));
    panel.remove();
  });
  document.body.append(panel);
  let count = 0, worst = 0, last = performance.now(), since = last;
  const tick = (now) => {
    if (!panel.isConnected) return;
    count++; worst = Math.max(worst, now - last); last = now;
    if (now - since >= 500) {
      fps.textContent = `${Math.round((count * 1000) / (now - since))} fps \u00b7 slowest ${Math.round(worst)}ms`;
      count = 0; worst = 0; since = now;
    }
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
})();
