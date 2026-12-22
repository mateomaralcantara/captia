export const productionModules = {
  control: { label: "CAPTIA 6.0", file: "captia-prototipo.html", local: "/" },
  monseo: { label: "MonSEO", file: "monseo.html", local: "/monseo" },
  "recorder-pro": { label: "Cinema Recorder", file: "recorder-pro.html", local: "/recorder-pro" },
  "studio-pro": { label: "Supra Studio", file: "studio-pro.html", local: "/studio-pro" },
  "clipper-pro": { label: "Clipper PRO", file: "clipper-pro.html", local: "/clipper-pro" },
  "lab-pro": { label: "Video & Audio Lab", file: "lab-pro.html", local: "/lab-pro" },
  "publisher-pro": { label: "Publisher Harness", file: "publisher-pro.html", local: "/publisher-pro" },
  harness: { label: "Harness Central", file: "harness.html", local: "/harness" },
  wab: { label: "Wireless Audio Bridge", file: "wireless-audio-bridge/receive.html", local: "/wab" },
} as const;

export const wabAssets = new Set(["rtc.js", "receiver.js", "mobile.js", "cinema-mixer.js",
  "cinema-wab.js", "qr-control.js", "jsQR.js"]);
