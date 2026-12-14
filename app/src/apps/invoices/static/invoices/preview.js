// Hover (or keyboard focus) on a file name shows the invoice in a floating preview.
(function () {
  "use strict";
  if (!window.matchMedia("(hover: hover)").matches) return;  // touch: tap opens the page
  var pop = null, timer = null, owner = null;

  function hide() {
    clearTimeout(timer);
    if (pop) { pop.remove(); pop = null; owner = null; }
  }

  function place(link) {
    var r = link.getBoundingClientRect();
    var w = pop.offsetWidth, h = pop.offsetHeight;
    var left = r.right + 16;
    if (left + w > window.innerWidth - 8) left = Math.max(8, r.left - w - 16);
    var top = Math.min(Math.max(8, r.top - 40), window.innerHeight - h - 8);
    pop.style.left = left + "px";
    pop.style.top = top + "px";
  }

  function show(link) {
    hide();
    owner = link;
    pop = document.createElement("div");
    pop.className = "preview";
    if (link.dataset.kind === "pdf") {
      var frame = document.createElement("iframe");
      frame.src = link.dataset.preview + "#toolbar=0&navpanes=0&view=FitH";
      frame.title = "Preview";
      pop.appendChild(frame);
    } else {
      var img = document.createElement("img");
      img.src = link.dataset.preview;
      img.alt = "Preview";
      img.addEventListener("load", function () { if (pop) place(link); });
      pop.appendChild(img);
    }
    var hint = document.createElement("div");
    hint.className = "hint";
    hint.textContent = "Click to view larger and zoom";
    pop.appendChild(hint);
    document.body.appendChild(pop);
    place(link);
  }

  function arm(event) {
    var link = event.target.closest && event.target.closest("a.pv");
    if (!link || link === owner) return;
    clearTimeout(timer);
    timer = setTimeout(function () { show(link); }, 300);
  }

  function disarm(event) {
    var link = event.target.closest && event.target.closest("a.pv");
    if (link) hide();
  }

  document.addEventListener("mouseover", arm);
  document.addEventListener("focusin", arm);
  document.addEventListener("mouseout", disarm);
  document.addEventListener("focusout", disarm);
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") hide(); });
  document.addEventListener("click", hide, true);
  window.addEventListener("scroll", hide, { passive: true });
})();
