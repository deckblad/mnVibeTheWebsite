// The fold arrow on Shows' calendar (includes/show_calendar.html) opens it from the chosen day's week to its whole month, and
// shuts it, in place: the other weeks grow in above and below it in 0.5s quart in-out, squashed flat at first, as the
// Filter panel opens (filter.js). Clicked again while moving, it turns back from where it is. Opened, it stays open
// for the visit (session storage, read by the template as the calendar arrives): moving around it, and coming back to
// Shows. No motion for visitors who ask for less, or with motion graphics off.
(() => {
  const KEY = "mnvibe-calendar";
  const calm = () => document.documentElement.classList.contains("no-motion") || matchMedia("(prefers-reduced-motion: reduce)").matches;
  const moving = new WeakMap();

  const turn = (cal, fold) => {
    const open = fold.getAttribute("aria-expanded") !== "true";
    fold.setAttribute("aria-expanded", open);
    fold.title = open ? "Collapse" : "Expand"; // what a click does next
    fold.setAttribute("aria-label", fold.title);
    try { sessionStorage.setItem(KEY, open ? "open" : "shut"); } catch { /* not kept */ }
    if (calm()) {
      for (const motion of moving.get(cal) || []) motion.cancel();
      moving.delete(cal);
      cal.classList.toggle("open", open);
      return;
    }
    if (moving.has(cal)) return moving.get(cal).forEach((motion) => motion.reverse());
    cal.classList.add("open");
    const timing = { duration: 500, easing: "cubic-bezier(0.76, 0, 0.24, 1)", fill: "both", direction: open ? "normal" : "reverse" };
    const motions = [...cal.querySelectorAll(".cal-more")].flatMap((row) => {
      const { height, marginTop, marginBottom } = getComputedStyle(row);
      return [
        row.animate({ height: ["0px", height], marginTop: ["0px", marginTop], marginBottom: ["0px", marginBottom], opacity: [0, 1] }, timing),
        ...[...row.children].map((day) => day.animate({ transform: ["scaleY(0)", "scaleY(1)"], transformOrigin: ["top", "top"] }, timing)),
      ];
    });
    if (!motions.length) return cal.classList.toggle("open", open);
    moving.set(cal, motions);
    motions[0].onfinish = () => {
      moving.delete(cal);
      cal.classList.toggle("open", fold.getAttribute("aria-expanded") === "true");
      motions.forEach((motion) => motion.cancel());
    };
  };

  document.addEventListener("click", (event) => {
    const fold = event.target.closest?.("#cal-fold");
    if (fold) turn(fold.closest(".cal"), fold);
  });
})();

// The date lists on Shows' calendar (includes/show_calendar.html): picking a year or month refills the Day list with that month's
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

// Today's mark on Shows' calendar stands at the time of day in Central time (site.css, --now, set by the server as the
// page is made): moved on each minute.
(() => {
  const clock = new Intl.DateTimeFormat("en-US", { timeZone: "America/Chicago", hour: "numeric", minute: "numeric", second: "numeric", hourCycle: "h23" });
  const tick = () => {
    const parts = Object.fromEntries(clock.formatToParts(new Date()).map(({ type, value }) => [type, Number(value)]));
    const gone = ((parts.hour * 60 + parts.minute) * 60 + parts.second) / 86400;
    for (const day of document.querySelectorAll(".cal-day.today")) day.style.setProperty("--now", gone.toFixed(4));
  };
  setInterval(tick, 60000);
  document.addEventListener("mnv:page", tick);
})();
