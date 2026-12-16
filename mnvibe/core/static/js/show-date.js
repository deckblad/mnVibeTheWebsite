// The calendar on Shows (includes/show_calendar.html) opens from the chosen day's week to its whole month, and shuts,
// in place: the other weeks grow in above and below it in 1s quart in-out, squashed flat at first, as the Filter panel
// opens (filter.js). Clicked again while moving, it turns back from where it is. No motion for visitors who ask for
// less, or with motion graphics off. Without this script the same link loads the page with the calendar the other way.
(() => {
  const calm = () => document.documentElement.classList.contains("no-motion") || matchMedia("(prefers-reduced-motion: reduce)").matches;
  const moving = new WeakMap();

  // The page's other links and forms keep the calendar as it is now, and so does the address (for Back and reloading).
  const keep = (cal, open) => {
    const set = (address) => {
      const url = new URL(address, location.href);
      if (open) url.searchParams.set("calendar", "month");
      else url.searchParams.delete("calendar");
      return url;
    };
    const page = cal.closest("main");
    for (const link of page.querySelectorAll("a[href]")) {
      // The arrows have a set of their own for each way.
      if (new URL(link.href).pathname === location.pathname && !link.closest("[data-unit]")) link.href = set(link.href);
    }
    for (const form of page.querySelectorAll("form")) {
      form.querySelector("[name=calendar]")?.remove();
      if (open) form.prepend(Object.assign(document.createElement("input"), { type: "hidden", name: "calendar", value: "month" }));
    }
    history.replaceState(history.state, "", set(location.href));
    const toggle = cal.querySelector(".cal-toggle"), other = set(location.href);
    if (open) other.searchParams.delete("calendar");
    else other.searchParams.set("calendar", "month");
    toggle.href = other;
  };

  const turn = (cal) => {
    const toggle = cal.querySelector(".cal-toggle"), open = toggle.getAttribute("aria-expanded") !== "true";
    toggle.setAttribute("aria-expanded", open);
    for (const item of cal.closest("main").querySelectorAll("[data-unit]")) item.hidden = (item.dataset.unit === "month") !== open;
    keep(cal, open);
    if (calm()) {
      for (const motion of moving.get(cal) || []) motion.cancel();
      moving.delete(cal);
      cal.classList.toggle("open", open);
      return;
    }
    cal.classList.add("struck");
    if (moving.has(cal)) return moving.get(cal).forEach((motion) => motion.reverse());
    cal.classList.add("open");
    const timing = { duration: 1000, easing: "cubic-bezier(0.76, 0, 0.24, 1)", fill: "both", direction: open ? "normal" : "reverse" };
    const motions = [...cal.querySelectorAll(".cal-more")].flatMap((row) => {
      const { height, marginTop } = getComputedStyle(row);
      return [
        row.animate({ height: ["0px", height], marginTop: ["0px", marginTop], opacity: [0, 1] }, timing),
        ...[...row.children].map((day) => day.animate({ transform: ["scaleY(0)", "scaleY(1)"], transformOrigin: ["top", "top"] }, timing)),
      ];
    });
    if (!motions.length) return;
    moving.set(cal, motions);
    motions[0].onfinish = () => {
      moving.delete(cal);
      cal.classList.toggle("open", toggle.getAttribute("aria-expanded") === "true");
      motions.forEach((motion) => motion.cancel());
    };
  };

  // Before pages.js, which would fetch the link's page.
  document.addEventListener("click", (event) => {
    const toggle = event.target.closest?.(".cal-toggle");
    if (!toggle || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    turn(toggle.closest(".cal"));
  }, true);
  document.addEventListener("keydown", (event) => { // a button's other key
    if (event.key !== " " || !event.target.matches?.(".cal-toggle")) return;
    event.preventDefault();
    event.target.click();
  });
})();

// The date lists on Shows (includes/show_calendar.html): picking a year or month refills the Day list with that month's
// days, on the 1st, so the list never offers a day the month doesn't have and none of its shows are skipped. How many
// shows each day has comes from that month's own page a moment later. Go opens the day.
(() => {
  let loading = null;
  document.addEventListener("change", (event) => {
    const form = event.target.closest?.(".date-pick form");
    if (!form || !event.target.matches("[name=year], [name=month]")) return;
    const { year, month, day } = form.elements;
    const name = new Intl.DateTimeFormat("en-US", { weekday: "short" });
    const label = (d) => `${d}${d < 10 ? "\u00a0\u00a0" : "\u00a0"}${name.format(new Date(year.value, month.value - 1, d))}`;
    const last = new Date(year.value, month.value, 0).getDate();
    day.replaceChildren(...Array.from({ length: last }, (_, i) => new Option(label(i + 1), i + 1)));
    day.value = 1;

    loading?.abort();
    loading = new AbortController();
    const url = `${form.getAttribute("action")}?${new URLSearchParams(new FormData(form))}`;
    fetch(url, { signal: loading.signal, credentials: "same-origin" })
      .then((response) => (response.ok ? response.text() : Promise.reject(new Error(response.status))))
      .then((html) => {
        const counted = new DOMParser().parseFromString(html, "text/html").querySelectorAll(".date-pick [name=day] option");
        if (counted.length === day.options.length) counted.forEach((option, i) => { day.options[i].text = option.text; });
      })
      .catch(() => { /* the days without their counts will do */ });
  });
})();
