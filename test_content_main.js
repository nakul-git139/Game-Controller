/**
 * Test script for content_main.js getGamepads override logic in Node.js
 */

const fs = require('fs');
const path = require('path');
const assert = require('assert');

// Setup mock DOM environment
const listeners = {};
const mockWindow = {
  addEventListener: (type, fn) => {
    if (!listeners[type]) listeners[type] = [];
    listeners[type].push(fn);
  },
  dispatchEvent: (event) => {
    if (listeners[event.type]) {
      listeners[event.type].forEach(fn => fn(event));
    }
  }
};

let realGamepadsList = [null, null, null, null];
const mockNavigator = {
  getGamepads: () => realGamepadsList
};

class MockEvent {
  constructor(type) {
    this.type = type;
  }
}

class MockGamepadEvent extends MockEvent {
  constructor(type, init) {
    super(type);
    if (!init || !init.gamepad) {
      throw new TypeError("Failed to construct 'GamepadEvent': member gamepad is required.");
    }
    this.gamepad = init.gamepad;
  }
}

// Global scope bindings for the script
global.window = mockWindow;
Object.defineProperty(globalThis, 'navigator', {
  value: mockNavigator,
  configurable: true,
  writable: true
});
global.Navigator = { prototype: mockNavigator };
global.Event = MockEvent;
global.GamepadEvent = MockGamepadEvent;
global.performance = { now: () => Date.now() };

// Load and evaluate content_main.js
const code = fs.readFileSync(path.join(__dirname, 'extension/content_main.js'), 'utf8');
eval(code);

async function runTests() {
  console.log("1. Testing initial getGamepads() before connection...");
  const initialPads = navigator.getGamepads();
  assert(Array.isArray(initialPads), "getGamepads should return an array");
  assert.strictEqual(initialPads.length, 4, "Array length should be at least 4");

  const pad0 = initialPads[0];
  assert(pad0, "Slot 0 should have the fake gamepad object");
  assert.strictEqual(pad0.id, "Xbox 360 Controller (STANDARD GAMEPAD Vendor: 045e Product: 028e)");
  assert.strictEqual(pad0.index, 0);
  assert.strictEqual(pad0.mapping, "standard");
  assert.strictEqual(pad0.connected, false, "Initial connected should be false");
  assert.strictEqual(pad0.axes.length, 4);
  assert.strictEqual(pad0.buttons.length, 17);
  assert(pad0.vibrationActuator, "vibrationActuator must exist");
  const vibeRes = await pad0.vibrationActuator.playEffect();
  assert.strictEqual(vibeRes, "complete", "vibrationActuator playEffect should resolve to 'complete'");
  console.log("   Initial getGamepads structure verified: OK");

  console.log("\n2. Testing connection and telemetry dispatch...");
  let connectedFired = false;
  let receivedPad = null;
  window.addEventListener("gamepadconnected", (e) => {
    connectedFired = true;
    receivedPad = e.gamepad;
  });

  const buttonsArr = new Array(17).fill(0.0);
  buttonsArr[0] = 1.0;   // A
  buttonsArr[5] = 1.0;   // RB (shiftUp)
  buttonsArr[6] = 0.45;  // LT (brake)
  buttonsArr[7] = 0.90;  // RT (throttle)

  // Dispatch message from content_bridge
  const testMessage = {
    source: window,
    data: {
      type: "LIBRECORSA_PAD_STATE",
      data: {
        connected: true,
        axes: [-0.75, 0.0, 0.0, 0.0],
        buttons: buttonsArr
      }
    }
  };
  listeners["message"].forEach(fn => fn(testMessage));

  assert(connectedFired, "gamepadconnected event should have been dispatched on window");
  assert(receivedPad, "gamepadconnected event should contain gamepad property");
  console.log("   gamepadconnected event dispatched properly: OK");

  console.log("\n3. Testing updated getGamepads() values...");
  const livePads = navigator.getGamepads();
  const livePad = livePads[0];
  assert.strictEqual(livePad.connected, true);
  assert.strictEqual(livePad.axes[0], -0.75, "Steering axis should be -0.75");
  assert.strictEqual(livePad.buttons[0].pressed, true, "Button A should be pressed (1.0 > 0.5)");
  assert.strictEqual(livePad.buttons[0].value, 1.0);
  assert.strictEqual(livePad.buttons[5].pressed, true, "Button RB should be pressed");
  assert.strictEqual(livePad.buttons[6].value, 0.45, "Brake should be 0.45");
  assert.strictEqual(livePad.buttons[6].pressed, false, "Brake 0.45 is not pressed (> 0.5)");
  assert.strictEqual(livePad.buttons[6].touched, true, "Brake 0.45 touched is true (> 0.0)");
  assert.strictEqual(livePad.buttons[7].value, 0.90, "Throttle should be 0.90");
  assert.strictEqual(livePad.buttons[7].pressed, true, "Throttle 0.90 is pressed (> 0.5)");
  console.log("   Live axes and buttons values verified: OK");

  console.log("\n4. Testing disconnection event...");
  let disconnFired = false;
  window.addEventListener("gamepaddisconnected", (e) => {
    disconnFired = true;
  });

  const disconnMessage = {
    source: window,
    data: {
      type: "LIBRECORSA_PAD_STATE",
      data: {
        connected: false,
        axes: [0, 0, 0, 0],
        buttons: new Array(17).fill(0)
      }
    }
  };
  listeners["message"].forEach(fn => fn(disconnMessage));

  assert(disconnFired, "gamepaddisconnected event should have been dispatched on window");
  const postDisconnPads = navigator.getGamepads();
  assert.strictEqual(postDisconnPads[0].connected, false);
  console.log("   gamepaddisconnected event dispatched properly: OK");

  console.log("\n5. Testing merging with real gamepads (first free slot)...");
  // Simulate an actual gamepad in slot 0
  const realPad = { id: "Real USB Wheel", index: 0, connected: true };
  realGamepadsList = [realPad, null, null, null];

  const mergedPads = navigator.getGamepads();
  assert.strictEqual(mergedPads[0].id, "Real USB Wheel", "Slot 0 should retain real gamepad");
  assert.strictEqual(mergedPads[1].id, "Xbox 360 Controller (STANDARD GAMEPAD Vendor: 045e Product: 028e)", "Slot 1 should take fake gamepad");
  assert.strictEqual(mergedPads[1].index, 1, "Fake gamepad index should match free slot (1)");
  console.log("   Real gamepad merging into free slot verified: OK");

  console.log("\n ALL content_main.js tests passed successfully!");
}

runTests().catch(err => {
  console.error("Test failed:", err);
  process.exit(1);
});
