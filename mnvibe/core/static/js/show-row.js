// Shows: the row of shows under the calendar (includes/show_cells.html with row) and the calendar move as one.
// - The row opens scrolled to the chosen day (or the next day with shows).
// - As it scrolls, the calendar follows its leftmost day: that day is the chosen one (the play position), the days in
//   view are lit, the calendar shut shows that day's week, and the date lists and the address follow (the address
//   once it stops, without a new history entry). Into another month, the calendar becomes that month's, rolling up to
//   it (later months) or down (earlier ones) like a reel, while the play position slides along to the day.
// - A day on the calendar, the arrows and Today scroll the row there when it holds that day (bringing in the month
//   next to the ones it has first, if that's where the day is), the play position going straight to that day (shows or
//   not) and staying until the visitor moves the row; otherwise they load the page as before (pages.js).
// - The row brings in more shows only past the calendar's view, and always as far as the next show: going on, once
//   the blank card at its end is in view, as many as fit (or the calendar goes there: the arrows, a day); going back,
//   near its start. Months with no shows are passed by, the time between marked by one narrow blank gap (.show-gap,
//   dated its first day), however long, never stopped on: the row settles on the show before or after it, and the
//   calendar's arrows into it go on to the next show (back: the one before), the calendar going to its day. Past the last show (of the genres ticked: data-shows-to) the end card says "No future
//   shows", and before the first (data-shows-from) a card at the start says "No past shows".
// - Shows far to the right of the view (past twice the row's width beyond it, where it brings them in at one width) go
//   again, a month's grid at a time, so the row doesn't grow without end as it goes back; on again, they come back in.
// - The time now: an orange marker in the row, like today's on the calendar, in the gap before the first show that
//   hasn't ended (data-ends), so those on now are always right of it; while the row holds today, moving each minute.
// - The Genres panel offers the genres of the days the calendar shows (open, its six weeks; shut, its week), of all
//   their shows, ticked or not (#genre-days, from each page brought in), and whichever are ticked, following it.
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
  // The cards at the row's ends, and the blank ones between shows far apart.
  const endCard = () => row.querySelector(":scope > .show-end");
  const startCard = () => row.querySelector(":scope > .show-start");
  const blank = (className, text = "") => {
    const card = Object.assign(document.createElement("div"), { className: `show-cell show-blank ${className}` });
    if (text) card.append(Object.assign(document.createElement("p"), { textContent: text }));
    return card;
  };
  // The end while there are shows to come: a link to the month after (without scripts, the way on; here, clicked or
  // scrolled to, the shows come in).
  const laterCard = () => Object.assign(document.createElement("a"), { className: "show-cell show-blank show-end more", href: at.next, textContent: "Later shows" });
  const gapCard = (date) => {
    const card = blank("show-gap");
    card.dataset.date = date;
    return card;
  };
  // At the end: blank while there are shows to come (scrolled to, they come in), or "No future shows"; at the start,
  // "No past shows" once there are none before.
  const ensureEnds = () => {
    const more = Boolean(at.next) && at.last < at.showsTo;
    const end = endCard();
    if (!end || end.classList.contains("more") !== more) {
      const card = more ? laterCard() : blank("show-end", "No future shows");
      if (end) end.replaceWith(card);
      else row.append(card);
    } else if (more && end.getAttribute("href") !== at.next) end.href = at.next;
    const none = !at.prev || !(at.first > at.showsFrom);
    if (none && !startCard()) row.prepend(blank("show-start", "No past shows"));
    if (!none) startCard()?.remove();
  };
  const weeksOf = (section) => [...section.querySelectorAll(".cal-week:not(.reel-clone)")];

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

  // The row and the play position move in step: 0.75s, quad in-out.
  const TIME = 750;
  const ease = (t) => (t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2);
  // The row's own glide to a place (not the browser's smooth scroll, whose time can't be set), without snapping on the
  // way; a touch, the wheel or a key stops it where it is.
  let gliding = null;
  const stopGlide = () => {
    if (!gliding) return;
    cancelAnimationFrame(gliding.frame);
    gliding.strip.classList.remove("gliding");
    gliding = null;
  };
  const glide = (strip, left, then) => {
    stopGlide();
    if (calm()) {
      strip.scrollLeft = left;
      then?.();
      return;
    }
    strip.classList.add("gliding"); // no snapping on the way (site.css)
    const run = (gliding = { strip, from: strip.scrollLeft, to: left, start: performance.now(), frame: 0 });
    const step = (now) => {
      if (gliding !== run) return;
      const t = Math.min(1, (now - run.start) / TIME);
      strip.scrollLeft = run.from + (run.to - run.from) * ease(t);
      if (t < 1) run.frame = requestAnimationFrame(step);
      else {
        stopGlide();
        then?.();
      }
    };
    run.frame = requestAnimationFrame(step);
  };

  // To a day: its first show, or with none, the nearest show the way it's going (back: the one before), never the gap.
  const scrollTo = (date, smooth, back = false) => {
    const shows = cells().filter((c) => !c.classList.contains("show-gap"));
    let cell = shows.find((c) => c.dataset.date >= date) || shows.at(-1);
    if (!cell) return;
    if (back && cell.dataset.date > date) cell = shows.findLast((c) => c.dataset.date < date) || cell;
    const left = row.scrollLeft + cell.getBoundingClientRect().left - row.getBoundingClientRect().left;
    if (smooth) glide(row, left);
    else {
      stopGlide();
      row.scrollLeft = left;
    }
    sync();
  };

  // The calendar for the month the leftmost day is in, if the row has brought it in: the one it replaces, or null.
  const showMonth = (month) => {
    const now = cal();
    if (!now || now.dataset.month === month || !at.months.has(month)) return null;
    endReel();
    const next = at.months.get(month);
    keepOpen(next);
    at.months.set(now.dataset.month, now);
    now.replaceWith(next);
    return now;
  };

  // Into another month the calendar rolls like a reel: the weeks of the one before scroll up out of sight as the new
  // month's come up from under them (to later months), or down the other way (to earlier ones), over 0.75s, quad in-out,
  // in step with the row. Open, from the old month's six weeks to the new one's; shut, from the old week to the new
  // one, through the weeks between. Copies of the old weeks the new month doesn't have go above (or below) its own,
  // in a strip moving in a clipped frame, and go once it's there.
  const startOf = (week) => {
    if (week.dataset.start) return week.dataset.start;
    const days = [...week.querySelectorAll(".cal-day")];
    const day = days.find((d) => d.id);
    return day ? plus(day.id.slice(4), -days.indexOf(day)) : "";
  };
  let reeling = null;
  function endReel() {
    if (!reeling) return;
    const { frame, strip, motion, blur } = reeling;
    reeling = null;
    motion.cancel();
    cancelAnimationFrame(blur);
    for (const copy of strip.querySelectorAll(".reel-clone")) copy.remove();
    for (const week of strip.querySelectorAll(".reel-show")) week.classList.remove("reel-show");
    frame.replaceWith(...strip.children);
  }
  // The weeks blur up and down as they roll, a little, and past a month or more, twice that (through every week between, none skipped) (an SVG Gaussian blur along the height only),
  // pulsing in and out over the move.
  const BLUR = 14; // px at the middle of the move
  // Two: up and down for the days, sideways for the play position (each one's amount, to set as it moves).
  const blurFilter = () => {
    const amount = document.getElementById("cal-vblur-amount");
    if (amount) return [amount, document.getElementById("cal-hblur-amount")];
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("width", "0");
    svg.setAttribute("height", "0");
    svg.style.position = "absolute";
    svg.innerHTML = '<filter id="cal-vblur" x="0" y="-25%" width="100%" height="150%"><feGaussianBlur id="cal-vblur-amount" stdDeviation="0 0"/></filter>'
      + '<filter id="cal-hblur" x="-100%" y="0" width="300%" height="100%"><feGaussianBlur id="cal-hblur-amount" stdDeviation="0 0"/></filter>';
    document.body.append(svg);
    return [document.getElementById("cal-vblur-amount"), document.getElementById("cal-hblur-amount")];
  };
  const monthsApart = (a, b) => Math.abs((+a.slice(0, 4) * 12 + +a.slice(5, 7)) - (+b.slice(0, 4) * 12 + +b.slice(5, 7)));
  // With fromWeek (shut, moving to another week of the same month: old is the month itself), from that week to the new one;
  // with lag, from that far off it (a roll cut short: above it, or below with less than 0).
  const reel = (old, section, back, fromWeek = null, lag = 0) => {
    if (calm()) return;
    const weeks = weeksOf(section), olds = weeksOf(old);
    if (!weeks.length || !olds.length) return;
    const open = section.classList.contains("open");
    const ends = [startOf(weeks[0]), startOf(weeks.at(-1))];
    // Every week from the old month's to the new one's, none skipped: from the months brought in where it has them,
    // otherwise drawn from a week of the new month with its dates changed (no flyers).
    const known = new Map();
    for (const month of [old, ...at.months.values()]) for (const w of weeksOf(month)) if (!known.has(startOf(w))) known.set(startOf(w), w);
    const between = [];
    if (back) for (let d = plus(ends[1], 7); d <= startOf(olds.at(-1)); d = plus(d, 7)) between.push(d);
    else for (let d = startOf(olds[0]); d < ends[0]; d = plus(d, 7)) between.push(d);
    const drawn = (monday) => {
      const w = weeks[0].cloneNode(true);
      [...w.querySelectorAll(".cal-day")].forEach((day, i) => {
        const date = plus(monday, i);
        day.id = `cal-${date}`;
        day.classList.remove("today", "chosen", "in-view");
        day.classList.toggle("past", date < at.today);
        day.style.removeProperty("--now");
        day.querySelector(".cal-flyers")?.remove();
        const number = day.querySelector(".cal-date");
        if (number) number.textContent = String(+date.slice(8));
      });
      return w;
    };
    const copies = between.map((monday) => {
      const w = known.get(monday) || drawn(monday);
      const copy = w.cloneNode(true);
      copy.dataset.start = monday;
      copy.classList.add("reel-clone");
      for (const mark of copy.querySelectorAll(".cal-playhead")) mark.remove();
      for (const e of copy.querySelectorAll("[id]")) {
        if (e.id.startsWith("cal-")) e.dataset.date = e.id.slice(4);
        e.removeAttribute("id");
      }
      for (const e of copy.querySelectorAll(".chosen, .in-view")) e.classList.remove("chosen", "in-view");
      return copy;
    });
    const shown = weeks.filter((w) => w.getClientRects().length);
    if (!shown.length) return;
    // Where the weeks are once it's done: the frame keeps that place and height.
    const top = shown[0].offsetTop, height = shown.at(-1).offsetTop + shown.at(-1).offsetHeight - top;
    const frame = Object.assign(document.createElement("div"), { className: "cal-reel" });
    const strip = Object.assign(document.createElement("div"), { className: "cal-reel-strip" });
    weeks[0].before(frame);
    frame.append(strip);
    const all = back ? [...weeks, ...copies] : [...copies, ...weeks];
    strip.append(...all);
    const oldTop = fromWeek || (open ? startOf(olds[0]) : startOf(olds.find((w) => !w.classList.contains("cal-more")) || olds[0]));
    const from = all.find((w) => startOf(w) === oldTop) || all[back ? all.length - 1 : 0];
    const to = shown[0];
    const [i, j] = [all.indexOf(from), all.indexOf(to)];
    // Shut, every week the roll passes, and the one next to where it starts that a cut-short roll had partly in view.
    const [lo, hi] = [Math.min(i, j) - (lag > 0 && i <= j ? 1 : 0), Math.max(i, j) + (lag < 0 && i >= j ? 1 : 0)];
    if (!open) for (const w of all.slice(Math.max(0, lo), hi + 1)) w.classList.add("reel-show");
    frame.style.height = `${height}px`;
    frame.style.marginTop = "0px";
    frame.style.marginTop = `${top - frame.offsetTop}px`;
    const easing = "cubic-bezier(0.45, 0, 0.55, 1)";
    // The days fade from the old month's look to the new one's as it rolls (its own days lighter, the others darker
    // and dimmed), in step: each starts from how it looked in the old month and eases to how it looks now.
    const [was, now] = [old.dataset.month, section.dataset.month];
    for (const day of strip.querySelectorAll(".cal-day")) {
      const date = day.dataset.date || (day.id.startsWith("cal-") ? day.id.slice(4) : "");
      if (!date) continue;
      const out = date.slice(0, 7) !== now;
      day.classList.toggle("outside", date.slice(0, 7) !== was);
      const flyers = day.querySelector(".cal-flyers");
      const look = () => [getComputedStyle(day).backgroundColor, getComputedStyle(day).color, flyers && getComputedStyle(flyers).opacity];
      const [bg, color, opacity] = look();
      day.classList.toggle("outside", out);
      const [bg2, color2, opacity2] = look();
      if (bg !== bg2 || color !== color2) day.animate([{ backgroundColor: bg, color, offset: 0 }], { duration: TIME, easing });
      if (flyers && opacity !== opacity2) flyers.animate([{ opacity, offset: 0 }], { duration: TIME, easing });
    }
    const motion = strip.animate([{ translate: `0 ${lag - from.offsetTop}px` }, { translate: `0 ${-to.offsetTop}px` }],
      { duration: TIME, easing });
    reeling = { frame, strip, motion, blur: 0 };
    {
      // Always a little; past a month or more, twice that.
      // Shut, one week high, less again.
      const most = (monthsApart(old.dataset.month, section.dataset.month) >= 2 ? BLUR : BLUR / 2) * (open ? 1 : 0.4);
      const [down, across] = blurFilter(), start = performance.now(), run = reeling;
      strip.classList.add("blurring"); // the days up and down, the play position sideways (site.css)
      const step = (now) => {
        if (reeling !== run) return;
        const t = Math.min(1, (now - start) / TIME);
        const blur = (most * Math.sin(Math.PI * t)).toFixed(2);
        down.setAttribute("stdDeviation", `0 ${blur}`);
        across.setAttribute("stdDeviation", `${blur} 0`);
        if (t < 1) run.blur = requestAnimationFrame(step);
      };
      run.blur = requestAnimationFrame(step);
    }
    motion.onfinish = () => { if (reeling?.motion === motion) endReel(); };
  };

  // The play position: one marker in the chosen day's week, gliding along it (site.css). Into another week it leaves
  // its old one (if that's showing) off the side it's heading away from and comes into the new one from the other:
  // back in time, out to the left and in from the right. With jump (a calendar brought in, the page arriving, the
  // window resized) it's put there at once.
  // With carry (the marker as it stood in the calendar just swapped out for another month's: where along its week, its
  // day), it slides from there along the day's week in the new month's calendar, as that rolls in (reel).
  const place = (section, date, jump, carry) => {
    const day = section?.querySelector(`#cal-${date}`);
    if (!day) return;
    const week = day.closest(".cal-week");
    let head = section.querySelector(".cal-playhead:not(.ghost)");
    if (!head) head = Object.assign(document.createElement("span"), { className: "cal-playhead" });
    head.setAttribute("aria-hidden", "true");
    const weeks = weeksOf(section);
    const from = head.parentElement, was = head.dataset.date;
    if (!jump && !carry && from === week && was === date) return; // already there, or on its way (the row scrolls on)
    for (const motion of head.getAnimations()) motion.cancel();
    for (const ghost of section.querySelectorAll(".cal-playhead.ghost")) ghost.remove(); // a run still under way
    // On today it rounds the orange one once it's there (site.css); on its way it's itself.
    head.classList.remove("on-today");
    clearTimeout(head.resting);
    if (date === at?.today) {
      if (jump || calm()) head.classList.add("on-today");
      else head.resting = setTimeout(() => { if (head.dataset.date === at.today) head.classList.add("on-today"); }, TIME);
    }
    // On today it stands at the time of day, on the orange one (--now, site.css).
    const now = day.classList.contains("today") ? parseFloat(day.style.getPropertyValue("--now")) || 0 : 0;
    const target = day.offsetLeft - 14 + now * (day.offsetWidth + 2);
    const x = `${target}px 0`;
    section.classList.add("playing");
    const off = (row, right) => (right ? row.clientWidth + 14 : -40); // past the week's ends, where it's clipped
    if (carry && !jump && !calm()) {
      // Always the way it's going, like a play position reading line by line: to a later month left to right, out past
      // the end of the week it was in, across every week after it to the day's (rolling up through the frame), and in
      // from the left; to an earlier one right to left, up through every week before. Only within one week, the way
      // it's going already, it just glides.
      const back = date < carry.date;
      week.append(head);
      head.classList.add("snap");
      head.dataset.date = date;
      const rows = [...section.querySelectorAll(".cal-week")]; // the month's and, as it rolls, the old one's (reel)
      const old = rows.find((w) => startOf(w) === carry.week);
      if (old === week && (back ? target <= carry.x : target >= carry.x)) {
        head.style.translate = `${carry.x}px 0`;
        void head.offsetWidth; // from there,
        head.classList.remove("snap");
        head.style.translate = x; // it glides to the day
        return;
      }
      head.style.translate = x;
      const [a, b] = [rows.indexOf(old), rows.indexOf(week)];
      const between = back ? rows.slice(b + 1, a < 0 ? rows.length : a).reverse() : rows.slice(a + 1, b);
      const legs = [];
      if (old) legs.push({ row: old, start: carry.x, end: off(old, !back) });
      for (const row of between) legs.push({ row, start: off(row, back), end: off(row, !back) });
      legs.push({ row: week, start: off(week, back), end: target, last: true });
      run(head, legs);
      return;
    }
    if (!jump && !carry && from === week) {
      head.classList.remove("snap");
      head.style.translate = x; // glides there
      head.dataset.date = date;
      return;
    }
    const crossing = !jump && !carry && from && was && !calm();
    week.append(head);
    head.classList.add("snap");
    const before = parseFloat(head.style.translate) || 0;
    head.style.translate = x;
    head.dataset.date = date;
    if (!crossing) return;
    // Like a play position running on through the lines: out past its week's end, across each whole week between
    // (those showing), and in to the day, over 0.75s in quad in-out as one run (each week's part drawn from the one
    // curve). Back in time, the other way.
    const back = date < was;
    const shown = (row) => row.getClientRects().length > 0;
    const [a, b] = [weeks.indexOf(from), weeks.indexOf(week)];
    const between = a < b ? weeks.slice(a + 1, b) : weeks.slice(b + 1, a).reverse();
    const legs = [];
    if (shown(from)) legs.push({ row: from, start: before, end: off(from, !back) });
    for (const row of between.filter(shown)) legs.push({ row, start: off(row, back), end: off(row, !back) });
    legs.push({ row: week, start: off(week, back), end: target, last: true });
    run(head, legs);
  };

  // A run of legs (a week each, from one place along it to another) as one move over 0.75s, quad in-out, each leg's
  // part drawn from the one curve; the last is the marker itself, the others copies that go once they're done.
  const run = (head, legs) => {
    const total = legs.reduce((sum, leg) => sum + Math.abs(leg.end - leg.start), 0) || 1;
    const when = (y) => (y <= 0.5 ? Math.sqrt(y / 2) : 1 - Math.sqrt((1 - y) / 2)); // its inverse: how far in time
    let done = 0; // of the distance
    for (const leg of legs) {
      const length = Math.abs(leg.end - leg.start);
      const [t0, t1] = [when(done / total) * TIME, when(Math.min(1, (done + length) / total)) * TIME];
      const frames = [];
      for (let k = 0; k <= 12; k++) {
        const t = t0 + ((t1 - t0) * k) / 12;
        const part = length ? Math.min(1, Math.max(0, (ease(t / TIME) * total - done) / length)) : 1;
        frames.push({ translate: `${leg.start + (leg.end - leg.start) * part}px 0`, offset: k / 12 });
      }
      done += length;
      let mark = head;
      if (!leg.last) { // a copy for each week it passes through, out of sight past the ends until its turn
        mark = head.cloneNode();
        mark.classList.add("ghost");
        leg.row.append(mark);
      }
      const motion = mark.animate(frames, { duration: Math.max(1, t1 - t0), delay: t0, fill: leg.last ? "backwards" : "both" });
      if (!leg.last) motion.onfinish = motion.oncancel = () => mark.remove();
    }
  };

  // The Genres panel's boxes: those of the days the calendar shows, from and to, and the ticked ones.
  const mergeGenres = (doc) => {
    const data = doc.getElementById("genre-days");
    if (!data) return;
    try {
      const { days, names } = JSON.parse(data.textContent);
      Object.assign(at.genres.days, days);
      Object.assign(at.genres.names, names);
    } catch { /* none */ }
  };
  const offer = (from, to) => {
    const box = document.querySelector("details.list-filter fieldset.genres");
    if (!box || !from || !to) return;
    const want = new Set();
    for (const [day, slugs] of Object.entries(at.genres.days)) if (day >= from && day <= to) for (const slug of slugs) want.add(slug);
    for (const input of box.querySelectorAll("input[name=genre]:checked")) want.add(input.value);
    const key = [...want].sort().join(" ");
    if (key === at.offered) return;
    at.offered = key;
    const have = new Map([...box.querySelectorAll("input[name=genre]")].map((input) => [input.value, input.closest("label")]));
    for (const slug of want) { // one first seen in a month brought in: in its place by name
      const name = at.genres.names[slug];
      if (have.has(slug) || !name) continue;
      const label = document.createElement("label");
      label.append(Object.assign(document.createElement("input"), { type: "checkbox", name: "genre", value: slug }), ` ${name}`);
      const after = [...box.querySelectorAll("label")].find((l) => l.textContent.trim().localeCompare(name, undefined, { sensitivity: "base" }) > 0);
      if (after) after.before(label);
      else box.append(label);
      have.set(slug, label);
    }
    for (const [slug, label] of have) label.hidden = !want.has(slug);
  };

  // The orange marker of the time now, before the first show not over yet.
  const placeNow = () => {
    if (!row?.isConnected) return;
    let mark = row.querySelector(":scope > .show-now");
    if (at.today < at.first || at.today > at.last) { mark?.remove(); return; }
    const now = Date.now();
    const next = cells().find((cell) => cell.dataset.ends && Date.parse(cell.dataset.ends) >= now)
      || endCard() || null;
    if (!mark) mark = Object.assign(document.createElement("div"), { className: "show-now" });
    mark.setAttribute("aria-hidden", "true");
    if (next && mark.nextElementSibling === next) return;
    const box = row.getBoundingClientRect(), anchor = cells().find((c) => c.getBoundingClientRect().right > box.left);
    const was = anchor?.getBoundingClientRect().left;
    if (next) next.before(mark);
    else row.append(mark);
    // Between two shows of one day, that day's heading runs on over the marker's room too (--past-now, site.css).
    for (const cell of row.querySelectorAll(":scope > .show-cell[style*='--past-now']")) cell.style.removeProperty("--past-now");
    const before = mark.previousElementSibling;
    if (before?.dataset.date && before.dataset.date === next?.dataset.date) {
      const first = cells().find((c) => c.dataset.date === before.dataset.date && c.classList.contains("day-start"));
      first?.style.setProperty("--past-now", "1");
    }
    if (anchor) row.scrollLeft += anchor.getBoundingClientRect().left - was; // the shows in view stay put
  };

  const sync = () => {
    if (!row?.isConnected) return;
    if (row.classList.contains("dragging")) return; // dragged with a mouse: the calendar waits until it's let go
    const box = row.getBoundingClientRect();
    const seen = new Set();
    let first = null;
    for (const cell of cells()) {
      if (cell.classList.contains("show-gap")) continue; // the time with no shows: the calendar goes on to the next show
      const b = cell.getBoundingClientRect();
      if (b.right > box.left + 30 && b.left < box.right - 30) {
        seen.add(cell.dataset.date);
        first ??= cell.dataset.date;
      }
    }
    // Arriving, the chosen day (today, at first) keeps the play position, even with no shows of its own, until the
    // visitor moves the row or the calendar themselves.
    // The blank card at the end within a row's width of the view: the next month's shows, before it's reached (each load,
    // the next, while it's still that near).
    const end = endCard();
    if (end?.classList.contains("more") && end.getBoundingClientRect().left < box.right + row.clientWidth) more(); // a row ahead
    unload(); // two rows ahead and more: gone
    if (end && end.getBoundingClientRect().left <= box.left + 30) first ??= at.last; // scrolled right to it
    if (at.hold) first = at.hold;
    if (!first) return;
    const was = cal()?.querySelector(".cal-playhead:not(.ghost)");
    const carry = was?.parentElement ? { x: parseFloat(was.style.translate) || 0, date: was.dataset.date, week: startOf(was.parentElement) } : null;
    const month = first.slice(0, 7);
    const swapped = showMonth(month);
    const section = cal();
    // A day in a month before the ones brought in (the row dragged past them): bring it in.
    if (month < section.dataset.month && !at.months.has(month)) less(true);
    for (const day of section.querySelectorAll("a.cal-day[id]")) {
      const date = day.id.slice(4);
      day.classList.toggle("in-view", seen.has(date));
      day.classList.toggle("chosen", date === first);
    }
    // Shut, the calendar shows the leftmost day's week.
    const chosen = section.querySelector(`#cal-${first}`);
    const shown = !swapped && weeksOf(section).find((w) => !w.classList.contains("cal-more"));
    // Shut, a week asked for while the last roll is still going: the new one carries on from where that has got to
    // (lag: how far off its week it is, a week at most), instead of the calendar jumping there.
    const fold = section.querySelector("#cal-fold")?.getAttribute("aria-expanded") === "true";
    const rolls = shown && chosen && !fold && !shown.contains(chosen);
    let lag = 0;
    if (rolls && reeling) {
      const y = parseFloat(getComputedStyle(reeling.strip).translate.split(" ")[1]) || 0;
      const week = shown.offsetHeight + 2;
      lag = Math.max(-week, Math.min(week, y + shown.offsetTop));
      endReel();
    }
    if (chosen) {
      for (const week of weeksOf(section)) week.classList.toggle("cal-more", !week.contains(chosen));
    }
    // Shut, into another week of the month: it rolls there like a month (up to later weeks, down to earlier).
    if (rolls) reel(section, section, startOf(chosen.closest(".cal-week")) < startOf(shown), startOf(shown), lag);
    // The genres on offer: the days it shows.
    const week = chosen?.closest(".cal-week");
    // Open or shut by the fold arrow, which says so at once: the calendar stays .open until it has finished shutting.
    const open = section.querySelector("#cal-fold")?.getAttribute("aria-expanded") === "true";
    if (open || !week) offer(section.dataset.first, section.dataset.last);
    else offer(startOf(week), plus(startOf(week), 6));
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
    if (swapped) reel(swapped, section, month < swapped.dataset.month);
    place(section, first, swapped && !carry, swapped ? carry : null);
    at.chosen = first;
    clearTimeout(at.settle);
    at.settle = setTimeout(() => {
      const url = address(first);
      if (!at.hold && url.href !== location.href) history.replaceState(history.state, "", url);
    }, 300);
    less();
  };

  // The next month's shows (those after the days the row already has) and its calendar: at the row's end, or when the
  // calendar goes there.
  // less, forced, whatever the row's place. Each gives the load under way, if any, to wait on.
  const more = () => {
    if (at.loading) return at.loading;
    if (!at.next) return Promise.resolve();
    const mine = at;
    return (at.loading = (async () => { try {
      let gap = null; // the first day with no shows, once a month has none
      for (let tries = 0; at.next && tries < 60; tries++) {
        const response = await fetch(at.next, { credentials: "same-origin" });
        if (!response.ok) throw new Error(response.status);
        const doc = new DOMParser().parseFromString(await response.text(), "text/html");
        if (mine !== at) return; // another page came in meanwhile
        const section = doc.getElementById("cal");
        if (!section) throw new Error("no calendar");
        mergeGenres(doc);
        const after = at.last;
        const coming = [...doc.querySelectorAll("#show-row > .show-cell[data-date]:not(.show-blank)")]
          .filter((cell) => cell.dataset.date > after).map((cell) => document.importNode(cell, true));
        at.last = section.dataset.last;
        at.months.set(section.dataset.month, document.importNode(section, true));
        at.next = section.querySelector("a#next-month")?.href || null;
        if (!coming.length) { // none that month: on to the next, if there are shows to come
          gap ??= plus(after, 1);
          if (!(at.last < at.showsTo)) break;
          continue;
        }
        if (gap && !cells().at(-1)?.classList.contains("show-gap")) coming.unshift(gapCard(gap)); // one, however long
        if (endCard()) endCard().before(...coming);
        else row.append(...coming);
        break;
      }
    } catch {
      at.next = null; // no more
    } finally {
      if (mine === at) {
        ensureEnds();
        placeNow();
        at.loading = null;
        requestAnimationFrame(sync);
      }
    } })());
  };

  // Near the start of the row: the months before, from their pages, put on its left without moving what's in view.
  // Months with no shows are passed by, on back to one with shows; the time between, one blank card.
  const less = (force) => {
    if (at.loadingBack) return at.loadingBack;
    if (!at.prev || !(at.first > at.showsFrom) || (!force && row.scrollLeft > 2.5 * row.clientWidth)) return Promise.resolve();
    const mine = at;
    return (at.loadingBack = (async () => { try {
      let gap = null; // the last day with no shows, once a month has none
      for (let tries = 0; at.prev && tries < 60; tries++) {
        const response = await fetch(at.prev, { credentials: "same-origin" });
        if (!response.ok) throw new Error(response.status);
        const doc = new DOMParser().parseFromString(await response.text(), "text/html");
        if (mine !== at) return; // another page came in meanwhile
        const section = doc.getElementById("cal");
        if (!section) throw new Error("no calendar");
        mergeGenres(doc);
        const before = at.first;
        const earlier = [...doc.querySelectorAll("#show-row > .show-cell[data-date]:not(.show-blank)")]
          .filter((cell) => cell.dataset.date < before).map((cell) => document.importNode(cell, true));
        at.first = section.dataset.first;
        at.months.set(section.dataset.month, document.importNode(section, true));
        at.prev = section.querySelector("a#prev-month")?.href || null;
        if (!earlier.length) { // none that month: on back, if there are shows before
          gap ??= plus(before, -1);
          if (!(at.first > at.showsFrom)) break;
          continue;
        }
        if (gap && !cells()[0]?.classList.contains("show-gap")) earlier.push(gapCard(gap));
        // Shows begun before the earliest grid (long ones) are in the earlier page too, in their place: theirs stay.
        const width = row.scrollWidth, left = row.scrollLeft;
        for (const cell of cells().filter((c) => c.dataset.date < before && !c.classList.contains("show-blank"))) cell.remove();
        if (startCard()) startCard().after(...earlier);
        else row.prepend(...earlier);
        const shift = row.scrollWidth - width;
        row.scrollLeft = left + shift;
        row.dispatchEvent(new CustomEvent("mnv:shift", { detail: shift })); // a drag under way carries on from there
        break;
      }
    } catch {
      at.prev = null; // no more
    } finally {
      if (mine === at) {
        ensureEnds();
        placeNow();
        at.loadingBack = null;
        requestAnimationFrame(sync);
      }
    } })());
  };

  // Far to the right of the view, the shows go again: those after the last day of the latest month's grid (from the
  // calendar's month on) whose later shows are all more than two of the row's widths beyond it, twice as far as more()
  // looks, so the two never take turns. The row is then as if it had brought in no further: more() brings them back.
  // Not while the row glides or holds a day (it may be heading there), nor while a month is coming in.
  const unload = () => {
    const now = cal()?.dataset.month;
    if (!now || at.loading || at.hold || gliding) return;
    const keep = row.getBoundingClientRect().right + 2 * row.clientWidth;
    const all = cells();
    let cut = null;
    for (const month of [...new Set([now, ...at.months.keys()])].filter((m) => m >= now).sort().reverse()) {
      const section = month === now ? cal() : at.months.get(month);
      const gone = all.filter((cell) => cell.dataset.date > section.dataset.last);
      if (!gone.length) continue;
      if (!gone.every((cell) => cell.getBoundingClientRect().left > keep)) break; // nearer ones too: no earlier month will do
      cut = section;
    }
    if (!cut) return;
    for (const cell of all) if (cell.dataset.date > cut.dataset.last) cell.remove();
    for (const month of [...at.months.keys()]) if (month > cut.dataset.month) at.months.delete(month);
    at.last = cut.dataset.last;
    at.next = cut.querySelector("a#next-month")?.href || null;
    ensureEnds();
    placeNow();
  };

  // A calendar link (a day, an arrow, Today) to a day the row holds: scroll there, instead of loading the page.
  document.addEventListener("click", async (event) => {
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
    if (link.id === "prev-week" || link.id === "next-week") link.href = address(date).href;
    // Outside the calendars the row has brought in, and past the months next to them: that day's page.
    const month = date?.slice(0, 7);
    const near = (m) => m && month <= m.slice(0, 7);
    const after = (m) => m && month >= m.slice(0, 7);
    const nextMonth = at.next && new URL(at.next).searchParams, prevMonth = at.prev && new URL(at.prev).searchParams;
    const key = (p) => p && `${p.get("year")}-${String(p.get("month")).padStart(2, "0")}`;
    if (!date || (date < at.first && !after(key(prevMonth))) || (date > at.last && !near(key(nextMonth)))) return; // pages.js loads it
    event.preventDefault();
    event.stopPropagation();
    // Its month first, if it isn't in yet, so the calendar rolls to it once, not after the row has got there.
    const mine = at;
    for (let tries = 0; tries < 3 && mine === at && !at.months.has(month) && month !== cal()?.dataset.month; tries++) {
      const before = at.months.size;
      await (month > cal().dataset.month ? more() : less(true));
      if (at.months.size === before) break;
    }
    if (mine !== at) return;
    if (date < at.first || date > at.last) { // couldn't: the page
      location.assign(link.href);
      return;
    }
    // The arrows into the time with no shows (a gap): on past it to the next show, or back to the one before.
    if (/^(prev|next)-(week|month)$/.test(link.id)) {
      const back = date < at.chosen;
      const shows = cells().filter((c) => !c.classList.contains("show-gap"));
      const [before, after] = [shows.findLast((c) => c.dataset.date < date), shows.find((c) => c.dataset.date >= date)];
      const gap = before && after && after.dataset.date > date
        && cells().some((c) => c.classList.contains("show-gap") && before.compareDocumentPosition(c) & Node.DOCUMENT_POSITION_FOLLOWING
          && c.compareDocumentPosition(after) & Node.DOCUMENT_POSITION_FOLLOWING);
      if (gap) date = back ? before.dataset.date : after.dataset.date;
    }
    // The play position goes to the day asked for, shows or not, in one move, and stays while the row scrolls there.
    at.hold = date;
    const asked = link.id === "today" ? url : address(date);
    if (asked.href !== location.href) history.replaceState(history.state, "", asked);
    scrollTo(date, true, date < at.chosen);
  }, true);

  // With a mouse, the row can be dragged sideways (touch swipes it already; it has no scrollbar, site.css). It
  // counts as a drag once it has moved a few pixels, so a click on a card still opens it; the click that ends a drag is
  // dropped. Let go, it settles on the nearest card, or, flicked, the next one the way it was going: never further.
  const drag = (strip) => {
    let down = null;
    strip.addEventListener("mnv:shift", (event) => {
      if (down) down.left += event.detail;
      if (gliding?.strip === strip) { gliding.from += event.detail; gliding.to += event.detail; }
    });
    strip.addEventListener("dragstart", (event) => event.preventDefault()); // not the flyers or links themselves
    strip.addEventListener("pointerdown", (event) => {
      if (event.pointerType !== "mouse" || event.button !== 0) return;
      if (event.clientY > strip.getBoundingClientRect().top + strip.clientTop + strip.clientHeight) return; // the scrollbar
      down = { x: event.clientX, left: strip.scrollLeft, id: event.pointerId, dragging: false, moves: [] };
    });
    strip.addEventListener("pointermove", (event) => {
      if (!down || event.pointerId !== down.id) return;
      const dx = event.clientX - down.x;
      if (!down.dragging) {
        if (Math.abs(dx) < 6) return;
        down.dragging = true;
        strip.setPointerCapture(down.id);
        strip.classList.add("dragging"); // no snapping or text selection while it moves (site.css)
      }
      strip.scrollLeft = down.left - dx;
      down.moves.push({ x: event.clientX, t: event.timeStamp });
      if (down.moves.length > 5) down.moves.shift();
    });
    const up = (event) => {
      if (!down || event.pointerId !== down.id) return;
      const was = down;
      down = null;
      if (!was.dragging) return;
      const [a, b] = [was.moves[0], was.moves.at(-1)];
      const speed = a && b && b.t > a.t ? (b.x - a.x) / (b.t - a.t) : 0; // px per ms over the last few moves; less is leftward
      const all = [...strip.querySelectorAll(":scope > .show-cell:not(.show-gap)")]; // never on a gap: past it
      const origin = all[0]?.offsetLeft ?? 0;
      const starts = all.map((cell) => cell.offsetLeft - origin);
      const now = strip.scrollLeft;
      let i = starts.reduce((best, x, n) => (Math.abs(x - now) < Math.abs(starts[best] - now) ? n : best), 0);
      if (speed < -0.3 && starts[i] <= now) i = Math.min(i + 1, starts.length - 1);
      if (speed > 0.3 && starts[i] >= now) i = Math.max(i - 1, 0);
      // Snapping stays off until it gets there, so the two don't pull against each other.
      strip.classList.remove("dragging");
      glide(strip, starts[i] ?? now);
      requestAnimationFrame(sync); // the calendar catches up, now it's let go
      // The click the browser sends right after letting go, if any: dropped, and only that one.
      const drop = (click) => { click.preventDefault(); click.stopPropagation(); };
      strip.addEventListener("click", drop, { capture: true, once: true });
      setTimeout(() => strip.removeEventListener("click", drop, { capture: true }), 0);
    };
    strip.addEventListener("pointerup", up);
    strip.addEventListener("pointercancel", up);
  };

  const start = () => {
    row = document.getElementById("show-row");
    const section = cal();
    if (!row || !section) { row = null; return; }
    const today = section.querySelector(".cal-day.today")?.id.slice(4)
      || new Date(Date.now() - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
    const chosen = section.querySelector(".cal-day.chosen")?.id.slice(4) || section.dataset.first;
    at = { months: new Map(), first: section.dataset.first, last: section.dataset.last, today, chosen, hold: chosen,
      next: section.querySelector("a#next-month")?.href || null, prev: section.querySelector("a#prev-month")?.href || null,
      loading: null, loadingBack: null, settle: 0,
      showsFrom: row.dataset.showsFrom || "", showsTo: row.dataset.showsTo || "", genres: { days: {}, names: {} }, offered: null };
    mergeGenres(document);
    row.addEventListener("scroll", () => { requestAnimationFrame(sync); retab(); }, { passive: true });
    new MutationObserver(retab).observe(row, { childList: true });
    row.addEventListener("click", (event) => {
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      if (!event.target.closest?.(".show-end.more")) return;
      event.preventDefault();
      more();
    });
    drag(row);
    const mine = () => { at.hold = null; stopGlide(); };
    for (const type of ["pointerdown", "wheel", "touchstart", "keydown"]) row.addEventListener(type, mine, { passive: true });
    // Pictures loading change nothing sideways (the cards are as wide as they are), so it can go there now.
    ensureEnds();
    placeNow();
    scrollTo(chosen, false);
    retab();
  };

  // Tab reaches only the cards wholly in view: past the last one it goes on down the page (back, up it), never
  // scrolling the row on to more shows. The arrow keys scroll the row; the cards they bring in can then be tabbed to.
  const tabs = () => {
    if (!row?.isConnected) return;
    const box = row.getBoundingClientRect();
    for (const cell of row.querySelectorAll(":scope > .show-cell")) {
      const b = cell.getBoundingClientRect();
      const shown = b.left >= box.left - 1 && b.right <= box.right + 1;
      for (const el of cell.querySelectorAll("a[href], button")) {
        if (shown) { if (el.hasAttribute("data-untabbed")) { el.removeAttribute("tabindex"); el.removeAttribute("data-untabbed"); } }
        else if (!el.hasAttribute("data-untabbed") && !el.hasAttribute("tabindex")) { el.tabIndex = -1; el.setAttribute("data-untabbed", ""); }
      }
    }
  };
  let tabbing = 0;
  const retab = () => { cancelAnimationFrame(tabbing); tabbing = requestAnimationFrame(tabs); };

  // Folded open or shut (show-date.js), the calendar shows more days or fewer: their genres.
  document.addEventListener("click", (event) => {
    if (row?.isConnected && event.target.closest?.("#cal-fold")) setTimeout(sync);
  });
  addEventListener("resize", () => { if (row?.isConnected) { place(cal(), at.chosen, true); retab(); } });
  // On today, it keeps up with the orange one as the time moves on (show-date.js moves that each minute).
  setInterval(() => {
    placeNow();
    const head = row?.isConnected && cal()?.querySelector(".cal-playhead:not(.ghost)");
    if (head && head.dataset.date === at.today && !head.getAnimations().length) place(cal(), at.today, true);
  }, 60e3);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
  document.addEventListener("mnv:page", start);
})();
