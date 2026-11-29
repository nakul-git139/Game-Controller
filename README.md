# LibreCorsa Phone Game Controller

Turn your smartphone into a wireless racing gamepad for [LibreCorsa](https://librecorsa.org/play) (or any browser racing sim / PC game).

Your phone connects over your local Wi-Fi, using its built-in tilt sensor (accelerometer/gyroscope) as a steering wheel and touch zones for analog throttle, brake, gears, and menu navigation.

On macOS (and other platforms without a virtual gamepad driver), the included **Chrome Extension** hooks `navigator.getGamepads()` directly in the browser so LibreCorsa detects a native **Xbox 360 Controller**. On Windows, `vgamepad` can also create an OS-level virtual gamepad, or keyboard simulation can be enabled via `--keyboard`.

---

## Architecture & How It Works

```
┌─────────────────────────────────┐
│     Smartphone (Safari/Chrome)   │
│  - Tilt Steering (devicemotion) │
│  - Analog Pedals & Gear Bumpers │
│  - D-Pad, A, B, Start Overlay   │
└────────────────┬────────────────┘
                 │  WSS (HTTPS ~60 Hz)
                 ▼
┌─────────────────────────────────────────────────────────┐
│                       PC Server                         │
│  - HTTPS Server (:8443) -> Serves phone controller.html │
│  - Local WS Server (127.0.0.1:8765/pad) -> Broadcasts   │
│    gamepad state at 60 Hz + 1s heartbeat                │
│  - Test Page (127.0.0.1:8765/test) -> Live diagnostics  │
└────────────────┬────────────────────────────────────────┘
                 │  WS (ws://127.0.0.1:8765/pad)
                 ▼
┌─────────────────────────────────────────────────────────┐
│               Chrome Extension (MV3)                    │
│  - background.js: Service worker maintaining WS link    │
│  - content_bridge.js: Isolated-world message bridge     │
│  - content_main.js: Overrides navigator.getGamepads()   │
│    in MAIN world, returns virtual Xbox 360 Controller   │
│    and fires gamepadconnected / gamepaddisconnected     │
└────────────────┬────────────────────────────────────────┘
                 │  Gamepad API
                 ▼
┌─────────────────────────────────────────────────────────┐
│         LibreCorsa Game Tab (librecorsa.org/play)       │
│  - Sees standard Xbox 360 gamepad in slot 0             │
│  - Steering on Axis 0, RT Throttle, LT Brake, RB/LB     │
└─────────────────────────────────────────────────────────┘
```

---

## 1. Installation & Server Setup

### Requirements
- Python 3.9+
- Chrome or Chromium-based browser (Brave, Edge, etc.)

### Activate Virtual Environment or Install Dependencies
```bash
# If using the workspace virtual environment:
source ../.venv/bin/activate

# Or install dependencies:
cd GameController
pip install -r requirements.txt
```

### Start the Server
```bash
python server.py
```

Optional CLI flags:
- `--port 8443`: Port for phone HTTPS server (default: `8443`).
- `--local-port 8765`: Port for extension `/pad` WebSocket and `/test` page (default: `8765`).
- `--keyboard`: Also enable keyboard emulation via `pynput`.
- `--host 192.168.x.x`: Manually specify your PC's LAN IP if needed.

When started, the terminal prints:
- **Phone URL** (`https://<LAN_IP>:8443/`) and an ASCII **QR code**.
- **Extension WebSocket** (`ws://127.0.0.1:8765/pad`).
- **Test Page** (`http://127.0.0.1:8765/test`).

---

## 2. Load the Chrome Extension

1. Open Chrome and navigate to `chrome://extensions/`.
2. Toggle on **Developer mode** in the top-right corner.
3. Click the **Load unpacked** button in the top-left corner.
4. Select the `GameController/extension` folder.
5. You will see **LibreCorsa Virtual Gamepad** added to your extensions.
6. (Optional) Pin the extension icon to your toolbar. Clicking it opens a popup showing real-time server and phone connection statuses.

---

## 3. Step-by-Step Test Checklist

### Step 1: Open the Test Page
In Chrome, navigate to:
```
http://127.0.0.1:8765/test
```
- Verify the header badge shows **`EXTENSION ACTIVE (HOOKED)`**.
- You will see the **Gamepad 0 Metadata**, **Axes**, and **Buttons** grid.
- Until a phone connects, the status will show `GAMEPAD DISCONNECTED (WAITING FOR PHONE)`.

### Step 2: Connect Your Phone
1. Connect your phone to the **same Wi-Fi network** as your PC.
2. Scan the terminal **QR Code** or browse to:
   ```
   https://<YOUR_PC_IP>:8443/
   ```
3. Accept the self-signed certificate warning:
   - **Safari (iOS)**: Tap *Show Details* → *visit this website* → *Visit Website*.
   - **Chrome (Android)**: Tap *Advanced* → *Proceed to [IP] (unsafe)*.
4. Tap **START ENGINE**:
   - Locks the phone in landscape mode.
   - Enters fullscreen and requests screen wake lock.
   - Requests motion sensor access on iOS.

### Step 3: Verify Live Inputs on the Test Page
Switch back to `http://127.0.0.1:8765/test`:
- The status tag will switch to **`GAMEPAD CONNECTED (PHONE ACTIVE)`**.
- **Tilt the phone left and right**: Observe **Axis 0: Steering (s)** smoothly moving from `-1.0` (full left) to `+1.0` (full right). *(Note: "Reverse steering direction" is enabled by default for first-time users).*
- **Press the Throttle pedal**: Observe **Button 7 (RT)** meter fill from `0%` to `100%`.
- **Press the Brake pedal**: Observe **Button 6 (LT)** meter fill from `0%` to `100%`.
- **Tap Upshift (RB)**: Observe **Button 5 (RB)** highlight and show `1.00`.
- **Tap Downshift (LB)**: Observe **Button 4 (LB)** highlight and show `1.00`.
- **Verify New Driving Buttons (Around the Steering Dial)**:
  - **Press X**: Observe **Button 2: X (x)** card turn bright cyan with value `1.00`.
  - **Press Y**: Observe **Button 3: Y (y)** card turn bright cyan with value `1.00`.
  - **Press Back**: Observe **Button 8: Back (back)** card turn bright cyan with value `1.00`.
  - **Press L3**: Observe **Button 10: L3 (l3)** card turn bright cyan with value `1.00`.
  - **Press R3**: Observe **Button 11: R3 (r3)** card turn bright cyan with value `1.00`.
- **Open Menu and press D-pad / A / B / Start**: Observe buttons 0 (A), 1 (B), 9 (Start), and 12-15 (D-pad) light up.
- **Disconnect phone (close tab)**: Verify test page receives disconnect event and resets all axes and buttons to neutral.

### Step 4: Play LibreCorsa
1. Open [https://librecorsa.org/play](https://librecorsa.org/play) in Chrome.
2. Navigate to **Settings > Device**.
3. Confirm that **Xbox 360 Controller (STANDARD GAMEPAD Vendor: 045e Product: 028e)** is detected and active.
4. Enter a practice session or race and drive using your phone!

---

## Button & Axis Mapping Reference

| Action | Phone Touch Zone | Gamepad API Mapping | Default Value Range | Keyboard Fallback (`--keyboard`) |
|---|---|---|---|---|
| **Steering** | Tilt phone left / right | `axes[0]` | `-1.0` (Left) to `+1.0` (Right) | `A` (Left) / `D` (Right) |
| **Throttle** | Right thumb vertical pedal | `buttons[7]` (RT) | `0.0` (Idle) to `1.0` (Full) | `W` |
| **Brake** | Left thumb vertical pedal | `buttons[6]` (LT) | `0.0` (Idle) to `1.0` (Full) | `S` |
| **Upshift** | Right upper bumper | `buttons[5]` (RB) | `0.0` / `1.0` | `E` |
| **Downshift** | Left upper bumper | `buttons[4]` (LB) | `0.0` / `1.0` | `Q` |
| **Button X** ⭐ | Center right flank → **X** | `buttons[2]` (X) | `0.0` / `1.0` | `X` |
| **Button Y** ⭐ | Center right flank → **Y** | `buttons[3]` (Y) | `0.0` / `1.0` | `Y` |
| **Back / View** ⭐| Center left flank → **BACK**| `buttons[8]` (Back) | `0.0` / `1.0` | `Backspace` |
| **L3 (Stick)** ⭐| Center left flank → **L3** | `buttons[10]` (L3) | `0.0` / `1.0` | `C` |
| **R3 (Stick)** ⭐| Center right flank → **R3**| `buttons[11]` (R3) | `0.0` / `1.0` | `V` |
| **Select / Confirm**| Menu overlay → A | `buttons[0]` (A) | `0.0` / `1.0` | `Enter` |
| **Back / Cancel** | Menu overlay → B | `buttons[1]` (B) | `0.0` / `1.0` | `Escape` |
| **Pause / Menu** | Menu overlay → START | `buttons[9]` (Start) | `0.0` / `1.0` | `Space` |
| **D-Pad Up** | Menu overlay → ▲ | `buttons[12]` (DpadUp) | `0.0` / `1.0` | `Up` |
| **D-Pad Down** | Menu overlay → ▼ | `buttons[13]` (DpadDown) | `0.0` / `1.0` | `Down` |
| **D-Pad Left** | Menu overlay → ◀ | `buttons[14]` (DpadLeft) | `0.0` / `1.0` | `Left` |
| **D-Pad Right** | Menu overlay → ▶ | `buttons[15]` (DpadRight) | `0.0` / `1.0` | `Right` |

---

## Testing & Verification Summary

### What Was Tested Automatically:
- **Server Button Mapping (`test_new_buttons.py`)**: Verified that each individual button name (`x`, `y`, `back`, `l3`, `r3`) maps to indices `2`, `3`, `8`, `10`, `11` in the `/pad` broadcast, that simultaneous combinations are broadcast accurately, and that button releases return to `0.0`.
- **Server `/pad` WebSocket Broadcaster (`test_server_pad.py`)**: Verified that phone connection triggers `connected: true`, all axes and buttons map according to standard layout, and phone disconnection broadcasts neutral values with `connected: false`.
- **Test Page Route (`/test`)**: Verified that `http://127.0.0.1:8765/test` responds with HTTP 200 and serves `test.html`.
- **Extension Content Script Logic (`test_content_main.js`)**: Tested in Node.js. Verified that `navigator.getGamepads()` returns the fake Xbox 360 Gamepad with standard mapping, updates axes and buttons dynamically, dispatches `gamepadconnected` and `gamepaddisconnected` events, and merges seamlessly with any real gamepads in free slots.

### What Requires Manual User Action:
- Loading the unpacked extension in your actual Chrome browser (`chrome://extensions`).
- Connecting your physical phone over your local Wi-Fi network and tilting it.
- Playing on [https://librecorsa.org/play](https://librecorsa.org/play) in Chrome.
