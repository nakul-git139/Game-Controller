/**
 * LibreCorsa Virtual Gamepad - Background Service Worker
 * Connects to ws://127.0.0.1:8765/pad and forwards telemetry to content script ports.
 */

const WS_URL = "ws://127.0.0.1:8765/pad";
let socket = null;
let isConnected = false;
let reconnectTimer = null;

// Latest received state
let latestState = {
  connected: false,
  axes: [0, 0, 0, 0],
  buttons: new Array(17).fill(0)
};

// Connected content script bridge ports
const activePorts = new Set();

function connectWebSocket() {
  if (socket && (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)) {
    return;
  }

  try {
    socket = new WebSocket(WS_URL);
  } catch (err) {
    scheduleReconnect();
    return;
  }

  socket.onopen = () => {
    isConnected = true;
    console.log("[ServiceWorker] Connected to GameController /pad");
  };

  socket.onmessage = (event) => {
    try {
      const data = JSON.parse(event.data);
      latestState = data;
      forwardToPorts(data);
    } catch (e) {
      console.warn("[ServiceWorker] Failed to parse message:", e);
    }
  };

  socket.onclose = () => {
    isConnected = false;
    latestState.connected = false;
    // Broadcast disconnect state to tabs so gamepad resets immediately
    forwardToPorts(latestState);
    scheduleReconnect();
  };

  socket.onerror = (err) => {
    socket.close();
  };
}

function scheduleReconnect() {
  if (reconnectTimer) return;
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null;
    connectWebSocket();
  }, 1000);
}

function forwardToPorts(data) {
  for (const port of activePorts) {
    try {
      port.postMessage(data);
    } catch (err) {
      activePorts.delete(port);
    }
  }
}

// Handle long-lived connections from content_bridge.js
chrome.runtime.onConnect.addListener((port) => {
  if (port.name === "librecorsa-pad-port") {
    activePorts.add(port);
    // Send immediate state on tab connect
    try {
      port.postMessage(latestState);
    } catch (e) {}

    port.onDisconnect.addListener(() => {
      activePorts.delete(port);
    });
  }
});

// Handle status inquiries from popup.js
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg && msg.type === "GET_STATUS") {
    sendResponse({
      wsConnected: isConnected,
      phoneConnected: !!latestState.connected,
      state: latestState
    });
  }
  return true;
});

// Initialize WebSocket connection
connectWebSocket();
