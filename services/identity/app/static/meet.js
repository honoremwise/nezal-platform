// Opens the event's room on Nezal's meeting server (Jitsi). The signed token lets in this guest, for this room only.
(function () {
  var box = document.getElementById("meeting");
  if (!box || typeof JitsiMeetExternalAPI !== "function") return;
  var d = box.dataset;
  var api = new JitsiMeetExternalAPI(d.domain, {
    roomName: d.room, jwt: d.jwt, parentNode: box, lang: d.lang,
    userInfo: { displayName: d.name, email: d.email },
    configOverwrite: { subject: d.subject, prejoinConfig: { enabled: true }, disableDeepLinking: true },
    interfaceConfigOverwrite: { SHOW_JITSI_WATERMARK: false }
  });
  api.addListener("readyToClose", function () { location.href = d.back; });
})();
