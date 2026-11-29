/**
 * LibreCorsa Virtual Gamepad - Isolated World Content Script
 * Bridges messages from background service worker to the MAIN world via window.postMessage.
 */

(function () {
  let port = null;
  let reconnectTimeout = null;

  function connectToBackground() {
    if (port) return;

    try {
      port = chrome.runtime.connect({ name: "librecorsa-pad-port" });
    } catch (e) {
      scheduleReconnect();
      return;
    }

    port.onMessage.addListener((data) => {
      window.postMessage(
        {
          type: "LIBRECORSA_PAD_STATE",
          data: data
        },
        "*"
      );
    });

    port.onDisconnect.addListener(() => {
      port = null;
      scheduleReconnect();
    });
  }

  function scheduleReconnect() {
    if (reconnectTimeout) return;
    reconnectTimeout = setTimeout(() => {
      reconnectTimeout = null;
      connectToBackground();
    }, 1000);
  }

  connectToBackground();
})();
