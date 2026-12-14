// Full-window invoice viewer. Images: zoom (buttons, wheel at the pointer, keys), drag to move.
// PDFs: the browser's own viewer at full size. Opened by any element with data-view.
(function () {
  "use strict";
  var MIN = 0.1, MAX = 8, STEP = 1.25;
  var overlay = null, stage = null, img = null, label = null;
  var scale = 1, x = 0, y = 0, fit = 1, drag = null, lastFocus = null;

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text) e.textContent = text;
    return e;
  }

  function button(text, title, onClick) {
    var b = el("button", "vbtn", text);
    b.type = "button";
    b.title = title;
    b.setAttribute("aria-label", title);
    b.addEventListener("click", onClick);
    return b;
  }

  function apply() {
    img.style.transform = "translate(" + x + "px," + y + "px) scale(" + scale + ")";
    label.textContent = Math.round(scale * 100) + "%";
  }

  // Zoom to `next`, keeping the point (px, py) of the stage where it is.
  function zoomTo(next, px, py) {
    next = Math.min(MAX, Math.max(MIN, next));
    var rect = stage.getBoundingClientRect();
    if (px === undefined) { px = rect.width / 2; py = rect.height / 2; }
    x = px - (px - x) * (next / scale);
    y = py - (py - y) * (next / scale);
    scale = next;
    apply();
  }

  function fitToStage() {
    var rect = stage.getBoundingClientRect();
    var w = img.naturalWidth || 1, h = img.naturalHeight || 1;
    fit = Math.min(rect.width / w, rect.height / h, 1) * 0.98;
    scale = fit;
    x = (rect.width - w * scale) / 2;
    y = (rect.height - h * scale) / 2;
    apply();
  }

  function actual() { zoomTo(1); }

  function close() {
    if (!overlay) return;
    overlay.remove();
    overlay = stage = img = label = null;
    document.removeEventListener("keydown", onKey);
    document.body.classList.remove("viewing");
    if (lastFocus) lastFocus.focus();
  }

  function onKey(e) {
    if (e.key === "Escape") return close();
    if (!img) return;
    if (e.key === "+" || e.key === "=") zoomTo(scale * STEP);
    else if (e.key === "-") zoomTo(scale / STEP);
    else if (e.key === "0") fitToStage();
    else if (e.key === "1") actual();
    else return;
    e.preventDefault();
  }

  function open(url, kind, name) {
    close();
    lastFocus = document.activeElement;
    overlay = el("div", "viewer");
    overlay.setAttribute("role", "dialog");
    overlay.setAttribute("aria-modal", "true");
    overlay.setAttribute("aria-label", name);

    var bar = el("div", "vbar");
    bar.appendChild(el("strong", "vname", name));
    var tools = el("div", "vtools");
    if (kind !== "pdf") {
      label = el("span", "vzoom", "100%");
      tools.appendChild(button("−", "Zoom out (-)", function () { zoomTo(scale / STEP); }));
      tools.appendChild(label);
      tools.appendChild(button("+", "Zoom in (+)", function () { zoomTo(scale * STEP); }));
      tools.appendChild(button("Fit", "Fit to window (0)", fitToStage));
      tools.appendChild(button("100%", "Actual size (1)", actual));
    }
    var tab = el("a", "vbtn", "Open in new tab");
    tab.href = url;
    tab.target = "_blank";
    tab.rel = "noopener";
    tools.appendChild(tab);
    var closeBtn = button("✕", "Close (Esc)", close);
    tools.appendChild(closeBtn);
    bar.appendChild(tools);
    overlay.appendChild(bar);

    stage = el("div", "vstage");
    overlay.appendChild(stage);
    document.body.appendChild(overlay);
    document.body.classList.add("viewing");
    document.addEventListener("keydown", onKey);
    overlay.addEventListener("click", function (e) { if (e.target === stage && kind === "pdf") close(); });

    if (kind === "pdf") {
      var frame = el("iframe", "vpdf");
      frame.src = url + "#view=FitH";
      frame.title = name;
      stage.appendChild(frame);
    } else {
      img = el("img", "vimg");
      img.alt = name;
      img.draggable = false;
      img.addEventListener("load", fitToStage);
      img.src = url;
      stage.appendChild(img);

      stage.addEventListener("wheel", function (e) {
        e.preventDefault();
        var r = stage.getBoundingClientRect();
        zoomTo(scale * (e.deltaY < 0 ? 1.15 : 1 / 1.15), e.clientX - r.left, e.clientY - r.top);
      }, { passive: false });
      stage.addEventListener("pointerdown", function (e) {
        drag = { px: e.clientX, py: e.clientY, x: x, y: y };
        stage.setPointerCapture(e.pointerId);
        stage.classList.add("dragging");
      });
      stage.addEventListener("pointermove", function (e) {
        if (!drag) return;
        x = drag.x + (e.clientX - drag.px);
        y = drag.y + (e.clientY - drag.py);
        apply();
      });
      ["pointerup", "pointercancel"].forEach(function (type) {
        stage.addEventListener(type, function () { drag = null; stage.classList.remove("dragging"); });
      });
      stage.addEventListener("dblclick", function (e) {
        var r = stage.getBoundingClientRect();
        if (scale > fit * 1.05) fitToStage();
        else zoomTo(2, e.clientX - r.left, e.clientY - r.top);
      });
      window.addEventListener("resize", function onResize() {
        if (!img) return window.removeEventListener("resize", onResize);
        fitToStage();
      });
    }
    closeBtn.focus();
  }

  document.addEventListener("click", function (e) {
    var trigger = e.target.closest && e.target.closest("[data-view]");
    if (!trigger) return;
    // Ctrl/Cmd/Shift/middle click on a link keeps the browser's default (open the page).
    if (trigger.tagName === "A" && (e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0)) return;
    e.preventDefault();
    open(trigger.dataset.view, trigger.dataset.kind, trigger.dataset.name || "Invoice");
  });
})();
