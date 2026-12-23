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
// account links, with a badge: for staff, how many submissions and cases are waiting; for members, their unread cases.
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
  // The number waiting (base.html's data-waiting), as a badge on the button. pages.js brings each new page's
  // count over (the header stays), so it's counted again then.
  const badge = document.createElement("span");
  badge.className = "menu-badge";
  badge.setAttribute("aria-hidden", "true");
  const count = () => {
    const waiting = Number(nav.dataset.waiting || 0);
    badge.textContent = waiting > 99 ? "99+" : String(waiting);
    if (waiting > 0) button.append(badge);
    else badge.remove();
    button.setAttribute("aria-label", waiting > 0 ? `Account menu, ${waiting} waiting` : "Account menu");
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

// The header and main menu's height (.site-top) in --top-h: the toasts sit below them (site.css, .toasts).
(() => {
  const top = document.querySelector(".site-top");
  if (!top || !window.ResizeObserver) return;
  new ResizeObserver(() => {
    document.documentElement.style.setProperty("--top-h", `${top.offsetHeight}px`);
  }).observe(top);
})();

// The toasts sit below the header and main menu while they're in the window, and at the window's top once the page
// has scrolled them away (site.css, .toasts). On the toasts only: set on the page's root, every element would be
// restyled on every scroll step.
(() => {
  const top = document.querySelector(".site-top");
  if (!top) return;
  addEventListener("scroll", () => {
    const toasts = document.querySelector("body > .toasts");
    if (toasts) toasts.style.setProperty("--top-away", `${Math.min(Math.max(0, scrollY), top.offsetHeight)}px`);
  }, { passive: true });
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

