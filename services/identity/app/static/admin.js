// Price plan form helpers. The form still works without this script; the server checks everything.
(function () {
  var model = document.getElementById("model");
  var box = document.querySelector(".price-rows");
  if (!model || !box) return;
  var rows = Array.prototype.slice.call(box.querySelectorAll("tbody tr"));

  function field(row, kind) { return row.querySelector('input[name^="' + kind + '_"]'); }

  // "From users" follows from the row above: 1 for the first row, then the previous "to" + 1.
  function fillFrom() {
    rows.forEach(function (row, i) {
      var from = field(row, "min");
      from.readOnly = true;
      if (i === 0) { from.value = "1"; return; }
      var prevTo = field(rows[i - 1], "max").value.trim();
      from.value = /^\d+$/.test(prevTo) ? String(parseInt(prevTo, 10) + 1) : "";
    });
  }

  // One price per business: only the first amount matters, so show only that.
  function showMode() {
    var single = model.value === "per_business";
    box.classList.toggle("single", single);
    box.querySelectorAll("[data-mode]").forEach(function (el) {
      el.hidden = el.getAttribute("data-mode") !== model.value;
    });
  }

  rows.forEach(function (row) { field(row, "max").addEventListener("input", fillFrom); });
  model.addEventListener("change", showMode);
  fillFrom();
  showMode();
})();
