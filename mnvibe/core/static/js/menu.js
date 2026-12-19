// Drop-down menus (the account menu, a show's calendar menu): a button that opens a list under it. The box gets
// .has-toggle; the list fades in and out (site.css: .has-toggle > ul, .shown), and hidden waits for the fade to
// finish. Escape closes it and puts focus back on the button; so does clicking or tabbing elsewhere. box.close()
// closes it.
function dropMenu(box, list, button) {
  button.setAttribute("aria-expanded", "false");
  button.setAttribute("aria-controls", list.id);
  box.classList.add("has-toggle");
  list.hidden = true;
  let hiding;
  const setOpen = (open) => {
    button.setAttribute("aria-expanded", String(open));
    clearTimeout(hiding);
    if (open) {
      list.hidden = false;
      void list.offsetWidth; // start the fade from transparent
      list.classList.add("shown");
    } else if (!list.hidden) {
      list.classList.remove("shown");
      const fade = parseFloat(getComputedStyle(list).transitionDuration) * 1000 || 0;
      hiding = setTimeout(() => { list.hidden = true; }, fade);
    }
  };
  box.close = () => setOpen(false);
  button.addEventListener("click", () => setOpen(!list.classList.contains("shown")));
  list.addEventListener("click", (e) => { if (e.target.closest("a")) setOpen(false); });
  box.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && list.classList.contains("shown")) { setOpen(false); button.focus(); }
  });
  box.addEventListener("focusout", (e) => { if (e.relatedTarget && !box.contains(e.relatedTarget)) setOpen(false); });
}
// A click outside an open menu closes it.
document.addEventListener("click", (e) => {
  document.querySelectorAll(".has-toggle").forEach((box) => { if (!box.contains(e.target)) box.close(); });
});

// Account menu: a menu button (three lines) at the top right opens the list of
// account links, with a badge for moderators showing how many submissions are waiting.
// Without JavaScript the links stay on show in the header.
(() => {
  const nav = document.querySelector('header nav[aria-label="Account menu"]');
  const list = nav && nav.querySelector("ul");
  if (!list) return;
  list.id ||= "account-menu-list";
  const button = document.createElement("button");
  button.type = "button";
  button.className = "menu-toggle";
  button.setAttribute("aria-label", "Account menu");
  button.innerHTML = '<svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" focusable="false">' +
    '<path d="M3 6h18M3 12h18M3 18h18" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>';
  // Moderators: the number of submissions waiting, as a badge on the button. pages.js brings each new page's
  // count over (the header stays), so it's counted again then.
  const badge = document.createElement("span");
  badge.className = "menu-badge";
  badge.setAttribute("aria-hidden", "true");
  const count = () => {
    const waiting = Number(nav.dataset.waiting || 0);
    badge.textContent = waiting > 99 ? "99+" : String(waiting);
    if (waiting > 0) button.append(badge);
    else badge.remove();
    button.setAttribute("aria-label", waiting > 0 ? `Account menu, ${waiting} waiting for moderation` : "Account menu");
  };
  count();
  nav.prepend(button);
  dropMenu(nav, list, button);
  document.addEventListener("mnv:page", () => { nav.close(); count(); });
})();

// A show's calendar menu (events/calendar_menu.html): a calendar button under the time, opening the links to add
// the show to Google Calendar, Outlook.com or another calendar app (.ics). Without JavaScript the links show as they are.
const calendarMenus = () => {
  document.querySelectorAll(".calendar-menu:not(.has-toggle)").forEach((box) => {
    const list = box.querySelector("ul");
    if (!list) return;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "menu-toggle calendar-toggle";
    button.setAttribute("aria-label", "Add to calendar");
    button.title = "Add to calendar";
    button.innerHTML = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false" fill="none" ' +
      'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
      '<rect x="3.5" y="5" width="17" height="15.5" rx="1"/><path d="M3.5 10h17M8 3v4M16 3v4"/></svg>';
    box.prepend(button);
    dropMenu(box, list, button);
  });
};
calendarMenus();
document.addEventListener("mnv:page", calendarMenus);

// The header and main menu stick to the top of the window (.site-top): keep their height in --top-h, so
// jumps to a spot on the page stop below them rather than under them.
(() => {
  const top = document.querySelector(".site-top");
  if (!top || !window.ResizeObserver) return;
  new ResizeObserver(() => {
    document.documentElement.style.setProperty("--top-h", `${top.offsetHeight}px`);
  }).observe(top);
})();

