// A link marked data-map (a show's venue button, events/show_detail.html) opens that Google map over the page in a
// modal dialog, like picture-zoom.js. A click outside the map, Close or Escape shuts it, and focus goes back to the
// button. Opened in a new tab (Ctrl, Shift, middle click) or without scripts, the link goes to Google Maps.
(() => {
  let dialog, frame;

  function build() {
    dialog = document.createElement("dialog");
    dialog.className = "map-dialog";
    frame = document.createElement("iframe");
    frame.className = "map";
    frame.setAttribute("allowfullscreen", "");
    frame.referrerPolicy = "strict-origin-when-cross-origin";
    const close = document.createElement("button");
    close.type = "button";
    close.className = "map-dialog-close";
    close.textContent = "Close";
    close.addEventListener("click", () => dialog.close());
    dialog.append(frame, close);
    dialog.addEventListener("click", (e) => { if (e.target === dialog) dialog.close(); }); // the veil around the map
    dialog.addEventListener("close", () => frame.removeAttribute("src"));
    document.body.append(dialog);
  }

  document.addEventListener("click", (e) => {
    const link = e.target.closest("a[data-map]");
    if (!link || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    if (!dialog) build();
    const title = link.dataset.mapTitle || "Map";
    frame.title = title;
    frame.src = link.dataset.map;
    dialog.setAttribute("aria-label", title);
    dialog.showModal();
  });
})();
