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
  button.setAttribute("aria-expanded", "false");
  button.setAttribute("aria-controls", list.id);
  button.setAttribute("aria-label", "Account menu");
  button.innerHTML = '<svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" focusable="false">' +
    '<path d="M3 6h18M3 12h18M3 18h18" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>';
  // Moderators: the number of submissions waiting, as a badge on the button.
  const waiting = Number(nav.dataset.waiting || 0);
  if (waiting > 0) {
    const badge = document.createElement("span");
    badge.className = "menu-badge";
    badge.setAttribute("aria-hidden", "true");
    badge.textContent = waiting > 99 ? "99+" : String(waiting);
    button.append(badge);
    button.setAttribute("aria-label", `Account menu, ${waiting} waiting for moderation`);
  }
  nav.prepend(button);
  nav.classList.add("has-toggle");
  list.hidden = true;

  const setOpen = (open) => {
    button.setAttribute("aria-expanded", String(open));
    list.hidden = !open;
  };
  button.addEventListener("click", () => setOpen(list.hidden));
  // Escape closes it and puts focus back on the button; so does clicking or tabbing elsewhere.
  nav.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !list.hidden) { setOpen(false); button.focus(); }
  });
  document.addEventListener("click", (e) => { if (!nav.contains(e.target)) setOpen(false); });
  nav.addEventListener("focusout", (e) => { if (e.relatedTarget && !nav.contains(e.relatedTarget)) setOpen(false); });
})();

// The header and main menu stick to the top of the window (.site-top): keep their height in --top-h, so
// jumps to a spot on the page stop below them rather than under them.
(() => {
  const top = document.querySelector(".site-top");
  if (!top || !window.ResizeObserver) return;
  new ResizeObserver(() => {
    document.documentElement.style.setProperty("--top-h", `${top.offsetHeight}px`);
  }).observe(top);
})();

// A form sent twice at once (a password manager submits it as the button is pressed) sends only the first copy.
document.addEventListener("submit", (event) => {
  const form = event.target;
  if (form.method !== "post") return;
  const now = Date.now();
  if (now - (form._sentAt || 0) < 3000) event.preventDefault();
  else form._sentAt = now;
});
