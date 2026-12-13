// Light bloom (site.css, "Light bloom"): only what the visitor clicked glows.
// - Menu, tab and page-number links: the clicked link is remembered for the next page, where only the
//   matching current item in the same place (main menu, tabs or page numbers) gets the bloom class, and the
//   link that was current there before the click gets the unbloom class (its line goes out).
// - The header logo: clicked, its green glow on the home page strikes the same way.
// - Checkboxes and radio buttons: glow each time one is ticked.
// - Text boxes: glow on focus, but only once the visitor has clicked or typed (not a box focused on load).
// - Buttons: clicked, they strike green and fade out (the strike class). Keyboard focus lights them in site.css.
(() => {
  if (document.documentElement.classList.contains("no-motion")) return; // Account > Profile: motion graphics off
  const GROUPS = { menu: ".main-menu", tabs: "nav.tabs", pager: "ul.pager" };
  const KEY = "mnvibe-bloom";
  const groupOf = (el) => Object.keys(GROUPS).find((name) => el.closest(GROUPS[name]));

  document.addEventListener("click", (event) => {
    const link = event.target.closest("a[href]");
    if (link?.matches("header .logo")) { sessionStorage.setItem(KEY, JSON.stringify({ group: "logo" })); return; }
    const group = link && groupOf(link);
    if (!group) return;
    const was = document.querySelector(`${GROUPS[group]} a[aria-current]`);
    sessionStorage.setItem(KEY, JSON.stringify({ group, href: link.href, was: was && was !== link ? was.href : "" }));
  });

  // On load, and after pages.js swaps in a new page (the main menu stays, so its last flash is cleared first).
  const light = (event) => {
    let clicked = null;
    try { clicked = JSON.parse(sessionStorage.getItem(KEY)); } catch { /* nothing remembered */ }
    sessionStorage.removeItem(KEY);
    // Back and Forward (pages.js): the main menu's current item lights up as if clicked, when it changed.
    const moved = event?.detail?.history && event.detail.menu;
    if (moved && moved.now && moved.now !== moved.was) clicked = { group: "menu", href: moved.now, was: moved.was };
    document.querySelectorAll(".main-menu a.bloom, .main-menu a.unbloom, header .logo.bloom").forEach((a) => a.classList.remove("bloom", "unbloom"));
    void document.body.offsetWidth; // so the same link can flash again
    if (clicked?.group === "logo") { document.querySelector("header .logo[aria-current]")?.classList.add("bloom"); return; }
    if (!clicked || !GROUPS[clicked.group]) return;
    for (const current of document.querySelectorAll(`${GROUPS[clicked.group]} a[aria-current]`)) {
      if (current.href === clicked.href) current.classList.add("bloom");
    }
    for (const old of document.querySelectorAll(`${GROUPS[clicked.group]} a:not([aria-current], [rel=prev], [rel=next])`)) { // not Prev/Next, which can share the old page's address
      if (clicked.was && old.href === clicked.was) old.classList.add("unbloom");
    }
  };
  light();
  document.addEventListener("mnv:page", light);

  document.addEventListener("change", (event) => {
    const box = event.target;
    if (!box.matches?.("input[type=checkbox], input[type=radio]") || !box.checked) return;
    box.classList.remove("bloom");
    void box.offsetWidth; // start the animation again on a second tick
    box.classList.add("bloom");
  });
  const BUTTONS = "button:not(.link), a.cancel, a.button, ul.pager a:is([rel=prev], [rel=next]), .tox-dialog__footer .tox-button:not(.tox-button--icon)";
  document.addEventListener("click", (event) => {
    if (!event.detail) return; // Enter or Space: keyboard focus already lights it
    const button = event.target.closest?.(BUTTONS);
    if (!button) return;
    button.classList.remove("strike");
    void button.offsetWidth; // strike again on a second click
    button.classList.add("strike");
  });
  document.addEventListener("animationend", (event) => {
    if (event.target.matches?.("input.bloom")) event.target.classList.remove("bloom");
    if (event.target.classList?.contains("strike")) event.target.classList.remove("strike");
  });

  const ready = () => document.documentElement.classList.add("bloom-ready");
  document.addEventListener("pointerdown", ready, { once: true, capture: true });
  document.addEventListener("keydown", ready, { once: true, capture: true });
})();
