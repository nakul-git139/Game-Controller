/**
 * LibreCorsa Virtual Gamepad - MAIN World Content Script
 * Overrides navigator.getGamepads at document_start and injects the virtual Xbox 360 controller.
 */

(function () {
  let isConnected = false;
  let axes = [0.0, 0.0, 0.0, 0.0];
  let buttons = new Array(17).fill(0.0);
  let lastTimestamp = performance.now();

  function buildFakeGamepad(slotIndex) {
    return {
      id: "Xbox 360 Controller (STANDARD GAMEPAD Vendor: 045e Product: 028e)",
      index: slotIndex,
      mapping: "standard",
      connected: isConnected,
      timestamp: performance.now(),
      axes: [
        Number(axes[0]) || 0.0,
        Number(axes[1]) || 0.0,
        Number(axes[2]) || 0.0,
        Number(axes[3]) || 0.0
      ],
      buttons: Array.from({ length: 17 }, (_, i) => {
        const val = Number(buttons[i]) || 0.0;
        return {
          pressed: val > 0.5,
          touched: val > 0.0,
          value: val
        };
      }),
      vibrationActuator: {
        type: "dual-rumble",
        reset: () => Promise.resolve("complete"),
        playEffect: (type, params) => Promise.resolve("complete")
      }
    };
  }

  function dispatchPadEvent(type, padObj) {
    let evt;
    try {
      evt = new GamepadEvent(type, { gamepad: padObj });
    } catch (e) {
      evt = new Event(type);
      Object.defineProperty(evt, "gamepad", {
        value: padObj,
        enumerable: true,
        configurable: true
      });
    }
    window.dispatchEvent(evt);
  }

  // Listen for state dispatched from content_bridge.js
  window.addEventListener("message", (event) => {
    if (event.source !== window || !event.data || event.data.type !== "LIBRECORSA_PAD_STATE") {
      return;
    }

    const payload = event.data.data;
    if (!payload) return;

    const wasConnected = isConnected;
    isConnected = !!payload.connected;
    if (Array.isArray(payload.axes)) {
      axes = payload.axes;
    }
    if (Array.isArray(payload.buttons)) {
      buttons = payload.buttons;
    }
    lastTimestamp = performance.now();

    if (!wasConnected && isConnected) {
      dispatchPadEvent("gamepadconnected", buildFakeGamepad(0));
    } else if (wasConnected && !isConnected) {
      dispatchPadEvent("gamepaddisconnected", buildFakeGamepad(0));
    }
  });

  // Preserve original getGamepads
  const origGetGamepads = navigator.getGamepads ? navigator.getGamepads.bind(navigator) : () => [];

  function customGetGamepads() {
    let list = [];
    try {
      const real = origGetGamepads();
      if (real) {
        list = Array.from(real);
      }
    } catch (e) {
      list = [];
    }

    // Ensure at least 4 slots as in standard browser implementations
    while (list.length < 4) {
      list.push(null);
    }

    // Merge in any real gamepads, place fake pad into first free slot
    let freeSlot = list.findIndex((p) => !p);
    if (freeSlot === -1) freeSlot = 0;

    list[freeSlot] = buildFakeGamepad(freeSlot);
    return list;
  }

  try {
    Object.defineProperty(navigator, "getGamepads", {
      value: customGetGamepads,
      writable: true,
      configurable: true,
      enumerable: true
    });
  } catch (e) {
    navigator.getGamepads = customGetGamepads;
  }

  if (window.Navigator && Navigator.prototype) {
    try {
      Object.defineProperty(Navigator.prototype, "getGamepads", {
        value: customGetGamepads,
        writable: true,
        configurable: true,
        enumerable: true
      });
    } catch (e) {}
  }
})();
