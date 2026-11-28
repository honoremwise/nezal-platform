// Forms shown as a pop-up (<dialog>): opened by a button, on load when editing or after an error, closed by
// Cancel, the x, Escape or a click outside. Without this script the form still shows and works.
(function () {
  document.querySelectorAll("dialog.modal").forEach(function (d) {
    if (typeof d.showModal !== "function") { d.setAttribute("open", ""); return; }
    if (d.hasAttribute("data-open")) d.showModal();
    d.addEventListener("click", function (e) { if (e.target === d) d.close(); });
    d.querySelectorAll("[data-close-dialog]").forEach(function (b) {
      b.addEventListener("click", function (e) { e.preventDefault(); d.close(); if (b.tagName === "A" && d.hasAttribute("data-open")) location.href = b.href; });
    });
  });
  document.querySelectorAll("[data-open-dialog]").forEach(function (b) {
    b.addEventListener("click", function () { var d = document.getElementById(b.getAttribute("data-open-dialog")); if (d) d.showModal(); });
  });
})();

// Price plan form helpers. The form still works without this script; the server checks everything.
(function () {
  var model = document.getElementById("model");
  var box = document.querySelector(".price-rows");
  if (!model || !box) return;
  var rows = Array.prototype.slice.call(box.querySelectorAll("tbody tr"));
  var currency = document.getElementById("currency");
  var period = document.getElementById("period");
  var calc = box.querySelector("[data-calc]");
  var calcUsers = document.getElementById("calc-users");
  var calcTotal = document.getElementById("calc-total");
  var calcBreakdown = document.getElementById("calc-breakdown");

  function field(row, kind) { return row.querySelector('input[name^="' + kind + '_"]'); }
  function num(input) { var v = input.value.trim(); return /^\d+$/.test(v) ? parseInt(v, 10) : null; }
  function money(n) { return n.toLocaleString("en-US") + " " + (currency.value.trim().toUpperCase() || "RWF"); }

  // "From users" follows from the row above: 1 for the first row, then the previous "to" + 1.
  function fillFrom() {
    rows.forEach(function (row, i) {
      var from = field(row, "min");
      from.readOnly = true;
      if (i === 0) { from.value = "1"; return; }
      var prevTo = num(field(rows[i - 1], "max"));
      from.value = prevTo === null ? "" : String(prevTo + 1);
    });
  }

  // The ranges as filled in so far: rows with a price, in order.
  function tiers() {
    var list = [];
    for (var i = 0; i < rows.length; i++) {
      var amount = num(field(rows[i], "amount"));
      var low = num(field(rows[i], "min"));
      if (amount === null || low === null) break;
      list.push({ min: low, max: num(field(rows[i], "max")), amount: amount, row: rows[i] });
      if (list[list.length - 1].max === null) break;  // open-ended: nothing after it counts
    }
    return list;
  }

  // Same rule as the server: one price per business, or each range's users at that range's price.
  function priceFor(users, list) {
    if (!list.length) return null;
    if (model.value === "per_business") return { total: list[0].amount, parts: [] };
    var total = 0, parts = [];
    for (var i = 0; i < list.length; i++) {
      var t = list[i];
      if (users < t.min) break;
      var top = t.max === null ? users : Math.min(users, t.max);
      var count = top - t.min + 1;
      total += count * t.amount;
      parts.push(count + " × " + t.amount.toLocaleString("en-US"));
    }
    return { total: total, parts: parts };
  }

  function update() {
    var list = tiers();
    var per = period.value === "year" ? "per year" : "per month";
    rows.forEach(function (row) { row.querySelector("[data-total]").textContent = ""; });
    list.forEach(function (t) {
      var cell = t.row.querySelector("[data-total]");
      cell.textContent = t.max === null ? "+ " + t.amount.toLocaleString("en-US") + " per extra user"
                                        : t.max + " users: " + money(priceFor(t.max, list).total);
    });
    var users = Math.max(parseInt(calcUsers.value, 10) || 0, 0);
    var result = users ? priceFor(users, list) : null;
    calc.hidden = !list.length;
    calcTotal.textContent = result ? money(result.total) + " " + per : "";
    calcBreakdown.textContent = result && result.parts.length > 1 ? result.parts.join(" + ") + " = " + result.total.toLocaleString("en-US") : "";
  }

  // One price per business: only the first amount matters, so show only that.
  function showMode() {
    box.classList.toggle("single", model.value === "per_business");
    box.querySelectorAll("[data-mode]").forEach(function (el) {
      el.hidden = el.getAttribute("data-mode") !== model.value;
    });
    update();
  }

  rows.forEach(function (row) {
    field(row, "max").addEventListener("input", function () { fillFrom(); update(); });
    field(row, "amount").addEventListener("input", update);
  });
  [calcUsers, currency].forEach(function (el) { el.addEventListener("input", update); });
  period.addEventListener("change", update);
  model.addEventListener("change", showMode);
  fillFrom();
  showMode();
})();

// Invoice design: move sections with ↑/↓ and redraw the preview as the form changes. Without this script the
// position numbers and the "Refresh preview" button do the same.
(function () {
  var form = document.getElementById("design-form");
  var frame = document.getElementById("invoice-preview");
  if (!form || !frame) return;
  document.documentElement.classList.add("js");
  var list = form.querySelector("[data-sections]");
  function renumber() {
    list.querySelectorAll("[data-section]").forEach(function (li, i) { li.querySelector(".pos").value = String(i + 1); });
  }
  var timer = null;
  function redraw() {
    clearTimeout(timer);
    timer = setTimeout(function () {
      var data = new FormData(form);
      data.delete("csrf");
      frame.src = "/admin/invoice-design/preview?" + new URLSearchParams(data).toString();
    }, 250);
  }
  list.addEventListener("click", function (e) {
    var b = e.target.closest("button");
    if (!b) return;
    var li = b.closest("[data-section]");
    if (b.hasAttribute("data-up") && li.previousElementSibling) list.insertBefore(li, li.previousElementSibling);
    if (b.hasAttribute("data-down") && li.nextElementSibling) list.insertBefore(li.nextElementSibling, li);
    renumber();
    redraw();
  });
  form.addEventListener("input", redraw);
  form.addEventListener("change", redraw);
})();
