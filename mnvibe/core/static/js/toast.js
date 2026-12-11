// Messages after an action ("Saved.") as toasts (site.css, .toasts): the server draws them at the top of <main>;
// this moves them out to the page itself (Hard Mode sways <main>, which would carry them along), gives each a close
// button, and lets a plain one go after a few seconds, never while it's pointed at or focused. One with links, or a
// problem, stays until it's closed. They come from a new page (and each page pages.js swaps in) and from
// "mnv:toast" (motion.js: "Saved." for a form saved in place).
(() => {
  const STAY = 5000;
  let region = null;
  const place = () => {
    if (region?.isConnected) return region;
    region = document.createElement("div");
    region.className = "toasts";
    region.setAttribute("role", "status");
    document.body.append(region);
    return region;
  };
  const close = (toast) => {
    if (toast.classList.contains("leaving")) return;
    toast.classList.add("leaving");
    const fade = parseFloat(getComputedStyle(toast).transitionDuration) * 1000 || 0;
    setTimeout(() => toast.remove(), fade);
  };
  const ready = (toast) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "toast-close";
    button.setAttribute("aria-label", "Close");
    button.textContent = "×";
    button.addEventListener("click", () => close(toast));
    toast.append(button);
    if (toast.matches(".error, .warning") || toast.querySelector("a")) return; // stays until closed
    let left = STAY, from = 0, timer = 0;
    const go = () => { from = Date.now(); timer = setTimeout(() => close(toast), left); };
    const hold = () => { clearTimeout(timer); left = Math.max(1000, left - (Date.now() - from)); };
    let held = 0;
    const holdOn = () => { if (held++ === 0) hold(); };
    const holdOff = () => { if (--held === 0) go(); };
    toast.addEventListener("pointerenter", holdOn);
    toast.addEventListener("pointerleave", holdOff);
    toast.addEventListener("focusin", holdOn);
    toast.addEventListener("focusout", (e) => { if (!toast.contains(e.relatedTarget)) holdOff(); });
    go();
  };
  const show = (toast) => {
    for (const old of place().querySelectorAll(":scope > .toast:not(.leaving)")) {
      if (old.firstChild.textContent === toast.firstChild.textContent) close(old); // the same again: just the new one
    }
    region.append(toast);
    ready(toast);
  };
  const adopt = () => {
    const drawn = document.querySelector("main#main > .toasts");
    if (!drawn) return;
    [...drawn.querySelectorAll(":scope > .toast")].forEach(show);
    drawn.remove();
  };
  document.addEventListener("mnv:toast", ({ detail: { text } }) => {
    const toast = document.createElement("div");
    toast.className = "toast success";
    toast.append(Object.assign(document.createElement("div"), { textContent: text }));
    show(toast);
  });
  document.addEventListener("mnv:page", adopt);
  place(); // there before anything goes in, so screen readers read out what does
  adopt();
})();
