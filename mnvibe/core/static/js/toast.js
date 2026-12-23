// Messages after an action ("Saved.") as toasts (site.css, .toasts): the server draws them at the top of <main>;
// this moves them out to the page itself (Hard Mode sways <main>, which would carry them along), gives each a close
// button, and lets a plain one go after a few seconds, never while it's pointed at or focused. One with links, or a
// problem, stays until it's closed. They come from a new page (and each page pages.js swaps in) and from
// "mnv:toast" (motion.js: "Saved." for a form saved in place).
// They slide (quad in-out): out from behind the header's bottom edge, or a new one out from behind the card above it;
// going, back up behind them, and the cards below move up into its place. Each card sits under the ones above it.
// Without motion (Off, or reduced motion) they just appear and go.
(() => {
  const STAY = 5000, SLIDE = 350, EASE = "cubic-bezier(0.45, 0, 0.55, 1)";
  const root = document.documentElement, reduce = matchMedia("(prefers-reduced-motion: reduce)");
  const still = () => reduce.matches || root.classList.contains("no-motion");
  let region = null, layer = 1000; // each new card a layer lower than the last
  const slide = (el, from, to) => el.animate([{ translate: `0 ${from}px` }, { translate: `0 ${to}px` }],
    { duration: SLIDE, easing: EASE });
  const place = () => {
    if (region?.isConnected) return region;
    region = document.createElement("div");
    region.className = "toasts";
    region.setAttribute("role", "status");
    // How much of the header the page has scrolled away (menu.js keeps this up to date as it scrolls).
    const slid = Math.min(Math.max(0, scrollY), document.querySelector(".site-top")?.offsetHeight || 0);
    region.style.setProperty("--top-away", `${slid}px`);
    document.body.append(region);
    return region;
  };
  // The cards below one that's going: moved up into its place, from where they were.
  const gone = (toast) => {
    const below = [];
    for (let el = toast.nextElementSibling; el; el = el.nextElementSibling) below.push([el, el.offsetTop]);
    toast.remove();
    if (still()) return;
    for (const [el, was] of below) slide(el, was - el.offsetTop, 0);
  };
  const close = (toast) => {
    if (toast.classList.contains("leaving")) return;
    toast.classList.add("leaving");
    if (still()) { gone(toast); return; }
    // Up behind the cards above and the header: all of it above the top of the toasts' area.
    const away = slide(toast, 0, -(toast.offsetTop + toast.offsetHeight));
    away.onfinish = () => gone(toast);
    toast.style.translate = `0 ${-(toast.offsetTop + toast.offsetHeight)}px`; // stays up there till it's taken away
  };
  const ready = (toast) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "toast-close";
    button.setAttribute("aria-label", "Close");
    button.textContent = "×";
    button.addEventListener("click", () => close(toast));
    toast.append(button);
    // Its own buttons that close it: OK (which also saves) and Cancel on the duplicates question (editing/duplicates.py).
    for (const other of toast.querySelectorAll("[data-toast-close]")) other.addEventListener("click", () => close(toast));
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
    const above = [...region.querySelectorAll(":scope > .toast:not(.leaving)")].pop();
    toast.style.zIndex = layer--;
    region.append(toast);
    ready(toast);
    if (still()) return;
    // From behind the card above (its bottom edge level with that card's), or for the first, from behind the header.
    const gap = parseFloat(getComputedStyle(region).rowGap) || 0;
    slide(toast, above ? -(toast.offsetHeight + gap) : -(toast.offsetTop + toast.offsetHeight), 0);
  };
  const adopt = () => {
    const drawn = document.querySelector("main#main > .toasts");
    if (!drawn) return;
    [...drawn.querySelectorAll(":scope > .toast")].forEach(show);
    drawn.remove();
  };
  // detail: text, and optionally kind ("warning" stays until closed) and actions: buttons that close it, each
  // { label, secondary, run } (rows.js: OK and Cancel before leaving unsaved changes). The first is focused.
  document.addEventListener("mnv:toast", ({ detail: { text, kind = "success", actions = [] } }) => {
    const toast = document.createElement("div");
    toast.className = `toast ${kind}`;
    const body = Object.assign(document.createElement("div"), { textContent: text });
    toast.append(body);
    if (actions.length) {
      const row = Object.assign(document.createElement("p"), { className: "toast-actions" });
      for (const { label, secondary, run } of actions) {
        const button = Object.assign(document.createElement("button"), { type: "button", textContent: label });
        if (secondary) button.className = "secondary";
        button.setAttribute("data-toast-close", "");
        if (run) button.addEventListener("click", run);
        row.append(button, " ");
      }
      body.append(row);
    }
    show(toast);
    toast.querySelector(".toast-actions button")?.focus({ preventScroll: true });
  });
  document.addEventListener("mnv:page", adopt);
  place(); // there before anything goes in, so screen readers read out what does
  adopt();
})();
