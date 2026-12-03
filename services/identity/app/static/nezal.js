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
  var pushKey = holder.dataset.pushKey;
  function keyBytes(b64) {
    var s = atob((b64 + "===".slice((b64.length + 3) % 4)).replace(/-/g, "+").replace(/_/g, "/"));
    var out = new Uint8Array(s.length);
    for (var i = 0; i < s.length; i++) out[i] = s.charCodeAt(i);
    return out;
  }
  // Reminders on this device even when Nezal is closed (Web Push), when the platform has its keys.
  function subscribe() {
    if (!pushKey || !("serviceWorker" in navigator) || !("PushManager" in window)) return Promise.resolve(false);
    return navigator.serviceWorker.register("/sw.js").then(function (reg) {
      return reg.pushManager.getSubscription().then(function (sub) {
        return sub || reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(pushKey) });
      });
    }).then(function (sub) {
      return fetch("/calendar/push", { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf() },
        body: JSON.stringify(sub.toJSON()) }).then(function (r) { return r.ok; });
    }).catch(function () { return false; });
  }
  if (allow && "Notification" in window) {
    if (Notification.permission === "default") {
      allow.hidden = false;
      allow.addEventListener("click", function () {
        Notification.requestPermission().then(function (p) { allow.hidden = true; if (p === "granted") subscribe(); });
      });
    } else if (Notification.permission === "granted") {
      subscribe();  // keep this device's subscription up to date
    }
  }
  function csrf() { return holder.dataset.csrf || ""; }  // the cookie itself is hidden from scripts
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

// The account site works as an app: reminders, and the list of applications opening without internet.
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(function () {});

// Light or dark: the person's choice for every Nezal application (kept on their account; see /theme).
(function () {
  var root = document.documentElement;
  var btn = document.querySelector("[data-theme-toggle]");
  function show(theme) {
    root.setAttribute("data-theme", theme);
    if (btn) btn.textContent = theme === "dark" ? btn.dataset.light : btn.dataset.dark;
  }
  fetch("/theme", { credentials: "same-origin" }).then(function (r) { return r.ok ? r.json() : null; })
    .then(function (d) { if (d && d.theme) show(d.theme); }).catch(function () {});
  if (btn) btn.addEventListener("click", function () {
    var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
    show(next);
    fetch("/theme", { method: "PUT", credentials: "same-origin", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ theme: next }) }).catch(function () {});
  });
})();
