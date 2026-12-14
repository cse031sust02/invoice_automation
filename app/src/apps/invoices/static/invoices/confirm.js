// Confirm page: keep "Register N invoices · ¥total" in step with the ticked boxes.
(function () {
  "use strict";
  var form = document.getElementById("confirm-form");
  if (!form) return;
  var button = document.getElementById("register");
  var boxes = form.querySelectorAll('input[name="invoice"]');

  function update() {
    var n = 0, total = 0;
    boxes.forEach(function (box) {
      if (box.checked) { n += 1; total += Number(box.dataset.amount); }
    });
    button.textContent = "Register " + n + " invoice" + (n === 1 ? "" : "s") +
      " · ¥" + total.toLocaleString("en-US");
    button.disabled = n === 0;
  }
  boxes.forEach(function (box) { box.addEventListener("change", update); });
  form.addEventListener("submit", function () {
    button.disabled = true;
    button.textContent = "Registering…";
  });
})();
