/* Editing forms, made easier when JavaScript runs (they work without it).
 *
 * Lists of rows (lineup, prices, links...): a handle to drag a row to a new
 * place (or focus it and use the up and down arrow keys), a Remove button,
 * and an "Add another" button. The row numbers and Remove boxes Django reads
 * are kept in step and hidden.
 *
 * Comma-separated name boxes (genres): suggestions for the name being typed.
 *
 * Web address boxes: "example.com" becomes "https://example.com".
 *
 * Venue map preview: redrawn from the name and address as they're typed.
 *
 * Show times: the end date follows the start date until it's changed by
 * hand, and an end time earlier than the start time moves it to the next
 * day (10pm to 2am). The Repeats choices name the start date's day ("Weekly
 * on Saturday", "Monthly on the 2nd Saturday"), and the repeat boxes only
 * show when they apply: not for "Doesn't repeat", and not when saving a
 * repeating show's changes to this date only. The server checks it all too.
 *
 * "Use default URL slug": ticking it disables the web address box.
 *
 * Picture descriptions: when leaving the name box, an empty description
 * gets the name. Anything already typed there is left alone.
 *
 * Pictures and audio files: sent to the server as soon as they're chosen
 * (or, for pictures, pasted), in pieces, with progress shown and a preview
 * for pictures; the form then carries a token for the finished file
 * instead of the file (see mnvibe/editing/uploads.py).
 */
