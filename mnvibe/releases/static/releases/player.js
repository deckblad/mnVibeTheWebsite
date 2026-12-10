/* The audio player on recording pages: a waveform (wavesurfer.js) drawn
 * from the file's precomputed peaks (mnvibe/core/waveforms.py), a
 * Play/Pause button, the time and a volume slider.
 *
 * The page starts with the browser's own <audio> player. It's swapped for
 * the waveform only once the peaks have loaded, so without JavaScript, or
 * before a file's waveform has been made, the plain player still works.
 * The waveform uses that same <audio> element, so the file streams as it
 * plays rather than downloading first.
 */
(function () {
  "use strict";

  function clock(seconds) {
    seconds = Math.max(0, Math.floor(seconds || 0));
    var h = Math.floor(seconds / 3600), m = Math.floor(seconds / 60) % 60, s = seconds % 60;
    var mm = h ? String(m).padStart(2, "0") : String(m);
    return (h ? h + ":" : "") + mm + ":" + String(s).padStart(2, "0");
  }

  /* audiowaveform JSON: interleaved min/max pairs -> one peak per pair, 0..1. */
  function peaksFrom(waveform) {
    var data = waveform.data, peaks = new Array(data.length / 2), top = 0, i;
    for (i = 0; i < peaks.length; i++) {
      peaks[i] = Math.max(Math.abs(data[2 * i]), Math.abs(data[2 * i + 1]));
      if (peaks[i] > top) top = peaks[i];
    }
    for (i = 0; i < peaks.length; i++) peaks[i] = top ? peaks[i] / top : 0;
    return { peaks: peaks, duration: waveform.length * waveform.samples_per_pixel / waveform.sample_rate };
  }

  function setup(player) {
    var audio = player.querySelector("audio");
    var url = player.dataset.peaks;
    if (!url || !audio || typeof WaveSurfer === "undefined") return;

    fetch(url).then(function (r) {
      if (!r.ok) throw new Error(r.status);
      return r.json();
    }).then(function (waveform) {
      var w = peaksFrom(waveform);
      var controls = player.querySelector(".player-controls");
      var box = player.querySelector(".waveform");
      var button = player.querySelector(".playpause");
      var time = player.querySelector(".time");
      var volume = player.querySelector(".volume");
      var duration = w.duration;

      // wavesurfer's own default look; styling comes with the site design.
      var css = getComputedStyle(box);
      var ws = WaveSurfer.create({
        container: box, media: audio, peaks: [w.peaks], duration: duration,
        // Colors come from the stylesheet (--wave, --wave-played, --text).
        waveColor: css.getPropertyValue("--wave").trim() || "#999",
        progressColor: css.getPropertyValue("--wave-played").trim() || "#555",
        cursorColor: css.getPropertyValue("--text").trim() || "#333",
      });
      audio.controls = false;
      controls.hidden = false;
      box.hidden = false;

      function show() {
        var now = ws.getCurrentTime();
        time.textContent = clock(now) + " / " + clock(duration);
        box.setAttribute("aria-valuenow", Math.floor(now));
        box.setAttribute("aria-valuetext", clock(now) + " of " + clock(duration));
      }
      box.setAttribute("aria-valuemax", Math.floor(duration));
      show();

      button.addEventListener("click", function () { ws.playPause(); });
      ws.on("play", function () { button.textContent = "Pause"; });
      ws.on("pause", function () { button.textContent = "Play"; });
      ws.on("finish", function () { button.textContent = "Play"; });
      ws.on("timeupdate", show);
      ws.on("ready", function () { duration = ws.getDuration() || duration; show(); });

      ws.setVolume(parseFloat(volume.value));
      volume.addEventListener("input", function () { ws.setVolume(parseFloat(volume.value)); });

      // The waveform is also a slider: arrow keys move 10 seconds,
      // Page Up/Down a minute, Home/End to the start or end.
      box.addEventListener("keydown", function (e) {
        var steps = { ArrowRight: 10, ArrowUp: 10, ArrowLeft: -10, ArrowDown: -10, PageUp: 60, PageDown: -60 };
        var now = ws.getCurrentTime(), to;
        if (e.key in steps) to = now + steps[e.key];
        else if (e.key === "Home") to = 0;
        else if (e.key === "End") to = duration;
        else return;
        e.preventDefault();
        ws.setTime(Math.min(Math.max(to, 0), duration));
        show();
      });
    }).catch(function () { /* keep the browser's own player */ });
  }

  function setUp() {
    document.querySelectorAll(".player[data-peaks]").forEach(setup);
  }
  // On load, and after pages.js swaps in a new page.
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", setUp);
  else setUp();
  document.addEventListener("mnv:page", setUp);
})();