// The header and main menu are a drawer, like a phone browser's address bar: scrolling down slides them up out of
// the window as far as the page moves, and scrolling up pulls them back out from wherever the page is; they stay
// wherever the scrolling leaves them. They stay out while a jump to a spot on the page lands (it stops below them: --top-h), while the account menu is
// open or something in them has the keyboard's focus, and while a page coming back puts its scroll position back.
// Where they are comes from how far the page has moved since it last changed direction (a turn needs TURN pixels),
// not from adding up every scroll step: a phone reports scroll positions to fractions of a pixel that can step back
// a little, and added up, those steps crept the hidden drawer back down.
(() => {
  const top = document.querySelector(".site-top");
  if (!top) return;
  const root = document.documentElement;
  const calm = () => root.classList.contains("no-motion") || matchMedia("(prefers-reduced-motion: reduce)").matches;
  const most = () => top.offsetHeight + 12; // and the green underline's glow below them
  const TURN = 6;
  const pageY = () => Math.max(0, scrollY); // never below 0: a phone's bounce past the top
  // way: 1 down, -1 up; from: where the page was when it took that way, and the drawer then (at); edge: how far
  // it has gone that way, and the drawer there (edgeAt).
  let offset = 0, way = 1, from = pageY(), at = 0, edge = from, edgeAt = 0, held = 0, still = 0, keys = false;
  const set = (px, slide) => {
    if (px === offset && !slide) return;
    offset = px;
    top.classList.toggle("drawer-slide", Boolean(slide) && !calm());
    top.style.translate = px ? `0 ${-px}px` : "";
    top.style.setProperty("--drawer-away", `${px}px`); // its shadow stays in the window (site.css)
    // How far it's slid away, for the toasts to sit below what's left (toast.js). On the toasts only: set on the
    // page's root, every element would be restyled on every scroll step while the drawer slides.
    const toasts = document.querySelector("body > .toasts");
    if (toasts) toasts.style.setProperty("--drawer", `${px}px`);
  };
  const restart = () => { from = edge = pageY(); at = edgeAt = offset; };
  const show = (ms) => { held = Date.now() + ms; if (offset) set(0, true); restart(); };
  // Left where it is, but never further away than the page is scrolled: that would leave a gap above the page.
  const stay = () => { set(Math.min(offset, pageY())); restart(); };
  const kept = () => Date.now() < held || top.querySelector('[aria-expanded="true"]')
    || (keys && top.contains(document.activeElement));
  addEventListener("scroll", () => {
    if (root.classList.contains("fx-no-drawer")) return; // switched off in the debug panel (debug-fx.js): it stays put
    if (Date.now() < still) { stay(); return; }
    if (kept()) { show(0); return; }
    const y = pageY();
    if ((way > 0 && y > edge) || (way < 0 && y < edge)) { edge = y; edgeAt = offset; }
    else if (Math.abs(y - edge) > TURN) { way = -way; from = edge; at = edgeAt; edge = y; } // turned
    set(Math.min(Math.max(at + y - from, 0), most(), y));
    if (y === edge) edgeAt = offset;
  }, { passive: true });
  document.addEventListener("mnv:fx", () => { if (root.classList.contains("fx-no-drawer")) set(0); restart(); });
  // Keyboard focus in the header keeps it out; a tap or click there doesn't.
  addEventListener("keydown", () => { keys = true; }, { capture: true, passive: true });
  addEventListener("pointerdown", () => { keys = false; }, { capture: true, passive: true });
  top.addEventListener("focusin", () => { if (keys) show(0); });
  document.addEventListener("click", (e) => {
    const link = e.target.closest('a[href*="#"]');
    if (link && link.pathname === location.pathname) show(800);
  });
  addEventListener("hashchange", () => show(800));
  addEventListener("pageshow", () => show(600));
  document.addEventListener("mnv:page", (e) => { // a new page (pages.js)
    if (!e.detail?.stay) { show(600); return; }
    still = Date.now() + 400; // only part of it changed (data-stay, the shows calendar): the drawer doesn't move
    stay();
  });
  // The page scrolled by a script to keep something in place on the screen (show-row.js, as the Shows genres change
  // height): the drawer doesn't move for that long (detail: ms).
  document.addEventListener("mnv:hold-drawer", (e) => {
    still = Math.max(still, Date.now() + (e.detail || 0));
    stay();
  });
})();

