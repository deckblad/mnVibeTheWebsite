// Shows: the row of shows under the calendar (includes/show_cells.html with row) and the calendar move as one.
// - The row opens scrolled to the chosen day (or the next day with shows).
// - As it scrolls, the calendar follows its leftmost day: that day is the chosen one (the play position), the days in
//   view are lit, the calendar shut shows that day's week, and the date lists and the address follow (the address
//   once it stops, without a new history entry). Into another month, the calendar becomes that month's.
// - A day on the calendar, the arrows and Today scroll the row there when it holds that day; otherwise they load the
//   page as before (pages.js).
// - Near its end, the row brings in the next month's shows, and that month's calendar, from the next month's page.
(() => {
  const KEY = "mnvibe-calendar"; // the calendar open or shut (show-date.js)
  const calm = () => document.documentElement.classList.contains("no-motion") || matchMedia("(prefers-reduced-motion: reduce)").matches;
  const DAY = 864e5;
  const iso = (time) => new Date(time).toISOString().slice(0, 10);
  const time = (date) => Date.parse(`${date}T00:00:00Z`);
  const plus = (date, days) => iso(time(date) + days * DAY);

  let row = null, at = null; // the row, and its state

  const cal = () => document.getElementById("cal");
  const cells = () => [...row.querySelectorAll(".show-cell[data-date]")];

  // The calendar open or shut as the visitor left it, on a calendar brought in.
  const keepOpen = (section) => {
    let open = false;
    try { open = sessionStorage.getItem(KEY) === "open"; } catch { /* shut */ }
    section.classList.toggle("open", open);
    const fold = section.querySelector("#cal-fold");
    if (fold) {
      fold.setAttribute("aria-expanded", open);
      fold.title = open ? "Collapse" : "Expand";
      fold.setAttribute("aria-label", fold.title);
    }
  };

  // The address for a day, keeping the rest (the genres).
  const address = (date) => {
    const url = new URL(location.href);
    const [y, m, d] = date.split("-").map(Number);
    url.searchParams.set("year", y);
    url.searchParams.set("month", m);
    url.searchParams.set("day", d);
    return url;
  };

  const scrollTo = (date, smooth) => {
    const cell = cells().find((c) => c.dataset.date >= date) || cells().at(-1);
    if (!cell) return;
    const left = row.scrollLeft + cell.getBoundingClientRect().left - row.getBoundingClientRect().left;
    row.scrollTo({ left, behavior: smooth && !calm() ? "smooth" : "instant" });
    sync();
  };

  // The calendar for the month the leftmost day is in, if the row has brought it in.
  const showMonth = (month) => {
    const now = cal();
    if (!now || now.dataset.month === month || !at.months.has(month)) return;
    const next = at.months.get(month);
    keepOpen(next);
    at.months.set(now.dataset.month, now);
    now.replaceWith(next);
  };

  const sync = () => {
    if (!row?.isConnected) return;
    const box = row.getBoundingClientRect();
    const seen = new Set();
    let first = null;
    for (const cell of cells()) {
      const b = cell.getBoundingClientRect();
      if (b.right > box.left + 30 && b.left < box.right - 30) {
        seen.add(cell.dataset.date);
        first ??= cell.dataset.date;
      }
    }
    if (!first) return;
    showMonth(first.slice(0, 7));
    const section = cal();
    for (const day of section.querySelectorAll("a.cal-day")) {
      const date = day.id.slice(4);
      day.classList.toggle("in-view", seen.has(date));
      day.classList.toggle("chosen", date === first);
    }
    // Shut, the calendar shows the leftmost day's week.
    const chosen = section.querySelector(`#cal-${first}`);
    if (chosen) {
      for (const week of section.querySelectorAll(".cal-week")) week.classList.toggle("cal-more", !week.contains(chosen));
    }
    // The date lists, and the week arrows, from that day.
    const [y, m, d] = first.split("-").map(Number);
    for (const [name, value] of [["year", y], ["month", m], ["day", d]]) {
      const list = section.querySelector(`select[name=${name}]`);
      if (list && list.value !== String(value)) list.value = value;
    }
    for (const [id, days] of [["prev-week", -7], ["next-week", 7]]) {
      const arrow = section.querySelector(`#${id}`);
      if (arrow) arrow.href = address(plus(first, days)).href;
    }
    at.chosen = first;
    clearTimeout(at.settle);
    at.settle = setTimeout(() => {
      const url = address(first);
      if (url.href !== location.href) history.replaceState(history.state, "", url);
    }, 300);
    more();
  };

  // Near the end of the row: the next month's shows (those after the days it already has) and its calendar.
  const more = async () => {
    if (at.loading || !at.next || row.scrollLeft + 2.5 * row.clientWidth < row.scrollWidth) return;
    at.loading = true;
    const mine = at;
    try {
      const response = await fetch(at.next, { credentials: "same-origin" });
      if (!response.ok) throw new Error(response.status);
      const doc = new DOMParser().parseFromString(await response.text(), "text/html");
      if (mine !== at) return; // another page came in meanwhile
      const section = doc.getElementById("cal");
      if (!section) throw new Error("no calendar");
      const after = at.last;
      for (const cell of doc.querySelectorAll("#show-row > .show-cell[data-date]")) {
        if (cell.dataset.date > after) row.append(document.importNode(cell, true));
      }
      at.last = section.dataset.last;
      at.months.set(section.dataset.month, document.importNode(section, true));
      at.next = section.querySelector("a#next-month")?.href || null;
    } catch {
      at.next = null; // no more
    } finally {
      if (mine === at) {
        at.loading = false;
        requestAnimationFrame(sync);
      }
    }
  };

  // A calendar link (a day, an arrow, Today) to a day the row holds: scroll there, instead of loading the page.
  document.addEventListener("click", (event) => {
    if (!row?.isConnected || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = event.target.closest?.("#cal a[href]");
    if (!link) return;
    const url = new URL(link.href);
    const params = url.searchParams;
    let date;
    if (link.id === "prev-week" || link.id === "next-week") date = plus(at.chosen, link.id === "prev-week" ? -7 : 7);
    else if (params.has("year") && params.has("month")) {
      date = `${params.get("year")}-${params.get("month").padStart(2, "0")}-${(params.get("day") || "1").padStart(2, "0")}`;
    } else date = at.today; // Today
    if (!date || date < at.first || date > at.last) {
      if (link.id === "prev-week" || link.id === "next-week") link.href = address(date).href;
      return; // pages.js loads it
    }
    event.preventDefault();
    event.stopPropagation();
    scrollTo(date, true);
  }, true);

  const start = () => {
    row = document.getElementById("show-row");
    const section = cal();
    if (!row || !section) { row = null; return; }
    const today = section.querySelector(".cal-day.today")?.id.slice(4)
      || new Date(Date.now() - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
    const chosen = section.querySelector(".cal-day.chosen")?.id.slice(4) || section.dataset.first;
    at = { months: new Map(), first: section.dataset.first, last: section.dataset.last, today, chosen,
      next: section.querySelector("a#next-month")?.href || null, loading: false, settle: 0 };
    row.addEventListener("scroll", () => requestAnimationFrame(sync), { passive: true });
    // Pictures loading change nothing sideways (the cards are as wide as they are), so it can go there now.
    scrollTo(chosen, false);
  };

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
  document.addEventListener("mnv:page", start);
})();
