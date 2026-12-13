// A main picture marked data-zoom (includes/hero.html, on every detail page) opens full size over the page in a
// modal dialog. A click anywhere, Close or Escape shuts it, and focus goes back to the picture. Opened in a new tab
// (Ctrl, Shift, middle click) or without scripts, the link shows the picture file itself.
(() => {
  let dialog, img;

  function build() {
    dialog = document.createElement("dialog");
    dialog.className = "picture-zoom";
    img = document.createElement("img");
    const close = document.createElement("button");
    close.type = "button";
    close.className = "picture-zoom-close";
    close.textContent = "Close";
    dialog.append(img, close);
    dialog.addEventListener("click", () => dialog.close());
    dialog.addEventListener("close", () => img.removeAttribute("src"));
    document.body.append(dialog);
  }

  document.addEventListener("click", (e) => {
    const link = e.target.closest("a[data-zoom]");
    if (!link || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    if (!dialog) build();
    const alt = link.querySelector("img")?.alt || "";
    img.alt = alt;
    img.src = link.href;
    dialog.setAttribute("aria-label", alt || "Picture");
    dialog.showModal();
  });
})();
