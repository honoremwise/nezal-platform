// Show or hide a password field. The pages work without this script.
document.querySelectorAll("[data-toggle-password]").forEach(function (button) {
  button.addEventListener("click", function () {
    var input = document.getElementById(button.getAttribute("data-toggle-password"));
    var show = input.type === "password";
    input.type = show ? "text" : "password";
    button.setAttribute("aria-pressed", show ? "true" : "false");
  });
});

// Calendar form: the link field only for "a Google Meet, Zoom or Teams link"; filter the colleagues list.
(function () {
  var link = document.querySelector('[data-when-meeting="link"]');
  if (link) {
    var radios = document.querySelectorAll('input[name="meeting"]');
    var sync = function () {
      var chosen = document.querySelector('input[name="meeting"]:checked');
      var on = chosen && chosen.value === "link";
      link.hidden = !on;
      link.querySelector("input").required = on;
    };
    radios.forEach(function (r) { r.addEventListener("change", sync); });
    sync();
  }
  var filter = document.querySelector("[data-guest-filter]");
  if (filter) {
    filter.addEventListener("input", function () {
      var q = filter.value.trim().toLowerCase();
      document.querySelectorAll(".guest").forEach(function (g) { g.hidden = q && g.dataset.name.indexOf(q) < 0; });
    });
  }
})();

// Calendar reminders on the calendar pages: a browser pop-up (once allowed) and a note on the page, with Join.
(function () {
  var holder = document.querySelector("[data-reminders]");
  if (!holder) return;
  var shown = {};
  var allow = document.querySelector("[data-allow-popups]");
  if (allow && "Notification" in window && Notification.permission === "default") {
    allow.hidden = false;
    allow.addEventListener("click", function () { Notification.requestPermission().then(function () { allow.hidden = true; }); });
  }
  function csrf() { var m = document.cookie.match(/(?:^|; )nezal_csrf=([^;]+)/); return m ? decodeURIComponent(m[1]) : ""; }
  function seen(id) { fetch("/calendar/due/" + id + "/seen", { method: "POST", headers: { "X-CSRF-Token": csrf() } }); }
  function toast(r) {
    var box = document.createElement("div");
    box.className = "reminder-toast";
    box.setAttribute("role", "alert");
    var title = document.createElement("strong"); title.textContent = r.title;
    var when = document.createElement("span"); when.textContent = r.when;
    var soon = document.createElement("span"); soon.className = "soon";
    soon.textContent = r.started ? (holder.dataset.started || "Started")
      : (holder.dataset.startsIn || "Starts in {n} min").replace("{n}", r.minutes_to_start);
    if (r.meeting) when.textContent += " · " + r.meeting;
    box.appendChild(title); box.appendChild(when); box.appendChild(soon);
    var row = document.createElement("div"); row.className = "reminder-actions";
    if (r.join_url) { var j = document.createElement("a"); j.href = r.join_url; j.target = "_blank"; j.rel = "noopener"; j.className = "btn"; j.textContent = holder.dataset.join || "Join"; row.appendChild(j); }
    var close = document.createElement("button"); close.type = "button"; close.className = "btn secondary"; close.textContent = holder.dataset.ok || "OK";
    close.addEventListener("click", function () { seen(r.id); box.remove(); });
    row.appendChild(close); box.appendChild(row);
    document.body.appendChild(box);
  }
  function check() {
    fetch("/calendar/due").then(function (res) { return res.json(); }).then(function (data) {
      (data.due || []).forEach(function (r) {
        if (r.seen || shown[r.id]) return;
        shown[r.id] = true;
        toast(r);
        if ("Notification" in window && Notification.permission === "granted") {
          var n = new Notification(r.title, { body: r.when, tag: "nezal-" + r.id });
          n.onclick = function () { window.focus(); if (r.join_url) window.open(r.join_url, "_blank", "noopener"); };
        }
      });
    }).catch(function () {});
  }
  check();
  setInterval(function () { if (document.visibilityState === "visible") check(); }, 30000);
})();
