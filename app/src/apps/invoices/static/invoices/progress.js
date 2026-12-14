// Reading page: poll the batch's progress every 2 s; make it obvious what is happening now.
(function () {
  "use strict";
  var url = JSON.parse(document.getElementById("progress-url").textContent);
  var CHIP = {
    READY: "ok", REGISTERED: "ok", NEEDS_REVIEW: "rev",
    CANNOT_REGISTER: "blk", READ_FAILED: "blk", REJECTED: "muted"
  };
  var STEP = { reading: "AI is reading", checking: "Checking totals, supplier and duplicates" };
  var SHORT = { reading: "AI is reading", checking: "Checking" };
  var line = document.getElementById("statusline");
  var current = null;   // {id, stage, seconds} from the last poll
  var tick = null;

  function $(id) { return document.getElementById(id); }
  function yen(n) { return n === null || n === undefined ? "—" : "¥" + n.toLocaleString("en-US"); }
  function plural(n, word) { return n + " " + word + (n === 1 ? "" : "s"); }
  function duration(s) {
    if (s < 60) return "less than a minute";
    var m = Math.round(s / 60);
    return "about " + plural(m, "min");
  }

  function setStatus(state, text) {
    line.dataset.state = state;
    $("status-text").textContent = text;
  }

  function showCurrent() {
    if (!current) return;
    var text = STEP[current.stage] || current.stage;
    setStatus("working", "Reading " + current.filename + " — " + text + " · " + current.seconds + " s");
    var cell = document.querySelector('tr[data-id="' + current.id + '"] [data-field="stage"]');
    if (cell) cell.innerHTML = '<span class="spinner small"></span>' + SHORT[current.stage] + " · " + current.seconds + " s";
  }

  function render(p) {
    var finished = p.done === p.total;
    current = p.current;

    $("n-ready").textContent = p.counts.ready;
    $("n-review").textContent = p.counts.needs_review;
    $("n-blocked").textContent = p.counts.cannot_register;
    $("done-label").textContent = p.done + " of " + p.total + " done";
    $("bar-fill").style.width = (p.total ? Math.round((p.done / p.total) * 100) : 0) + "%";
    $("eta-label").textContent = !finished && p.eta_seconds !== null ? duration(p.eta_seconds) + " left" : "";
    document.title = finished ? "Done · Reading invoices" : "(" + p.done + "/" + p.total + ") Reading invoices";

    p.invoices.forEach(function (inv) {
      var tr = document.querySelector('tr[data-id="' + inv.id + '"]');
      if (!tr) return;
      var f = function (name) { return tr.querySelector('[data-field="' + name + '"]'); };
      tr.classList.toggle("current", !!current && current.id === inv.id);
      tr.classList.toggle("queued", inv.stage === "waiting");
      if (inv.stage === "done") f("stage").innerHTML = '<span class="okmark">✓</span> Done';
      else if (inv.stage === "waiting") f("stage").textContent = inv.queue_position ? "In queue · #" + inv.queue_position : "In queue";
      f("chip").textContent = inv.stage === "waiting" ? "Waiting" : inv.status_label;
      f("chip").className = "chip " + (CHIP[inv.status] || "busy");
      f("reason").textContent = inv.stage === "done" ? inv.reason : "";
      f("number").textContent = inv.invoice_number;
      f("amount").textContent = yen(inv.amount);
    });

    if (finished) {
      var c = p.counts;
      setStatus("done", "All " + plural(p.total, "invoice") + " read: " + c.ready + " ready, " +
        c.needs_review + " need review, " + c.cannot_register + " can’t be registered" +
        (c.read_failed ? ", " + c.read_failed + " could not be read" : "") + ".");
      $("title").textContent = plural(p.total, "invoice") + " read";
    } else if (current) {
      showCurrent();
    } else if (p.paused_until) {
      setStatus("stalled", "Paused: " + p.pause_reason + " Nothing is lost; the files stay in the queue.");
    } else if (p.waiting_to_start) {
      setStatus("stalled", "Waiting for the reader to start. If this does not change, the worker may not be running.");
    } else {
      setStatus("working", "Starting the next invoice…");
    }
    $("confirm").hidden = !finished;
    return finished;
  }

  // Between polls, count the seconds of the current file so the page visibly moves.
  tick = setInterval(function () {
    if (current) { current.seconds += 1; showCurrent(); }
  }, 1000);

  function poll() {
    fetch(url, { credentials: "same-origin" })
      .then(function (r) { return r.json(); })
      .then(function (p) {
        if (render(p)) { clearInterval(tick); return; }
        setTimeout(poll, 2000);
      })
      .catch(function () {
        setStatus("stalled", "Lost contact with the server. Retrying…");
        setTimeout(poll, 5000);
      });
  }
  poll();
})();
