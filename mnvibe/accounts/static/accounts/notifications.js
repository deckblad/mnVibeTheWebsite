/* Account → Notifications: "All Off" clears every email choice on the page
 * (boxes unticked, moderation queue set to None). Nothing is saved until
 * the member presses Save. Hidden without JavaScript. */
(function () {
  "use strict";

  document.addEventListener("DOMContentLoaded", function () {
    var button = document.querySelector("[data-all-off]");
    if (!button) return;
    var form = button.closest("form");
    button.hidden = false;
    button.addEventListener("click", function () {
      form.querySelectorAll("input[type=checkbox]").forEach(function (box) { box.checked = false; });
      var none = form.querySelector("input[type=radio][value=none]");
      if (none) none.checked = true;
    });
  });
})();
