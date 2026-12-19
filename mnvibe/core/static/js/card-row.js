// Rows of cards that scroll sideways, like Shows' (show-row.js): the home page's lists (core/home.html) and /media's
// (releases/media_list.html). On /media a row is paged (data-page on each card): the links at its ends to the newer
// (.row-newer) and older (.row-more) items are replaced by them as either end nears, about a row's width ahead. Back on
// the page, a row opens at the page of the card that was leftmost, at that card, and brings in the rest from there.
// With a mouse a row can be dragged too (touch swipes it already). It counts as a drag once it has moved a few pixels, so
// a click on a card still opens it, and the click that ends a drag is dropped. Let go, it settles on the nearest card,
// or, flicked, the next one the way it was going. Listened for on the document, so rows pages.js swaps in work too.
(() => {
  let down = null;
  const cards = (strip) => [...strip.querySelectorAll(":scope > .show-cell")];
  document.addEventListener("dragstart", (event) => { if (event.target.closest?.(".card-row")) event.preventDefault(); });
  document.addEventListener("pointerdown", (event) => {
    const strip = event.target.closest?.(".card-row");
    if (!strip || event.pointerType !== "mouse" || event.button !== 0) return;
    if (event.clientY > strip.getBoundingClientRect().top + strip.clientTop + strip.clientHeight) return; // the scrollbar
    down = { strip, x: event.clientX, left: strip.scrollLeft, id: event.pointerId, dragging: false, moves: [] };
  });
  document.addEventListener("pointermove", (event) => {
    if (!down || event.pointerId !== down.id) return;
    const dx = event.clientX - down.x;
    if (!down.dragging) {
      if (Math.abs(dx) < 6) return;
      down.dragging = true;
      down.strip.setPointerCapture(down.id);
      down.strip.classList.add("dragging"); // no snapping or text selection while it moves (site.css)
    }
    down.strip.scrollLeft = down.left - dx;
    down.moves.push({ x: event.clientX, t: event.timeStamp });
    if (down.moves.length > 5) down.moves.shift();
  });
  const up = (event) => {
    if (!down || event.pointerId !== down.id) return;
    const { strip, dragging, moves } = down;
    down = null;
    if (!dragging) return;
    const [a, b] = [moves[0], moves.at(-1)];
    const speed = a && b && b.t > a.t ? (b.x - a.x) / (b.t - a.t) : 0; // px per ms; less than 0 is leftward
    const all = cards(strip), origin = all[0]?.offsetLeft ?? 0, starts = all.map((cell) => cell.offsetLeft - origin);
    const now = strip.scrollLeft;
    let i = starts.reduce((best, x, n) => (Math.abs(x - now) < Math.abs(starts[best] - now) ? n : best), 0);
    if (speed < -0.3 && starts[i] <= now) i = Math.min(i + 1, starts.length - 1);
    if (speed > 0.3 && starts[i] >= now) i = Math.max(i - 1, 0);
    strip.classList.remove("dragging");
    const calm = document.documentElement.classList.contains("no-motion") || matchMedia("(prefers-reduced-motion: reduce)").matches;
    strip.scrollTo({ left: starts[i] ?? now, behavior: calm ? "instant" : "smooth" });
    const drop = (click) => { click.preventDefault(); click.stopPropagation(); };
    strip.addEventListener("click", drop, { capture: true, once: true });
    setTimeout(() => strip.removeEventListener("click", drop, { capture: true }), 0);
  };
  document.addEventListener("pointerup", up);
  document.addEventListener("pointercancel", up);

  // A page of a row: the cards (and end links) of that page's row of the same id. Kept for the visit in session storage
  // by row, genres and page, so coming back needs no wait.
  const read = (name) => { try { return JSON.parse(sessionStorage.getItem(name)) || {}; } catch { return {}; } };
  const store = (name, value) => { try { sessionStorage.setItem(name, JSON.stringify(value)); } catch { /* not kept */ } };
  const CACHE = "mnvibe-row-pages", KEPT = "mnvibe-rows";
  const cache = read(CACHE), kept = read(KEPT);
  const pageOf = (strip, href) => Number(new URL(href, location.href).searchParams.get(strip.dataset.param)) || 1;
  const cacheKey = (strip, href) => `${strip.id}|${new URL(href, location.href).searchParams.getAll("genre").sort().join(",")}|${pageOf(strip, href)}`;
  const pageHref = (strip, page) => {
    const url = new URL(location.href);
    url.hash = "";
    if (page > 1) url.searchParams.set(strip.dataset.param, page);
    else url.searchParams.delete(strip.dataset.param);
    return url.href;
  };
  const fetchPage = async (strip, href) => {
    const key = cacheKey(strip, href);
    if (cache[key]) return cache[key];
    const answer = await fetch(href, { headers: { Accept: "text/html" } });
    if (!answer.ok) throw new Error(answer.status);
    const row = new DOMParser().parseFromString(await answer.text(), "text/html").getElementById(strip.id);
    if (!row) throw new Error("no row");
    const keys = Object.keys(cache);
    if (keys.length >= 60) delete cache[keys[0]]; // the oldest
    cache[key] = row.innerHTML;
    store(CACHE, cache);
    return row.innerHTML;
  };
  const nodes = (html) => {
    const t = document.createElement("template");
    t.innerHTML = html;
    return [...t.content.children];
  };
  // Keep what's in view where it is while cards come in on the left.
  const held = (strip, change) => {
    const box = strip.getBoundingClientRect();
    const anchor = [...strip.children].find((c) => c.getBoundingClientRect().right > box.left + 1);
    const before = anchor?.getBoundingClientRect().left;
    change();
    if (anchor?.isConnected) {
      const shift = anchor.getBoundingClientRect().left - before;
      strip.scrollLeft += shift;
      if (down?.strip === strip) down.left += shift; // a drag under way carries on from there
    }
  };

  // The next page at either end, once that end's link is within a row's width of the view.
  const loading = new WeakSet();
  const near = (strip) => {
    if (!strip.dataset.param || loading.has(strip)) return;
    const box = strip.getBoundingClientRect(), reach = strip.clientWidth;
    const older = strip.querySelector(":scope > a.row-more"), newer = strip.querySelector(":scope > a.row-newer");
    const link = older && older.getBoundingClientRect().left < box.right + reach ? older
      : newer && newer.getBoundingClientRect().right > box.left - reach ? newer : null;
    if (!link) return;
    loading.add(strip);
    fetchPage(strip, link.href).then((html) => {
      if (!link.isConnected) return;
      const ahead = link === older;
      const cells = nodes(html).filter((c) => !c.classList.contains(ahead ? "row-newer" : "row-more"));
      if (ahead) link.replaceWith(...cells);
      else held(strip, () => link.replaceWith(...cells));
    }).catch(() => { /* the link stays: it opens that page */ }).finally(() => {
      loading.delete(strip);
      requestAnimationFrame(() => near(strip)); // still near an end (a wide window): the next page too
    });
  };

  // Where each row was, by the history entry pages.js keys (history.state.key): the page and place in it of the
  // leftmost card in view.
  let saving = 0;
  const keep = (strip) => {
    const key = history.state?.key;
    if (!key || !strip.dataset.param) return;
    const box = strip.getBoundingClientRect();
    const card = [...strip.querySelectorAll(":scope > [data-page]")].find((c) => c.getBoundingClientRect().right > box.left + 1);
    if (!card) return;
    const page = card.dataset.page, mates = [...strip.querySelectorAll(`:scope > [data-page="${page}"]`)];
    (kept[key] ||= {})[strip.id] = { page: Number(page), nth: mates.indexOf(card), dx: Math.round(card.getBoundingClientRect().left - box.left) };
    clearTimeout(saving);
    saving = setTimeout(() => store(KEPT, kept), 200);
  };
  const place = (strip, was) => {
    const card = strip.querySelectorAll(`:scope > [data-page="${was.page}"]`)[was.nth];
    if (card) strip.scrollLeft += card.getBoundingClientRect().left - strip.getBoundingClientRect().left - was.dx;
  };
  // Back on an entry: the row at the page it was on (kept, at once; otherwise fetched), at the card it was at.
  const restore = (strip) => {
    const was = strip.dataset.param && kept[history.state?.key]?.[strip.id];
    if (!was) return near(strip);
    const shown = Number(strip.querySelector(":scope > [data-page]")?.dataset.page || 1);
    if (was.page === shown) { place(strip, was); return near(strip); }
    const href = pageHref(strip, was.page), html = cache[cacheKey(strip, href)];
    const open = (h) => { strip.replaceChildren(...nodes(h)); place(strip, was); near(strip); };
    if (html) return open(html);
    loading.add(strip);
    fetchPage(strip, href).then(open).catch(() => near(strip)).finally(() => loading.delete(strip));
  };

  const all = () => { for (const strip of document.querySelectorAll(".card-row")) near(strip); };
  const start = () => { for (const strip of document.querySelectorAll(".card-row")) restore(strip); };
  document.addEventListener("scroll", (event) => {
    if (!event.target.classList?.contains("card-row")) return;
    keep(event.target);
    near(event.target);
  }, { capture: true, passive: true });
  addEventListener("resize", all);
  document.addEventListener("mnv:page", start);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
