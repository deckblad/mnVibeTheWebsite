/* Moderation → Members: before Make Trusted or Remove Trust, ask "are you
 * sure?" with how many members are ticked. Without JavaScript the server
 * checks that at least one member was ticked. */
(function () {
  "use strict";

  document.addEventListener("DOMContentLoaded", function () {
    var form = document.querySelector("form[data-members]");
    if (!form) return;
    form.addEventListener("submit", function (e) {
      var button = e.submitter;
      if (!button || button.name !== "action") return;
      var count = form.querySelectorAll("input[name=selected]:checked").length;
      if (!count) {
        e.preventDefault();
        window.alert("Tick at least one member first.");
        return;
      }
      var question = button.textContent + ": " + count + " member" + (count === 1 ? "" : "s") + "?";
      if (!window.confirm("Are you sure? " + question)) e.preventDefault();
    });
  });
})();
