// A case's reply box ([data-enter-sends]) sends on Enter on a computer, like a chat; Shift+Enter starts a new line.
// On a phone or tablet (a touch screen with no mouse) Enter starts a new line and Send sends. Typing with an
// input method (composing) never sends. Close case asks first when the reply box has unsent words. Like a chat, Send
// posts the reply in place (no new page), and new messages are fetched every few seconds and added to the thread
// ([data-case-messages], views.case_messages), with the status; less often, then not at all, while nobody uses
// the page. Listens on the document, so it works on pages
// swapped in by pages.js.
(() => {
  const touch = matchMedia("(hover: none) and (pointer: coarse)");
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" || e.shiftKey || e.isComposing || e.ctrlKey || e.altKey || e.metaKey || touch.matches) return;
    const box = e.target;
    if (!(box instanceof HTMLTextAreaElement) || !box.form || !box.closest("[data-enter-sends]")) return;
    e.preventDefault();
    if (!box.value.trim()) return;
    const send = box.form.querySelector('button[name="reply"]');
    box.form.requestSubmit(send || undefined);
  });
  document.addEventListener("click", (e) => {
    const close = e.target instanceof Element && e.target.closest('button[name="close"]');
    const box = close && close.form && close.form.querySelector("[data-enter-sends] textarea");
    if (box && box.value.trim() && !window.confirm("Closing this case will erase your unsent reply.")) {
      e.preventDefault();
    }
  });

  // --- New messages, every few seconds while the page is open and showing -------------------------------
  // Every 5 seconds; after 2 minutes with nothing new and no one using the page, every 30; after 30 minutes,
  // not at all, until someone types, clicks, scrolls or comes back to the tab.
  const EVERY = 5000, SLOW = 30000, SLOW_AFTER = 2 * 60000, STOP_AFTER = 30 * 60000;
  let timer = null, busy = false, lastActive = Date.now();
  const thread = () => document.querySelector("[data-case-messages]");
  const schedule = (wait) => {
    clearTimeout(timer);
    timer = null;
    if (!thread()) return;
    const idle = Date.now() - lastActive;
    if (idle > STOP_AFTER) return;  // stopped: activity() starts it again
    timer = setTimeout(check, wait ?? (idle > SLOW_AFTER ? SLOW : EVERY));
  };
  const activity = () => {
    const wasStopped = timer === null && thread();
    lastActive = Date.now();
    if (wasStopped && !busy) schedule(0);
  };
  for (const type of ["keydown", "pointerdown", "wheel", "touchstart", "focusin"]) {
    document.addEventListener(type, activity, { passive: true, capture: true });
  }
  async function check() {
    const list = thread();
    if (!list) return;
    if (document.hidden || busy) return schedule();
    busy = true;
    try {
      const url = new URL(list.dataset.caseMessages, location.href);
      url.searchParams.set("after", list.dataset.last || "0");
      const response = await fetch(url, { headers: { Accept: "application/json" }, credentials: "same-origin" });
      if (response.ok && document.contains(list)) {
        const data = await response.json();
        if (data.html && String(data.last) !== list.dataset.last) {
          list.insertAdjacentHTML("beforeend", data.html);
          list.dataset.last = data.last;
          lastActive = Date.now();  // a conversation going on: keep checking often
        }
        const state = document.querySelector("[data-case-state]");
        if (state && data.state) state.textContent = data.state;
      }
    } catch (e) { /* offline for a moment: try again next time */ }
    busy = false;
    schedule();
  }
  const start = () => { lastActive = Date.now(); schedule(); };
  document.addEventListener("DOMContentLoaded", start);
  document.addEventListener("mnv:page", start);
  document.addEventListener("visibilitychange", () => { if (!document.hidden && thread()) { lastActive = Date.now(); schedule(0); } });
  if (document.readyState !== "loading") start();

  // --- Send in place --------------------------------------------------------------------------------------
  // Capture: before pages.js, which would otherwise load the next page. Anything else (Close case, Approve,
  // Decline), or a reply the server turns down, goes the usual way.
  document.addEventListener("submit", async (e) => {
    const form = e.target, button = e.submitter;
    if (!(form instanceof HTMLFormElement) || !button || button.name !== "reply" || form.dataset.inlineOff) return;
    const list = thread(), box = form.querySelector("[data-enter-sends] textarea");
    if (!list || !box || !box.value.trim()) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    if (form.dataset.sending) return;
    form.dataset.sending = "1";
    button.disabled = true;
    try {
      const response = await fetch(form.action || location.href, {
        method: "POST", body: new FormData(form, button), credentials: "same-origin",
        headers: { "X-Case-Inline": "1", Accept: "application/json" },
      });
      if (!response.ok) throw new Error(String(response.status));
      box.value = "";
      schedule(0);  // show it now
    } catch (err) {
      form.dataset.inlineOff = "1";  // let the page show what's wrong
      button.disabled = false;
      delete form.dataset.sending;
      form.requestSubmit(button);
      return;
    }
    button.disabled = false;
    delete form.dataset.sending;
    box.focus();
  }, true);
})();
