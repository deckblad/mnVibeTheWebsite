// The header stays: going from page to page, links and forms fetch the next page in the background and swap in
// only what's below the main menu (<main>) and the footer, so the header and its animations never reload. What in
// the header belongs to the page is brought over from the new one: the main menu's current item, the account
// menu (the moderation count) and the search box's words. Each swap sends "mnv:page" on the document, which page
// scripts listen for as well as DOMContentLoaded.
//
// A normal page load instead, when the next page needs one:
// - links and forms marked data-full (Profile's form: Motion graphics and BPM change the page's <html>), with a
//   target or download, or to another site;
// - sign-in, sign-up and the rest of the account pages (/accounts/), the back office, files and feeds;
// - a page whose head says so (<meta name="mnv-full-load">: the edit forms, with TinyMCE), that has no <main>,
//   that isn't HTML, or that changes the page's <html> or who is signed in (the account menu's links).
(() => {
  if (!window.fetch || !window.DOMParser || !history.pushState) return;
  const root = document.documentElement;
  const SKIP = /^\/(accounts|admin|tinymce|files)\/|\.[a-z0-9]{2,5}$/i; // the last: files and feeds (rss.xml)
  const status = Object.assign(document.createElement("p"), { className: "visually-hidden" });
  status.setAttribute("role", "status"); // reads the new page's title out when it arrives
  document.body.append(status);
  const accountKey = (doc) => {
    const list = doc.querySelector('header nav[aria-label="Account menu"] ul');
    return list ? list.textContent.replace(/\d+/g, "").replace(/\s+/g, " ") : ""; // not the moderation count
  };
  // What has to match for a swap: the page's look (Motion graphics and BPM, data-look) and who is signed in.
  const shell = (doc) => [doc.documentElement.dataset.look, accountKey(doc)].join("|");
  const here = shell(document);
  let shown = location.pathname + location.search, loading = null;

  // Where each page in the history was scrolled to, by a key kept in its history entry. Kept here (and in session
  // storage for full page loads), not in the history entry itself: changing the history as the page scrolls makes
  // a phone's browser show its address bar, nudging the page back up.
  const SCROLLS = "mnvibe-scrolls";
  let scrolls = {};
  try { scrolls = JSON.parse(sessionStorage.getItem(SCROLLS)) || {}; } catch { /* none kept */ }
  const newKey = () => Math.random().toString(36).slice(2);
  history.scrollRestoration = "manual";
  if (!history.state?.key) history.replaceState({ ...history.state, mnv: true, key: newKey() }, "");
  let key = history.state.key;
  // Which filter panels were open on each page in the history, kept in session storage as they change, so Back and
  // Forward find them as they were left. They don't open again: they arrive open. A swapped-in page has them set
  // before it goes in (here); a page loaded in full sets each one as it is read (includes/filter_kept.html).
  const FILTERS = "mnvibe-filters";
  let filters = {};
  try { filters = JSON.parse(sessionStorage.getItem(FILTERS)) || {}; } catch { /* none kept */ }
  const keepFilters = (doc) => (filters[key] || []).forEach((open, i) => {
    const panel = doc.querySelectorAll("details.list-filter")[i];
    if (panel && !panel.hasAttribute("data-stay-open")) panel.toggleAttribute("open", open); // with anything ticked, open
  });
  document.addEventListener("toggle", (event) => {
    if (!event.target.matches?.("details.list-filter")) return;
    filters[key] = [...document.querySelectorAll("details.list-filter")].map((panel) => panel.open);
    try { sessionStorage.setItem(FILTERS, JSON.stringify(filters)); } catch { /* not kept */ }
  }, true);
  if (scrolls[key]) scrollTo(0, scrolls[key]); // coming back to a page that was loaded in full
  addEventListener("scroll", () => { scrolls[key] = scrollY; }, { passive: true });
  addEventListener("pagehide", () => {
    try { sessionStorage.setItem(SCROLLS, JSON.stringify(scrolls)); } catch { /* not kept */ }
  });

  const ours = (url) => url.origin === location.origin && !SKIP.test(url.pathname);
  const full = (url) => location.assign(url);

  // Scripts in the new page's head that this page hasn't loaded yet are added (in order); scripts in the content
  // are run again, since swapped-in scripts don't run by themselves.
  const run = (old) => {
    const script = document.createElement("script");
    for (const { name, value } of old.attributes) script.setAttribute(name, value);
    script.async = false;
    script.textContent = old.textContent;
    return script;
  };
  const addScripts = (doc, main) => {
    const have = new Set([...document.scripts].map((s) => s.src).filter(Boolean));
    for (const old of doc.head.querySelectorAll("script[src]")) {
      if (!have.has(old.src)) document.head.append(run(old));
    }
    for (const old of main.querySelectorAll("script")) {
      if (old.type === "application/ld+json") continue;
      old.replaceWith(run(old));
    }
  };

  // Back where it was: the page may still be growing as its pictures load, so keep trying for a second, unless
  // the visitor scrolls first.
  const settle = (y) => {
    const until = performance.now() + 1000;
    let stop = false;
    const quit = () => { stop = true; };
    for (const type of ["wheel", "touchstart", "keydown"]) addEventListener(type, quit, { once: true, passive: true });
    const step = () => {
      if (stop) return;
      if (Math.abs(scrollY - y) > 1) scrollTo(0, y);
      if (Math.abs(scrollY - y) > 1 && performance.now() < until) requestAnimationFrame(step);
    };
    step();
  };

  const calm = () => root.classList.contains("no-motion") || matchMedia("(prefers-reduced-motion: reduce)").matches;
  // The crossfade when only part of the page changes (data-stay): the old content lies over the new and fades out. Not
  // a view transition, which redraws the whole window: a phone can draw the header shifted during one.
  const fadeOut = (old, main) => {
    old.querySelector(":scope > main.leaving")?.remove(); // from a click just before
    old.removeAttribute("id");
    old.className = "leaving";
    old.inert = true;
    old.setAttribute("aria-hidden", "true");
    main.append(old);
    const fade = old.animate({ opacity: [1, 0] }, { duration: 250, easing: "cubic-bezier(0, 0.55, 0.45, 1)", fill: "forwards" });
    fade.onfinish = () => old.remove();
  };

  const swap = (doc, url, scroll, stay) => {
    // Staying (moving around the calendar, Clear), the panels stay as they are now, open or shut.
    if (stay) filters[key] = [...document.querySelectorAll("details.list-filter")].map((panel) => panel.open);
    if (scroll != null || stay) keepFilters(doc); // Back and Forward, and moving around the calendar
    const main = document.importNode(doc.querySelector("main#main"), true);
    const old = document.querySelector("main#main");
    old.replaceWith(main);
    const footer = doc.querySelector("body > footer");
    if (footer) document.querySelector("body > footer")?.replaceWith(document.importNode(footer, true));
    document.title = doc.title;
    // The header's own parts that differ from page to page.
    const links = document.querySelectorAll(".main-menu a"), next = doc.querySelectorAll(".main-menu a");
    const was = document.querySelector(".main-menu a[aria-current]")?.href || "";
    links.forEach((link, i) => {
      const current = next[i]?.getAttribute("aria-current");
      if (current) link.setAttribute("aria-current", current);
      else link.removeAttribute("aria-current");
    });
    // The logo is marked on the home page (it glows there).
    const logo = document.querySelector("header .logo"), home = doc.querySelector("header .logo")?.getAttribute("aria-current");
    if (home) logo?.setAttribute("aria-current", home);
    else logo?.removeAttribute("aria-current");
    const nav = document.querySelector('header nav[aria-label="Account menu"]');
    const newNav = doc.querySelector('header nav[aria-label="Account menu"]');
    if (nav && newNav) {
      nav.dataset.waiting = newNav.dataset.waiting || "0";
      nav.querySelector("ul").innerHTML = newNav.querySelector("ul").innerHTML;
    }
    const keys = document.getElementById("search-keys"), newKeys = doc.getElementById("search-keys");
    if (keys && newKeys && document.activeElement !== keys) keys.value = newKeys.value;
    addScripts(doc, main);
    // Where to be: back where it was (Back and Forward), at a spot on the page (#), or at the top.
    const spot = url.hash && document.getElementById(decodeURIComponent(url.hash.slice(1)));
    if (scroll != null) settle(scroll);
    else if (spot) spot.scrollIntoView();
    else scrollTo(0, stay ? stay.y : 0);
    // Focus goes to the new content (as it would on a new page), and its title is read out.
    main.tabIndex = -1;
    ((stay?.id && document.getElementById(stay.id)) || main).focus({ preventScroll: true });
    status.textContent = doc.title;
    // bloom.js lights the main menu's new current item for Back and Forward too (a click lights it itself).
    const now = document.querySelector(".main-menu a[aria-current]")?.href || "";
    document.dispatchEvent(new CustomEvent("mnv:page", { detail: { history: scroll != null, stay: Boolean(stay), menu: { was, now } } }));
    if (stay && !calm()) fadeOut(old, main);
  };

  // Fetch a page and swap it in, or load it in full when it needs that.
  const go = async (url, { method = "GET", body = null, push = true, scroll = null, stay = null } = {}) => {
    loading?.abort();
    const controller = (loading = new AbortController());
    root.setAttribute("aria-busy", "true");
    try {
      const response = await fetch(url, { method, body, signal: controller.signal, credentials: "same-origin" });
      const final = new URL(response.url);
      if (!(response.headers.get("Content-Type") || "").startsWith("text/html") || !ours(final)) {
        controller.abort();
        return full(final);
      }
      const html = await response.text();
      const doc = new DOMParser().parseFromString(html, "text/html");
      if (!doc.querySelector("main#main") || doc.querySelector('meta[name="mnv-full-load"]') || shell(doc) !== here) {
        if (method === "GET") return full(final);
        document.open(); document.write(html); document.close(); // a form's answer can't be asked for again
        return;
      }
      if (url.hash && !final.hash) final.hash = url.hash;
      if (push && (!stay || stay.push)) { // moving around the calendar (data-stay) takes the page's place: Back leaves it
        key = newKey();
        history.pushState({ mnv: true, key }, "", final);
      } else if (final.href !== location.href) history.replaceState({ ...history.state, mnv: true, key }, "", final);
      shown = final.pathname + final.search;
      if (document.startViewTransition && !calm() && !stay) document.startViewTransition(() => swap(doc, final, scroll, stay));
      else swap(doc, final, scroll, stay);
    } catch (error) {
      if (error.name !== "AbortError") full(url);
    } finally {
      if (loading === controller) root.removeAttribute("aria-busy");
    }
  };

  document.addEventListener("click", (event) => {
    const link = event.target.closest("a[href]");
    if (!link || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey
        || event.altKey || link.hasAttribute("download") || link.hasAttribute("data-full")
        || (link.target && link.target !== "_self")) return;
    const url = new URL(link.href);
    if (!ours(url)) return;
    if (url.pathname === location.pathname && url.search === location.search && url.hash) return; // a spot on this page
    event.preventDefault();
    // A link marked data-stay (the shows calendar) changes part of the page: no jump to the top, and it keeps the focus.
    // data-stay="push" (a filter's Clear) does the same, but as a new entry in the history, so Back comes back.
    go(url, { stay: link.hasAttribute("data-stay") ? { y: scrollY, id: link.id, push: link.dataset.stay === "push" } : null });
  });

  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (event.defaultPrevented || form.hasAttribute("data-full") || (form.target && form.target !== "_self")) return;
    const submitter = event.submitter;
    const action = new URL(submitter?.getAttribute("formaction") || form.getAttribute("action") || location.href, location.href);
    // Like a link marked data-stay: the page stays put and the button keeps the focus. A POST form so marked (the Follow
    // button) takes the page's place too, so pressing it adds nothing to Back.
    const stay = form.hasAttribute("data-stay") ? { y: scrollY, id: submitter?.id } : null;
    const method = (submitter?.getAttribute("formmethod") || form.method || "get").toUpperCase();
    if (!ours(action) || (method !== "GET" && method !== "POST")) return;
    event.preventDefault();
    const data = new FormData(form, submitter);
    if (method === "GET") {
      action.search = new URLSearchParams([...data].filter(([, value]) => typeof value === "string")).toString();
      go(action, { stay });
    } else {
      go(action, { method, body: data, stay });
    }
  });

  addEventListener("popstate", (event) => {
    const url = new URL(location.href);
    if (url.pathname + url.search === shown) return; // only the # changed
    if (!event.state?.key) history.replaceState({ ...event.state, mnv: true, key: newKey() }, "");
    key = history.state.key;
    go(url, { push: false, scroll: scrolls[key] ?? 0 });
  });
})();