// A form sent twice at once (a password manager submits it as the button is pressed) sends only the first copy.
document.addEventListener("submit", (event) => {
  const form = event.target;
  if (form.method !== "post") return;
  const now = Date.now();
  if (now - (form._sentAt || 0) < 3000) event.preventDefault();
  else form._sentAt = now;
});

// Header search: suggestions while typing (names and titles, from /search/suggest), in a list under the box.
// Arrow keys move through them, Enter opens the chosen one (or searches, as before, if none is chosen),
// Escape closes the list.
(() => {
  const input = document.querySelector("#search-keys[data-suggest]");
  if (!input || !window.fetch) return;
  const form = input.form;
  const list = document.createElement("ul");
  list.id = "search-suggestions";
  list.className = "search-suggestions";
  list.setAttribute("role", "listbox");
  list.setAttribute("aria-label", "Suggestions");
  list.hidden = true;
  const status = document.createElement("span");
  status.className = "visually-hidden";
  status.setAttribute("role", "status");
  form.append(list, status);
  input.setAttribute("role", "combobox");
  input.setAttribute("aria-autocomplete", "list");
  input.setAttribute("aria-controls", list.id);
  input.setAttribute("aria-expanded", "false");
  input.autocomplete = "off";

  let results = [], active = -1, timer = 0, latest = 0;
  const options = () => list.querySelectorAll("[role=option]");
  const setActive = (index) => {
    active = index;
    options().forEach((option, i) => option.setAttribute("aria-selected", String(i === index)));
    if (index >= 0) {
      const option = options()[index];
      input.setAttribute("aria-activedescendant", option.id);
      option.scrollIntoView({ block: "nearest" });
    } else {
      input.removeAttribute("aria-activedescendant");
    }
  };
  const close = () => {
    list.hidden = true;
    input.setAttribute("aria-expanded", "false");
    setActive(-1);
  };
  const show = (rows) => {
    results = rows;
    list.replaceChildren(...rows.map((row, i) => {
      const option = document.createElement("li");
      option.id = `search-suggestion-${i}`;
      option.setAttribute("role", "option");
      const title = document.createElement("span");
      title.className = "suggestion-title";
      title.textContent = row.title;
      const about = document.createElement("span");
      about.className = "suggestion-about";
      about.textContent = row.detail ? `${row.label} · ${row.detail}` : row.label;
      option.append(title, about);
      option.addEventListener("click", () => { window.location.href = row.url; });
      return option;
    }));
    status.textContent = rows.length ? `${rows.length} suggestion${rows.length === 1 ? "" : "s"}` : "";
    if (!rows.length) { close(); return; }
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
    setActive(-1);
  };
  const lookUp = () => {
    const keys = input.value.trim();
    const mine = ++latest;
    if (keys.length < 2) { show([]); return; }
    fetch(`${input.dataset.suggest}?keys=${encodeURIComponent(keys)}`, { credentials: "same-origin" })
      .then((response) => (response.ok ? response.json() : { results: [] }))
      .then((data) => { if (mine === latest && document.activeElement === input) show(data.results || []); })
      .catch(() => {});
  };

  input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(lookUp, 150); });
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      if (list.hidden) { if (results.length) show(results); return; }
      e.preventDefault();
      // Past either end, back to the box itself (nothing chosen).
      let next = active + (e.key === "ArrowDown" ? 1 : -1);
      if (next >= results.length) next = -1;
      else if (next < -1) next = results.length - 1;
      setActive(next);
    } else if (e.key === "Enter" && !list.hidden && active >= 0) {
      e.preventDefault();
      window.location.href = results[active].url;
    } else if (e.key === "Escape" && !list.hidden) {
      e.preventDefault();
      close();
    }
  });
  // Clicking a suggestion mustn't take focus away from the box first (that would close the list).
  list.addEventListener("mousedown", (e) => e.preventDefault());
  input.addEventListener("blur", close);
  input.addEventListener("focus", () => { if (results.length && input.value.trim().length >= 2) show(results); });
})();

