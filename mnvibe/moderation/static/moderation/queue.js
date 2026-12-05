/* Moderation Queue: before a bulk action, ask "are you sure?" with how
 * many submissions are ticked. Without JavaScript the server checks that an
 * action and at least one submission were chosen. */
(function () {
  "use strict";

  document.addEventListener("DOMContentLoaded", function () {
    var form = document.querySelector("form[data-bulk]");
    if (!form) return;
    var select = form.querySelector("select[name=action]");
    form.addEventListener("submit", function (e) {
      var count = form.querySelectorAll("input[name=selected]:checked").length;
      var option = select.options[select.selectedIndex];
      if (!select.value) {
        e.preventDefault();
        window.alert("Choose an action first.");
        select.focus();
        return;
      }
      if (!count) {
        e.preventDefault();
        window.alert("Tick at least one submission first.");
        return;
      }
      var question = option.textContent + " " + count + " submission" + (count === 1 ? "" : "s") + "?";
      if (select.value === "delete") question += " This can't be undone.";
      if (!window.confirm("Are you sure? " + question)) e.preventDefault();
    });
  });
})();
