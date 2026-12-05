/* Authors page: the invite box suggests members as you type (two letters
 * or more), as "Display name (username)". Names come from the server a
 * few at a time; the member list is never on the page. Without JavaScript
 * it's a plain box that takes a display name or username. */
(function () {
  "use strict";

  document.addEventListener("DOMContentLoaded", function () {
    var box = document.querySelector("input[data-member-search]");
    if (!box) return;
    var list = document.getElementById(box.getAttribute("list"));
    var url = box.getAttribute("data-member-search");
    var timer = null, asked = "";

    function show(names) {
      list.textContent = "";
      names.forEach(function (name) {
        var option = document.createElement("option");
        option.value = name;
        list.appendChild(option);
      });
    }

    box.addEventListener("input", function () {
      var text = box.value.trim();
      clearTimeout(timer);
      if (text.length < 2) { show([]); return; }
      if (/\)\s*$/.test(text)) return;  // a suggestion was just picked
      timer = setTimeout(function () {
        asked = text;
        fetch(url + "?q=" + encodeURIComponent(text), { credentials: "same-origin" })
          .then(function (r) { return r.ok ? r.json() : { members: [] }; })
          .then(function (data) { if (asked === text) show(data.members || []); })
          .catch(function () { show([]); });
      }, 200);
    });
  });
})();
