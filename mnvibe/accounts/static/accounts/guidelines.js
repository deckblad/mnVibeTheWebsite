/* Account → Apply to Post: the box accepting the submission guidelines can't
 * be ticked until the guidelines have been scrolled to the bottom. Without
 * JavaScript it can be ticked straight away. */
(function () {
  "use strict";

  function setUp() {
    var text = document.querySelector(".guidelines");
    var box = document.querySelector("input[name=guidelines]");
    if (!text || !box || box.checked) return; // ticked already: the form came back with a problem elsewhere
    function check() {
      // (2px: scroll positions are fractions when the page is zoomed)
      if (text.scrollTop + text.clientHeight < text.scrollHeight - 2) return;
      box.disabled = false;
      text.removeEventListener("scroll", check);
      window.removeEventListener("resize", check);
    }
    box.disabled = true;
    text.addEventListener("scroll", check, { passive: true });
    window.addEventListener("resize", check); // it may all fit now
    check();
  }
  // On load, and after pages.js swaps in a new page.
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", setUp);
  else setUp();
  document.addEventListener("mnv:page", setUp);
})();