(function () {
  "use strict";

  function liveRegion() {
    var el = document.getElementById("rows-status");
    if (!el) {
      el = document.createElement("div");
      el.id = "rows-status";
      el.className = "visually-hidden";
      el.setAttribute("aria-live", "polite");
      document.body.appendChild(el);
    }
    return el;
  }

  function setupRows(fieldset) {
    var prefix = fieldset.dataset.rows;
    var list = fieldset.querySelector("ol.rows");
    var template = fieldset.querySelector("template");
    var total = document.getElementById("id_" + prefix + "-TOTAL_FORMS");
    var addButton = fieldset.querySelector("[data-add]");
    var dragging = null;

    function visibleRows() {
      return Array.prototype.filter.call(list.children, function (li) { return !li.hidden; });
    }

    function renumber() {
      visibleRows().forEach(function (li, i) {
        var order = li.querySelector('[data-field="order"] input');
        if (order) order.value = i + 1;
      });
    }

    function label(li) {
      var input = li.querySelector('.field:not([hidden]) input:not([type=hidden])');
      return input && input.value ? input.value : "Empty row";
    }

    function announce(li) {
      var rows = visibleRows();
      liveRegion().textContent = label(li) + ": row " + (rows.indexOf(li) + 1) + " of " + rows.length;
    }

    function enhance(li) {
      ["order", "DELETE"].forEach(function (name) {
        var span = li.querySelector('[data-field="' + name + '"]');
        if (span) span.hidden = true;
      });

      var handle = document.createElement("button");
      handle.type = "button";
      handle.className = "handle";
      handle.textContent = "↕";
      handle.setAttribute("aria-label", "Move row. Use the up and down arrow keys.");
      handle.title = "Drag to reorder";
      li.insertBefore(handle, li.firstChild);
      // Level with the row's boxes: centred on them when they stack (links and prices on phones).
      function placeHandle() {
        var boxes = li.querySelectorAll('.field:not([hidden]) :is(input, select):not([type=hidden]):not([type=checkbox])');
        if (!boxes.length || li.hidden) return;
        var top = Infinity, bottom = -Infinity, base = li.getBoundingClientRect().top;
        boxes.forEach(function (box) {
          var r = box.getBoundingClientRect();
          top = Math.min(top, r.top - base);
          bottom = Math.max(bottom, r.bottom - base);
        });
        handle.style.top = Math.round((top + bottom - handle.offsetHeight) / 2) + "px";
      }
      if (window.ResizeObserver) new ResizeObserver(placeHandle).observe(li);
      placeHandle();
      handle.addEventListener("mousedown", function () { li.draggable = true; });
      handle.addEventListener("touchstart", function () { li.draggable = true; }, { passive: true });
      handle.addEventListener("keydown", function (e) {
        var rows = visibleRows();
        var i = rows.indexOf(li);
        if (e.key === "ArrowUp" && i > 0) {
          list.insertBefore(li, rows[i - 1]);
        } else if (e.key === "ArrowDown" && i < rows.length - 1) {
          list.insertBefore(li, rows[i + 1].nextSibling);
        } else {
          return;
        }
        e.preventDefault();
        handle.focus();
        renumber();
        announce(li);
      });

      li.addEventListener("dragstart", function (e) {
        dragging = li;
        li.classList.add("dragging");
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("text/plain", "");
      });
      li.addEventListener("dragend", function () {
        li.draggable = false;
        li.classList.remove("dragging");
        dragging = null;
        renumber();
      });

      var remove = document.createElement("button");
      remove.type = "button";
      remove.className = "remove-row";
      remove.textContent = "Remove";
      li.appendChild(remove);
      remove.addEventListener("click", function () {
        var box = li.querySelector('[data-field="DELETE"] input');
        if (box) box.checked = true;
        var rows = visibleRows();
        var next = rows[rows.indexOf(li) + 1];
        li.hidden = true;
        renumber();
        liveRegion().textContent = label(li) + " removed. It is deleted when you save.";
        (next ? next.querySelector("input:not([type=hidden])") : addButton).focus();
      });
    }

    list.addEventListener("dragover", function (e) {
      if (!dragging) return;
      e.preventDefault();
      var target = e.target.closest ? e.target.closest("ol.rows > li") : null;
      if (!target || target === dragging) return;
      var box = target.getBoundingClientRect();
      var after = e.clientY > box.top + box.height / 2;
      list.insertBefore(dragging, after ? target.nextSibling : target);
    });
    list.addEventListener("drop", function (e) { e.preventDefault(); });

    Array.prototype.forEach.call(list.children, enhance);
    renumber();

    addButton.addEventListener("click", function () {
      var index = parseInt(total.value, 10);
      var holder = document.createElement("ol");
      holder.innerHTML = template.innerHTML.replace(/__prefix__/g, index);
      var li = holder.firstElementChild;
      list.appendChild(li);
      total.value = index + 1;
      enhance(li);
      li.querySelectorAll("input[list]").forEach(setupTokens);
      renumber();
      var first = li.querySelector('.field:not([hidden]) input:not([type=hidden]), .field:not([hidden]) select');
      if (first) first.focus();
    });

    fieldset.querySelector("[data-no-js]").hidden = true;
    fieldset.querySelector("[data-js]").hidden = false;
  }

  /* Name boxes: our own suggestion list instead of the browser's datalist.
   * Nothing shows until something is typed, and only while the box has
   * focus (browsers show the whole list on a click into an empty box).
   * Comma-separated boxes (data-tokens, e.g. genres) suggest for the name
   * being typed: picking one completes it and adds ", ". Other boxes hold
   * one name: picking it fills the box. Without JavaScript the datalist
   * still works. */
  var tokenCount = 0;

  function setupTokens(input) {
    var several = input.hasAttribute("data-tokens");
    var datalist = document.getElementById(input.getAttribute("list"));
    if (!datalist || input.dataset.suggesting) return;
    input.dataset.suggesting = "1";
    var names = Array.prototype.map.call(datalist.options, function (o) { return o.value; });
    var id = "suggestions-" + (++tokenCount);
    var box = document.createElement("ul");
    box.id = id;
    box.className = "suggestions";
    box.setAttribute("role", "listbox");
    box.hidden = true;
    var wrap = document.createElement("span");
    wrap.className = "token-box";
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);
    wrap.appendChild(box);
    input.removeAttribute("list");
    input.setAttribute("role", "combobox");
    input.setAttribute("aria-autocomplete", "list");
    input.setAttribute("aria-controls", id);
    input.setAttribute("aria-expanded", "false");
    var active = -1;

    function parts() {
      var value = input.value;
      if (!several) return { before: "", typed: value.trim() };
      var cut = value.lastIndexOf(",");
      return { before: cut < 0 ? "" : value.slice(0, cut + 1), typed: value.slice(cut + 1).trim() };
    }

    function close() {
      box.hidden = true;
      box.innerHTML = "";
      active = -1;
      input.setAttribute("aria-expanded", "false");
      input.removeAttribute("aria-activedescendant");
    }

    function highlight(i) {
      var items = box.children;
      if (!items.length) return;
      active = (i + items.length) % items.length;
      Array.prototype.forEach.call(items, function (li, j) { li.setAttribute("aria-selected", j === active ? "true" : "false"); });
      input.setAttribute("aria-activedescendant", items[active].id);
      items[active].scrollIntoView({ block: "nearest" });
    }

    function pick(name) {
      var p = parts();
      var before = p.before ? p.before.replace(/\s*$/, " ") : "";
      input.value = several ? before + name + ", " : name;
      close();
      input.focus();
    }

    function update() {
      var p = parts();
      var typed = p.typed.toLowerCase();
      if (!typed) { close(); return; }
      var chosen = p.before.split(",").map(function (s) { return s.trim().toLowerCase(); });
      var matches = names.filter(function (n) {
        var lower = n.toLowerCase();
        return chosen.indexOf(lower) < 0 && lower.indexOf(typed) >= 0;
      });
      // Names starting with what was typed come first.
      matches.sort(function (a, b) {
        return (b.toLowerCase().indexOf(typed) === 0) - (a.toLowerCase().indexOf(typed) === 0);
      });
      box.innerHTML = "";
      matches.slice(0, 15).forEach(function (n, i) {
        var li = document.createElement("li");
        li.id = id + "-" + i;
        li.setAttribute("role", "option");
        li.textContent = n;
        li.addEventListener("mousedown", function (e) { e.preventDefault(); pick(n); });
        box.appendChild(li);
      });
      active = -1;
      box.hidden = !matches.length;
      input.setAttribute("aria-expanded", matches.length ? "true" : "false");
    }

    input.addEventListener("input", update);
    input.addEventListener("focus", update);  // shows matches again only if something is typed
    input.addEventListener("blur", close);
    input.addEventListener("keydown", function (e) {
      if (box.hidden) {
        if (e.key === "ArrowDown") { update(); highlight(0); e.preventDefault(); }
        return;
      }
      if (e.key === "ArrowDown") { highlight(active + 1); e.preventDefault(); }
      else if (e.key === "ArrowUp") { highlight(active - 1); e.preventDefault(); }
      else if ((e.key === "Enter" || e.key === "Tab") && active >= 0) { pick(box.children[active].textContent); e.preventDefault(); }
      else if (e.key === "Escape") { close(); e.preventDefault(); }
    });
  }

  /* "Use default URL slug": while ticked, the web address box is disabled (the server makes the address). */
  document.addEventListener("change", function (e) {
    var box = e.target.dataset && e.target.dataset.defaultSlug && document.getElementById(e.target.dataset.defaultSlug);
    if (box) box.disabled = e.target.checked;
  });

  document.addEventListener("focusout", function (e) {
    if (!e.target.id) return;
    document.querySelectorAll('input[data-default-from="' + e.target.id + '"]').forEach(function (box) {
      if (!box.value.trim()) box.value = e.target.value.trim();
    });
  });

  /* The letter to sort by, suggested from the name as it's typed, as core/sort_names.py files it: leading words
   * such as "The", "DJ" or "Mr" skipped (data-skip), then the first letter, or # for a number. A letter changed by
   * hand, or already saved, is left alone. */
  function sortLetter(title, skip) {
    var prefix = new RegExp("^(?:" + skip.join("|") + ")(?:\\.\\s*|\\s+)", "i");
    var name = title.trim(), m;
    while ((m = prefix.exec(name)) && name.slice(m[0].length).trim()) name = name.slice(m[0].length).trim();
    var plain = name.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").replace(/[ÆæÅå]/g, "A")
      .replace(/[ØøŒœ]/g, "O").replace(/ß/g, "S").replace(/\$/g, "S");
    var first = plain.match(/[A-Za-z0-9]/);
    if (!first) return name ? "#" : "";
    return /[0-9]/.test(first[0]) ? "#" : first[0].toUpperCase();
  }
  document.addEventListener("input", function (e) {
    if (!e.target.id) return;
    document.querySelectorAll('input[data-letter-from="' + e.target.id + '"]').forEach(function (box) {
      if (box.value && box.value !== box.dataset.suggested) return;
      box.value = box.dataset.suggested = sortLetter(e.target.value, box.dataset.skip.split(" "));
    });
  });

  // Also for rows added later, hence listening on the whole page.
  document.addEventListener("focusout", function (e) {
    var input = e.target;
    if (!input.matches || !input.matches("input[data-web-address]")) return;
    var value = input.value.trim();
    if (value && !/^[a-z][a-z0-9+.-]*:/i.test(value)) input.value = "https://" + value.replace(/^\/+/, "");
  });

  /* Pictures and audio files are sent as soon as they're chosen or
   * pasted, in pieces (Cloudflare refuses requests over 100 MB). Pictures
   * show a preview at once. Saving waits until uploads have finished. */
  var uploading = 0;

  function setupUpload(input) {
    var form = input.form;
    var holder = input.parentNode;
    var status = holder.querySelector(".upload-status");
    var preview = holder.querySelector(".new-preview");
    var newUpload = holder.querySelector(".new-upload");
    var pending = document.getElementById(input.dataset.pending);
    var kind = input.dataset.kind;
    var noun = kind === "image" ? "picture" : "audio file";
    var chunkBytes = parseInt(input.dataset.chunkBytes, 10);
    var maxBytes = parseInt(input.dataset.maxBytes, 10);
    var csrf = form.querySelector("input[name=csrfmiddlewaretoken]").value;
    var allowed = (input.getAttribute("accept") || "").split(",").filter(function (a) { return a[0] === "."; });
    var run = 0;  // a newer choice stops an older upload
    // A required box stops being required while an uploaded file stands in for it.
    var required = input.required || input.hasAttribute("data-required");
    var busy = false;

    function say(text) { if (status) status.textContent = text; }
    function setBusy(value) {
      if (value !== busy) uploading += value ? 1 : -1;
      busy = value;
      form.querySelectorAll("button[type=submit]").forEach(function (b) { b.disabled = uploading > 0; });
    }
    function mb(bytes) { return (bytes < 1048576 ? (bytes / 1048576).toFixed(1) : Math.round(bytes / 1048576).toLocaleString()) + " MB"; }
    function showPreview(file) {
      // The page holds an empty link; the picture goes in it once there is one (HTML has no picture without a file).
      var link = holder.querySelector(".new-preview-link");
      if (!link) return;
      if (!preview) {
        preview = document.createElement("img");
        preview.className = "new-preview";
        preview.alt = link.dataset.alt;
        link.append(preview);
      }
      if (preview.src) URL.revokeObjectURL(preview.src);
      if (chosenUrl) URL.revokeObjectURL(chosenUrl);
      chosenUrl = URL.createObjectURL(file);
      preview.src = URL.createObjectURL(file);
      link.href = preview.src;  // the full picture, in a new tab
      link.target = "_blank";
      link.rel = "noopener";
      newUpload.hidden = false;
      holder.querySelectorAll("a.preview, .remove-picture").forEach(function (a) { a.hidden = true; });  // the old picture
    }

    /* The picture editor (image_editor.js): crop and turn. Only the edit is sent, in a hidden box; the
       file goes up as chosen, and the server makes the edited copy when the form saves (images.py). */
    var editBox = input.dataset.edit ? document.getElementById(input.dataset.edit) : null;
    var chosenUrl = null, chosenEditable = false;
    function editSource() {
      if (newUpload && !newUpload.hidden && chosenUrl) return chosenEditable ? { src: chosenUrl, img: preview } : null;
      var waiting = holder.querySelector("p.pending:not([hidden]) a.preview");
      if (waiting) return /\.gif$/i.test(waiting.getAttribute("href")) ? null : { src: waiting.href, img: waiting.querySelector("img") };
      var current = holder.querySelector("a.preview:not([hidden])");
      if (current && input.dataset.original) return { src: input.dataset.original, img: current.querySelector("img"), saved: true };
      return null;
    }
    function openEditor(opener) {
      var source = editSource();
      if (!editBox || !source || !window.mnvibeImageEditor) return;
      var saved = null;
      try { saved = JSON.parse(editBox.value || (source.saved ? input.dataset.savedEdit || "" : "") || "null"); } catch (e) { saved = null; }
      window.mnvibeImageEditor.open(source.src, saved, function (edit) {
        var preview = edit.preview;
        delete edit.preview;
        editBox.value = JSON.stringify(edit);
        if (preview && source.img) {
          if (source.img.dataset.edited) URL.revokeObjectURL(source.img.src);
          source.img.src = URL.createObjectURL(preview);
          source.img.dataset.edited = "1";
        }
        say("Picture edited. The edit is saved with the form.");
      }, opener);
    }
    var editButton = null;
    if (editBox && kind === "image") {
      editButton = document.createElement("button");
      editButton.type = "button";
      editButton.className = "edit-picture";
      editButton.textContent = "Edit image";
      editButton.addEventListener("click", function () { openEditor(editButton); });
      var actions = holder.querySelector(".picture-actions");
      if (actions) actions.insertBefore(editButton, actions.firstChild);  // beside Remove picture
      else holder.insertBefore(editButton, status);
      var showEdit = function () { editButton.hidden = !editSource(); };
      showEdit();
      input.addEventListener("change", showEdit);
      holder.addEventListener("click", function () { setTimeout(showEdit, 0); });
      input.showEdit = showEdit;
    }

    form.addEventListener("submit", function (e) {
      if (busy) { e.preventDefault(); say("Please wait: the " + noun + " is still uploading."); }
    });

    function upload(file) {
      var mine = ++run;
      var dot = file.name.lastIndexOf(".");
      var ext = dot < 0 ? "" : file.name.slice(dot).toLowerCase();
      if (allowed.length && allowed.indexOf(ext) < 0) {
        input.value = "";
        say("That isn't a " + noun + " this site can use (" + allowed.join(", ") + ").");
        return;
      }
      if (file.size > maxBytes) {
        input.value = "";
        say(file.name + " is " + mb(file.size) + "; " + noun + "s can be up to " + mb(maxBytes) + ".");
        return;
      }
      if (kind === "image") {
        showPreview(file);
        if (editBox) {
          editBox.value = "";  // a new picture starts unedited
          chosenEditable = ext !== ".gif";
          if (editButton) input.showEdit();
          if (chosenEditable) openEditor(editButton || input);
        }
      }
      pending.value = "";
      setBusy(true);
      var token = "", offset = 0, failures = 0, lastShown = -1;

      function fail(text) {
        if (mine !== run) return;
        setBusy(false);
        input.value = "";
        input.required = required;
        if (newUpload) newUpload.hidden = true;
        if (editBox) editBox.value = "";
        if (input.showEdit) input.showEdit();
        say("Upload failed: " + text + " Choose the file again to retry.");
      }

      function next() {
        if (mine !== run) return;
        if (offset >= file.size) {
          pending.value = token;
          input.value = "";  // the token stands in for the file now
          input.required = false;
          setBusy(false);
          say(file.name + " is uploaded and will be saved with the form.");
          return;
        }
        var percent = Math.floor(100 * offset / file.size);
        if (percent !== lastShown && percent % 5 === 0) { say("Uploading " + file.name + ": " + percent + "%"); lastShown = percent; }
        var body = new FormData();
        body.append("kind", kind);
        body.append("filename", file.name);
        body.append("total", file.size);
        body.append("offset", offset);
        body.append("token", token);
        body.append("chunk", file.slice(offset, offset + chunkBytes), file.name);
        fetch(input.dataset.upload, {
          method: "POST", body: body, credentials: "same-origin", headers: { "X-CSRFToken": csrf }
        }).then(function (response) {
          return response.json().catch(function () { return {}; }).then(function (data) {
            if (response.ok || response.status === 409) {
              token = data.token || token;
              offset = data.received;
              failures = 0;
              next();
            } else if (data.error) {
              fail(data.error);
            } else {
              throw new Error(response.status);
            }
          });
        }).catch(function () {
          if (++failures > 5) { fail("the connection kept dropping."); return; }
          say("Connection trouble, retrying… (" + Math.floor(100 * offset / file.size) + "% sent)");
          setTimeout(next, 2000 * failures);
        });
      }
      next();
    }

    input.addEventListener("change", function () {
      if (input.files[0]) upload(input.files[0]);
    });
    input.uploadFile = upload;  // for pasting

    // Remove: drop a just-uploaded (or kept-from-last-try) picture before saving.
    function remove() {
      run++;  // stops an upload still in progress
      setBusy(false);
      if (pending.value) {
        var body = new FormData();
        body.append("token", pending.value);
        fetch(input.dataset.discard, { method: "POST", body: body, credentials: "same-origin", headers: { "X-CSRFToken": csrf } });
      }
      pending.value = "";
      input.value = "";
      input.required = required;
      if (editBox) editBox.value = "";
      chosenUrl = null;
      if (newUpload) newUpload.hidden = true;
      holder.querySelectorAll("p.pending").forEach(function (p) { p.hidden = true; });
      holder.querySelectorAll("a.preview, .remove-picture").forEach(function (a) { if (!a.closest("p.pending")) a.hidden = false; });
      say("Picture removed.");
      input.focus();
    }
    /* Remove picture: after asking, the saved picture is removed at once (not with the form). */
    holder.querySelectorAll(".remove-picture").forEach(function (button) {
      var box = holder.querySelector(".clear-box");
      if (box) box.hidden = true;
      button.hidden = false;
      button.addEventListener("click", function () {
        if (!window.confirm("Remove this picture? It's removed immediately.")) return;
        button.disabled = true;
        fetch(button.dataset.url, { method: "POST", credentials: "same-origin", headers: { "X-CSRFToken": csrf } })
          .then(function (response) {
            if (!response.ok) throw new Error(response.status);
            holder.querySelectorAll("a.preview, .picture-actions, .replace-label").forEach(function (el) {
              if (!el.closest("p.pending, .new-upload")) el.remove();
            });
            delete input.dataset.original;
            delete input.dataset.savedEdit;
            if (editBox) editBox.value = "";
            if (editButton && !editButton.isConnected) holder.insertBefore(editButton, status);
            if (input.showEdit) input.showEdit();
            say("Picture removed.");
            input.focus();
          })
          .catch(function () {
            button.disabled = false;
            say("The picture couldn't be removed. Please try again.");
          });
      });
    });
    holder.querySelectorAll(".remove-upload").forEach(function (button) {
      button.hidden = false;
      button.addEventListener("click", remove);
    });
  }

  /* A pasted picture has no name; give it one from its type. */
  function pastedFile(blob) {
    var ext = { "image/jpeg": "jpg", "image/png": "png", "image/gif": "gif", "image/webp": "webp" }[blob.type] || "png";
    var stamp = new Date().toISOString().slice(0, 19).replace(/[-:]/g, "").replace("T", "-");
    return new File([blob], "pasted-" + stamp + "." + ext, { type: blob.type });
  }

  /* Ctrl+V with a picture on the clipboard: it goes to the picture box that
   * has focus (or contains it), or to the only picture box on the page.
   * Pasting into a text box is left alone. */
  document.addEventListener("paste", function (e) {
    var files = Array.prototype.filter.call((e.clipboardData && e.clipboardData.files) || [], function (f) {
      return f.type.indexOf("image/") === 0;
    });
    if (!files.length) return;
    var target = e.target;
    var inPictureBox = target.closest && target.closest(".field");
    var box = inPictureBox && inPictureBox.querySelector('input[data-kind="image"]');
    if (!box) {
      var typing = target.matches && target.matches("input:not([type=file]), textarea, [contenteditable]");
      var all = document.querySelectorAll('input[data-kind="image"]');
      if (typing || all.length !== 1) return;
      box = all[0];
    }
    e.preventDefault();
    box.uploadFile(pastedFile(files[0]));
  });

  /* Venue form: the map preview follows the name and address as they're
   * typed (redrawn on leaving a box). Google finds the place itself. */
  function setupMapPreview(frame) {
    var sources = frame.dataset.mapFrom.split(" ").map(function (id) { return document.getElementById(id); });
    var empty = frame.parentNode.querySelector(".map-empty");
    function redraw() {
      var values = sources.map(function (box) { return box ? box.value.trim() : ""; });
      var hasAddress = values[1] || values[2];  // street or city
      if (!hasAddress) { frame.hidden = true; if (empty) empty.hidden = false; return; }
      var src = frame.dataset.mapBase + "&q=" + encodeURIComponent(values.filter(Boolean).join(", "));
      if (frame.src !== src) frame.src = src;
      frame.hidden = false;
      if (empty) empty.hidden = true;
    }
    sources.forEach(function (box) { if (box) box.addEventListener("change", redraw); });
    redraw();
  }

  /* --- Show times and repeating (the show form) --- */
  var DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
  var NTH = ["1st", "2nd", "3rd", "4th", "5th"];

  function parseDay(value) {  // "2027-01-09" -> local Date, or null
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || "");
    return m ? new Date(+m[1], +m[2] - 1, +m[3]) : null;
  }

  function isoDay(d) {
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }

  function setupShowTimes() {
    var startDay = document.getElementById("id_starts_at_0"), startTime = document.getElementById("id_starts_at_1");
    var endDay = document.getElementById("id_ends_at_0"), endTime = document.getElementById("id_ends_at_1");
    if (!startDay || !endDay) return;
    var endDayByHand = !!endDay.value && endDay.value !== startDay.value;
    endDay.addEventListener("input", function () { endDayByHand = true; });

    function followStart() {
      if (endDayByHand || !startDay.value) return;
      var day = parseDay(startDay.value);
      if (startTime.value && endTime.value && endTime.value <= startTime.value) day.setDate(day.getDate() + 1);
      endDay.value = isoDay(day);
    }
    [startDay, startTime, endTime].forEach(function (el) { el.addEventListener("change", followStart); });

    var repeats = document.getElementById("id_repeats");
    if (!repeats) return;
    var boxes = ["id_repeat_every", "id_repeat_until"].map(function (id) {
      return document.getElementById(id).closest(".field");
    });
    var everyBox = boxes[0], repeatsBox = repeats.closest(".field");
    var applyTo = document.querySelectorAll("input[name=apply_to]");

    function refresh() {
      var day = parseDay(startDay.value);
      if (day) {
        var name = DAYS[day.getDay()], nth = Math.floor((day.getDate() - 1) / 7);
        var next = new Date(day); next.setDate(day.getDate() + 7);
        repeats.querySelector("option[value=weekly]").textContent = "Weekly on " + name;
        repeats.querySelector("option[value=monthly]").textContent =
          nth === 4 ? "Monthly on the 5th " + name + " (not every month has one)" : "Monthly on the " + NTH[nth] + " " + name;
        repeats.querySelector("option[value=monthly_last]").textContent =
          "Monthly on the last " + name + (next.getMonth() === day.getMonth() ? " (the start date isn't one)" : "");
      }
      var thisOnly = Array.prototype.some.call(applyTo, function (r) { return r.checked && r.value === "this"; });
      repeatsBox.hidden = thisOnly;
      boxes.forEach(function (box) { box.hidden = thisOnly || !repeats.value; });
      everyBox.hidden = everyBox.hidden || repeats.value !== "weekly";
    }
    [startDay, repeats].concat(Array.prototype.slice.call(applyTo)).forEach(function (el) {
      el.addEventListener("change", refresh);
    });
    refresh();
  }

  /* Leaving without saving. If anything was changed since the page opened
   * (a box, a row, a picture), or the form came back with problems (so what's
   * in it was never saved), ask first: a warning toast for any link away
   * (Cancel included), and the browser's own question for Back, closing the
   * tab or typing an address (a page can't ask those its own way). Saving
   * never asks. Without JavaScript nothing asks. */
  function setupLeaving(form) {
    var cancel = form.querySelector("a[data-cancel]");
    function editors() { return (window.tinymce && window.tinymce.get ? window.tinymce.get() : []) || []; }
    // Rich text boxes (TinyMCE tidies their HTML as it starts) are asked separately.
    var rich = Array.prototype.map.call(form.querySelectorAll("textarea[data-mce-conf]"), function (t) { return t.name; });
    function snapshot() {
      var parts = [];
      new FormData(form).forEach(function (value, name) {
        if (name === "csrfmiddlewaretoken" || typeof value !== "string" || rich.indexOf(name) >= 0) return;
        parts.push(name + "=" + value);
      });
      Array.prototype.forEach.call(form.querySelectorAll("input[type=file]"), function (f) {
        if (f.files && f.files.length) parts.push(f.name + "=(file)");
      });
      return parts.join("&");
    }
    var start = snapshot();
    var leaving = false;  // saving, or already said yes
    function changed() {
      return (cancel && cancel.hasAttribute("data-unsaved")) || snapshot() !== start || uploading > 0 ||
        editors().some(function (ed) { return ed.isDirty(); });
    }
    // Any link away from the page (Cancel, the menus, the header...), before pages.js would swap the next page in
    // (where the browser never asks): a warning toast, OK to go on, Cancel to stay. Links to a new tab, downloads
    // and spots on this page don't ask.
    document.addEventListener("click", function (e) {
      if (leaving || !form.isConnected || e.defaultPrevented || e.button !== 0 ||
          e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      var link = e.target.closest && e.target.closest("a[href]");
      if (!link || link.hasAttribute("download") || (link.target && link.target !== "_self")) return;
      var url = new URL(link.href, location.href);
      if (url.pathname === location.pathname && url.search === location.search && url.hash) return;
      if (!changed()) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      document.dispatchEvent(new CustomEvent("mnv:toast", { detail: {
        text: "Leave without saving? Your changes will be lost.", kind: "warning",
        actions: [
          { label: "OK", run: function () { leaving = true; link.click(); } },
          { label: "Cancel", secondary: true }
        ]
      } }));
    }, true);
    form.addEventListener("submit", function () { leaving = true; });
    window.addEventListener("beforeunload", function (e) {
      if (leaving || !form.isConnected || !changed()) return;
      e.preventDefault();
      e.returnValue = "";
    });
  }

  /* A show or media item not published yet: new things added only for it (a venue, artists...) are
   * deleted if it stops using them. A pop-up says so as soon as one is taken off the form (a row
   * removed, or a different name chosen). */
  function setupOnlyHere() {
    var data = document.getElementById("only-here");
    if (!data) return;
    var info = JSON.parse(data.textContent);
    var form = data.closest("form");
    var told = {};  // labels already warned about while they're off the form
    function inUse() {
      var names = {};
      form.querySelectorAll("input[type=text], input:not([type])").forEach(function (input) {
        var li = input.closest("ol.rows > li");
        if (li && li.hidden) return;  // a removed row
        input.value.split(",").forEach(function (part) { names[part.trim().toLowerCase()] = true; });
      });
      return names;
    }
    function check() {
      var names = inUse();
      var fresh = [];
      info.things.forEach(function (thing) {
        var gone = !thing.names.some(function (name) { return names[name.toLowerCase()]; });
        if (gone && !told[thing.label]) fresh.push(thing.label);
        told[thing.label] = gone;
      });
      if (!fresh.length) return;
      var list = fresh.length === 1 ? fresh[0] : fresh.slice(0, -1).join(", ") + " and " + fresh[fresh.length - 1];
      window.alert("Saving will delete " + list + ". " + (fresh.length === 1 ? "It was" : "They were") +
        " only added for this " + info.noun + ", which isn't published yet.");
    }
    form.addEventListener("change", check);
    form.addEventListener("click", function (e) {
      if (e.target.closest(".remove-row")) setTimeout(check, 0);
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    setupOnlyHere();
    document.querySelectorAll("fieldset[data-rows]").forEach(setupRows);
    document.querySelectorAll("input[list]").forEach(setupTokens);
    document.querySelectorAll("input[data-upload]").forEach(setupUpload);
    document.querySelectorAll("iframe[data-map-from]").forEach(setupMapPreview);
    setupShowTimes();
    document.querySelectorAll("a[data-cancel]").forEach(function (link) { setupLeaving(link.closest("form")); });
  });
})();
