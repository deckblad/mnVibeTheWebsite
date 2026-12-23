// A case's reply box ([data-enter-sends]) sends on Enter on a computer, like a chat; Shift+Enter starts a new line.
// On a phone or tablet (a touch screen with no mouse) Enter starts a new line and Send sends. Typing with an
// input method (composing) never sends. Close case asks first when the reply box has unsent words. Listens on the
// document, so it works on pages swapped in by pages.js.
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
})();
