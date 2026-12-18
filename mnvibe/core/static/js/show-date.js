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
