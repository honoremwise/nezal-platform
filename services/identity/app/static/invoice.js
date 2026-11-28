// The print button on an invoice (Print, or Save as PDF in the print window).
document.querySelectorAll("[data-print]").forEach(function (b) {
  b.addEventListener("click", function () { window.print(); });
});
