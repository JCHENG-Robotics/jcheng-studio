if (typeof crypto.randomUUID !== "function") {
  Object.defineProperty(crypto, "randomUUID", {
    value() {
      const bytes = crypto.getRandomValues(new Uint8Array(16));
      bytes[6] = (bytes[6] & 0x0f) | 0x40;
      bytes[8] = (bytes[8] & 0x3f) | 0x80;
      const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
      return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16),
        hex.slice(16, 20), hex.slice(20)].join("-");
    },
  });
}

// Both LAN interfaces serve the same Studio shell. Loopback entry points
// redirect before serving any HTML, preserving device and task fragments.
document.documentElement.dataset.studioSharedReview = "1";
document.documentElement.dataset.studioIntegrated = "1";
if (!window.location.hash) {
  window.history.replaceState(window.history.state, "", "/#/data-review?view=home");
}
