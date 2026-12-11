// Account > Profile, Preferences ("Motion graphics" and "BPM"): saving them changes the page in place, without a
// reload. The form is sent in the background (accounts/views.py answers 204), then the page's <html> is set the way
// the server would draw it for the new choices, and "mnv:motion" tells the effects that start and stop in script
// (header-fx.js, logo-glass.js) to follow. Leaving Hard Mode, they wind it down from where it was.
// If the save fails, the form is sent the usual way and the page reloads.
(() => {
  const root = document.documentElement;
  const script = document.currentScript;
  const now = () => (root.classList.contains("hard-motion") && !("hardEnding" in root.dataset) ? "hard"
    : root.classList.contains("no-motion") ? "off" : "normal");
  // Found by the exact address base.html gives (data-transitions, data-hard): on staging and production the names
  // carry a content hash (hard-motion.90eb99f3bf8c.css), so a search for "hard-motion.css" finds nothing there.
  const sheet = (url) => [...document.querySelectorAll("link[rel=stylesheet]")].find((l) => l.getAttribute("href") === url);
  const addSheet = (url) => {
    const link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = url;
    document.head.append(link);
    return link;
  };

  // Hard Mode's colors count from when it began, each group swinging its own way (as base.html sets them up).
  const startHard = () => {
    const names = [..."abcdef"].flatMap((g) => [g, "l" + g, "s" + g]);
    const turns = names.map(() => (Math.random() < 0.5 ? "n" : "r")).join("");
    try {
      sessionStorage.setItem("hard-since", Date.now());
      sessionStorage.setItem("hard-turns", turns);
      sessionStorage.removeItem("hard-dvd");
    } catch (e) { /* no session storage: the colors start afresh on each page */ }
    root.style.setProperty("--since", "0ms");
    [...turns].forEach((t, i) => root.style.setProperty("--turn-" + names[i], t === "n" ? "normal" : "reverse"));
  };

  const apply = (to, bpm) => {
    const from = now();
    root.dataset.look = `${to} ${bpm}`; // pages.js: the next page swaps in only if its look matches
    root.style.setProperty("--beat", `calc(60s / ${bpm})`);
    // Page transitions: everything but Off.
    const transitions = sheet(script.dataset.transitions);
    if (to === "off") transitions?.remove();
    else if (!transitions) addSheet(script.dataset.transitions);
    root.classList.toggle("no-motion", to === "off");
    if (to === "hard" && from !== "hard") {
      startHard();
      const hard = sheet(script.dataset.hard);
      if (hard) hard.removeAttribute("data-hard-ending"); // back before the last wind-down finished
      else addSheet(script.dataset.hard);
      delete root.dataset.hardEnding;
      root.classList.add("hard-motion");
    } else if (from === "hard" && to !== "hard") {
      // header-fx.js winds it down, then takes Hard Mode's class and styles away.
      sheet(script.dataset.hard)?.setAttribute("data-hard-ending", "");
      root.dataset.hardEnding = "";
    }
    if (from !== to) document.dispatchEvent(new CustomEvent("mnv:motion", { detail: { from, to } }));
  };

  // "Saved." as a toast, as the server would show it (toast.js).
  const saved = () => document.dispatchEvent(new CustomEvent("mnv:toast", { detail: { text: "Saved." } }));

  document.addEventListener("submit", async (event) => {
    const form = event.target.closest("form.motion-choice");
    if (!form || event.defaultPrevented) return;
    event.preventDefault();
    delete root.dataset.skipTransition; // set by the form for a reload; there isn't one
    const data = new FormData(form);
    try {
      const answer = await fetch(form.action || location.href, {
        method: "POST", body: data, headers: { "X-Requested-With": "fetch" }, credentials: "same-origin",
      });
      if (answer.status !== 204) throw new Error(`status ${answer.status}`);
    } catch (e) {
      root.dataset.skipTransition = 1;
      HTMLFormElement.prototype.submit.call(form); // the usual way: save and reload
      return;
    }
    form._sentAt = 0; // menu.js holds back a form sent twice within 3 seconds; this one stays on the page, so it's free again
    apply(data.get("motion"), data.get("bpm"));
    saved();
  });
})();
