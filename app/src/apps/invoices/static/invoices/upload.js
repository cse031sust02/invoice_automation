// Upload page: choose or drop many files, remove any, then submit them all.
(function () {
  "use strict";
  var input = document.getElementById("files");
  var drop = document.getElementById("drop");
  var rows = document.getElementById("file-rows");
  var panel = document.getElementById("chosen");
  var go = document.getElementById("go");
  var chosen = [];

  function sizeText(bytes) {
    return bytes > 1048576 ? (bytes / 1048576).toFixed(1) + " MB" : Math.ceil(bytes / 1024) + " KB";
  }

  function sync() {
    var transfer = new DataTransfer();
    chosen.forEach(function (f) { transfer.items.add(f); });
    input.files = transfer.files;

    rows.innerHTML = "";
    var total = 0;
    chosen.forEach(function (file, i) {
      total += file.size;
      var tr = document.createElement("tr");
      var kind = file.name.split(".").pop().toUpperCase();
      tr.innerHTML = '<td><span class="chip muted"></span></td><td class="jp"></td>' +
        '<td class="num sub"></td><td class="num"><button type="button" class="linkbtn">Remove</button></td>';
      tr.children[0].firstChild.textContent = kind;
      tr.children[1].textContent = file.name;
      tr.children[2].textContent = sizeText(file.size);
      tr.querySelector("button").addEventListener("click", function () {
        chosen.splice(i, 1);
        sync();
      });
      rows.appendChild(tr);
    });
    panel.hidden = chosen.length === 0;
    document.getElementById("count-label").textContent =
      chosen.length + " file" + (chosen.length === 1 ? "" : "s") + " selected";
    document.getElementById("size-label").textContent = sizeText(total);
    go.disabled = chosen.length === 0;
    go.textContent = chosen.length ? "Upload and read " + chosen.length + " invoice" +
      (chosen.length === 1 ? "" : "s") : "Upload and read";
  }

  function add(files) {
    Array.prototype.forEach.call(files, function (f) {
      var dup = chosen.some(function (c) { return c.name === f.name && c.size === f.size; });
      if (!dup) chosen.push(f);
    });
    sync();
  }

  input.addEventListener("change", function () { add(input.files); });
  ["dragenter", "dragover"].forEach(function (type) {
    drop.addEventListener(type, function (e) { e.preventDefault(); drop.classList.add("over"); });
  });
  ["dragleave", "drop"].forEach(function (type) {
    drop.addEventListener(type, function (e) { e.preventDefault(); drop.classList.remove("over"); });
  });
  drop.addEventListener("drop", function (e) { add(e.dataTransfer.files); });
  document.getElementById("upload-form").addEventListener("submit", function () {
    go.disabled = true;
    go.textContent = "Uploading…";
  });
})();
