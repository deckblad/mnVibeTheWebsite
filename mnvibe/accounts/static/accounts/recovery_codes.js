/* Recovery codes (shown once): the browser asks before leaving the page,
 * except through the Done button. Clicking the codes selects and copies
 * them. Replaces allauth's mfa/js/recovery_codes.js, which tied the warning
 * to an "I have saved my recovery codes" checkbox. */
(function () {
  "use strict";

  function warn(event) { event.preventDefault(); }

  document.addEventListener("DOMContentLoaded", function () {
    var done = document.getElementById("codes_done");
    if (done) {
      window.addEventListener("beforeunload", warn);
      done.addEventListener("submit", function () {
        window.removeEventListener("beforeunload", warn);
      });
    }
    var codes = document.getElementById("recovery_codes");
    if (codes) {
      codes.addEventListener("click", function () {
        codes.select();
        if (navigator.clipboard) navigator.clipboard.writeText(codes.value).catch(function () {});
      });
    }
  });
})();
