/* Moderation Queue and Members: before a bulk action, ask "are you sure?"
 * with how many rows are ticked. The action comes from the Action menu
 * (queue) or the button pressed (Members). Without JavaScript the server
 * checks that an action and at least one row were chosen. */
(function () {
  "use strict";

  function setUp() {
    var form = document.querySelector("form[data-bulk]");
    if (!form) return;
    var noun = form.dataset.bulk || "item";
    form.addEventListener("submit", function (e) {
      var select = form.querySelector("select[name=action]");
      var label, value;
      if (select) {
        if (!select.value) {
          e.preventDefault();
          window.alert("Choose an action first.");
          select.focus();
          return;
        }
        label = select.options[select.selectedIndex].textContent;
        value = select.value;
      } else {
        if (!e.submitter || e.submitter.name !== "action") return;
        label = e.submitter.textContent;
        value = e.submitter.value;
      }
      var count = form.querySelectorAll("input[name=selected]:checked").length;
      if (!count) {
        e.preventDefault();
        window.alert("Tick at least one " + noun + " first.");
        return;
      }
      var question = label + ": " + count + " " + noun + (count === 1 ? "" : "s") + "?";
      if (value === "delete") question += " This can't be undone.";
      if (!window.confirm("Are you sure? " + question)) e.preventDefault();
    });
  }
  // On load, and after pages.js swaps in a new page.
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", setUp);
  else setUp();
  document.addEventListener("mnv:page", setUp);
})();
