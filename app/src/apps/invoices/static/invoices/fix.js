// Fix screen helpers. Display only: the server runs every check when the form is saved.
(function () {
  "use strict";
  var form = document.getElementById("fix-form");
  if (!form) return;

  var RATE = { T10: 10, T08: 8 };

  function field(name) { return form.querySelector('[name="' + name + '"]'); }

  function yenValue(input) {
    if (!input) return null;
    var text = input.value.replace(/[,¥￥\s]/g, "");
    return /^-?\d+$/.test(text) ? parseInt(text, 10) : null;
  }

  function yen(n) { return n === null ? "—" : "¥" + n.toLocaleString("en-US"); }

  // --- Highlight the fields the checks point at ---
  var highlight = JSON.parse(document.getElementById("highlight").textContent || "[]");
  highlight.forEach(function (name) {
    var input = field(name);
    if (!input) return;
    input.classList.add("flag");
    var box = input.closest(".fld");
    if (box && !box.querySelector(".tag")) {
      box.querySelector("label").insertAdjacentHTML("beforeend", '<span class="tag">Check this</span>');
    }
  });
  if (form.querySelector('[data-card="1"]')) {
    var first = form.querySelector(".flag");
    if (first) first.focus({ preventScroll: true });
  }

  // --- "Use calculated value" fills the fields; the clerk still saves ---
  form.querySelectorAll("[data-fill]").forEach(function (button) {
    button.addEventListener("click", function () {
      var values = JSON.parse(button.getAttribute("data-fill"));
      Object.keys(values).forEach(function (name) {
        var input = field(name);
        if (!input) return;
        input.value = values[name];
        input.classList.add("filled");
      });
      recalc();
    });
  });

  // --- Lines: add and remove ---
  var body = document.getElementById("lines");
  var total = field("lines-TOTAL_FORMS");
  document.getElementById("add-line").addEventListener("click", function () {
    var index = parseInt(total.value, 10);
    var html = document.getElementById("line-template").innerHTML.replace(/__prefix__/g, index);
    body.insertAdjacentHTML("beforeend", html);
    total.value = index + 1;
    var added = body.lastElementChild;
    added.querySelector("input").focus();
    recalc();
  });
  body.addEventListener("change", function (event) {
    if (event.target.name && /-DELETE$/.test(event.target.name)) {
      event.target.closest("tr").classList.toggle("removed", event.target.checked);
      recalc();
    }
  });
  body.querySelectorAll('input[name$="-DELETE"]:checked').forEach(function (box) {
    box.closest("tr").classList.add("removed");
  });

  // --- Live calculated totals, the accounting system's way ---
  function recalc() {
    var subtotal = 0, taxable = { T10: 0, T08: 0 }, complete = true, any = false;
    body.querySelectorAll("tr.line").forEach(function (row) {
      if (row.classList.contains("removed")) return;
      var amount = yenValue(row.querySelector('[name$="-amount"]'));
      var code = row.querySelector('[name$="-tax_code"]').value;
      var description = row.querySelector('[name$="-description"]').value.trim();
      if (amount === null && !description) return; // an empty new line is ignored
      any = true;
      if (amount === null || !(code in RATE)) { complete = false; return; }
      subtotal += amount;
      taxable[code] += amount;
    });
    var calc = {};
    if (any && complete) {
      var tax = { T10: Math.floor(taxable.T10 * RATE.T10 / 100), T08: Math.floor(taxable.T08 * RATE.T08 / 100) };
      calc = {
        "subtotal": subtotal,
        "T10-taxable": taxable.T10, "T10-tax": tax.T10,
        "T08-taxable": taxable.T08, "T08-tax": tax.T08,
        "tax": tax.T10 + tax.T08,
        "total": subtotal + tax.T10 + tax.T08
      };
    }
    var mismatch = false;
    form.querySelectorAll("[data-calc]").forEach(function (cell) {
      var key = cell.getAttribute("data-calc");
      var value = key in calc ? calc[key] : null;
      var printed = yenValue(cell.parentElement.querySelector("input"));
      cell.textContent = yen(value);
      var differs = value !== null && printed !== null && printed !== value;
      cell.classList.toggle("diff", differs);
      if (differs) mismatch = true;
      var match = form.querySelector('[data-match="' + key + '"]');
      if (match) {
        match.classList.toggle("off", differs);
        match.classList.toggle("ok", value !== null && printed !== null && !differs);
        match.textContent = differs
          ? "✕ off by " + yen(Math.abs(printed - value))
          : (value !== null && printed !== null ? "✓" : "");
      }
    });
    updateCards();
    updateApprove(mismatch, any && complete);
  }

  // --- Card badges: "To fix" until the values or answers look right (the save decides) ---
  function updateCards() {
    form.querySelectorAll(".qcard").forEach(function (card) {
      var pill = card.querySelector("[data-pill]");
      if (!pill || card.classList.contains("answered")) return;
      var looksFixed = false, answered = false;
      var question = card.querySelector("[data-question]");
      if (question) {
        answered = question.type === "checkbox" ? question.checked : !!question.value;
      }
      var target = card.getAttribute("data-fill-target");
      if (target) {
        var values = JSON.parse(target);
        looksFixed = Object.keys(values).every(function (name) {
          return yenValue(field(name)) === values[name];
        });
      }
      var state = answered ? "Answered" : looksFixed ? "Looks fixed · save to confirm" : "To fix";
      pill.textContent = state;
      pill.className = "pill " + (answered ? "done" : looksFixed ? "fixed" : "todo");
      card.classList.toggle("looks-fixed", looksFixed || answered);
    });
  }

  // --- Approve waits for the questions to be answered ---
  var approve = document.getElementById("approve");
  var hint = document.getElementById("approve-hint");
  function updateApprove(mismatch, complete) {
    var open = [];
    form.querySelectorAll("[data-question]").forEach(function (q) {
      if (q.type === "checkbox" ? !q.checked : !q.value) open.push(q);
    });
    approve.disabled = open.length > 0;
    if (open.length) {
      hint.textContent = open[0].type === "checkbox"
        ? "Confirm the handwritten change to continue."
        : "Choose the supplier to continue.";
    } else if (!complete) {
      hint.textContent = "Every line needs an amount and a tax rate.";
    } else if (mismatch) {
      hint.textContent = "The amounts on the invoice don’t match the calculated ones yet.";
    } else {
      hint.textContent = "";
    }
  }

  form.addEventListener("input", recalc);
  form.addEventListener("change", recalc);
  recalc();
})();
