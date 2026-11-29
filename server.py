#!/usr/bin/env python3
"""
LibreCorsa Phone Game Controller Server
======================================
Serves controller.html over HTTPS and receives telemetry/inputs via WebSocket (/ws).
Broadcasts gamepad state to the Chrome Extension at ws://127.0.0.1:8765/pad.
Serves the test page at http://127.0.0.1:8765/test.
Optionally falls back to keyboard presses via pynput if --keyboard is enabled.
"""

import argparse
import asyncio
import datetime
import ipaddress
import json
import logging
import os
import re
import socket
import ssl
import subprocess
import sys
from pathlib import Path

# Auto-detect workspace virtual environment if current Python lacks aiohttp
try:
    import aiohttp
except ModuleNotFoundError:
    script_dir = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(script_dir, "..", ".venv", "bin", "python"),
        os.path.join(script_dir, ".venv", "bin", "python"),
        os.path.join(script_dir, "..", ".venv", "Scripts", "python.exe"),
        os.path.join(script_dir, ".venv", "Scripts", "python.exe"),
    ]
    for cand in candidates:
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            if not os.environ.get("_VENV_REEXEC"):
                env = os.environ.copy()
                env["_VENV_REEXEC"] = "1"
                os.execve(cand, [cand] + sys.argv, env)

    print("\n" + "=" * 60)
    print("❌ ERROR: Missing required dependencies (aiohttp).")
    print("Please activate your virtual environment before running:")
    print("   source ../.venv/bin/activate")
    print("   python server.py")
    print("Or install requirements:")
    print("   pip install -r requirements.txt")
    print("=" * 60 + "\n")
    sys.exit(1)

from aiohttp import web, WSMsgType
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
import qrcode

# ==============================================================================
# BUTTON MAPPINGS & CONFIGURATION
# ==============================================================================
STEER_SIGN = -1  # set to 1 if steering is backwards, -1 to reverse it

# Standard Gamepad button indices (W3C Gamepad API layout):
# 0: A, 1: B, 2: X, 3: Y, 4: LB, 5: RB, 6: LT (brake), 7: RT (throttle),
# 8: Back, 9: Start, 10: L3 (LS), 11: R3 (RS), 12: DpadUp, 13: DpadDown, 14: DpadLeft, 15: DpadRight.
BUTTON_INDEX_MAP = {
    # Standard lowercase / camelCase names
    "a": 0,
    "b": 1,
    "x": 2,
    "y": 3,
    "shiftdown": 4,
    "shiftup": 5,
    "back": 8,
    "start": 9,
    "l3": 10,
    "r3": 11,
    "dpadup": 12,
    "dpaddown": 13,
    "dpadleft": 14,
    "dpadright": 15,
    # Uppercase aliases
    "lb": 4,
    "rb": 5,
    "select": 8,
    "view": 8,
    "ls": 10,
    "rs": 11,
    "up": 12,
    "down": 13,
    "left": 14,
    "right": 15,
}

# Keyboard Fallback Mapping (active only when --keyboard flag is passed)
KEY_MAP = {
    "STEER_LEFT": "a",       # Steered left  (s < -0.15)
    "STEER_RIGHT": "d",      # Steered right (s > 0.15)
    "THROTTLE": "w",         # Throttle      (t > 0.10)
    "BRAKE": "s",            # Brake/Reverse (b > 0.10)
    "LB": "q",               # Downshift (Left Bumper)
    "RB": "e",               # Upshift   (Right Bumper)
    "A": "enter",            # Confirm / Select
    "B": "escape",           # Cancel / Back
    "X": "x",                # Action X (placeholder)
    "Y": "y",                # Action Y (placeholder)
    "BACK": "backspace",     # Back / View (placeholder)
    "START": "space",        # Pause / Menu
    "L3": "c",               # Left Stick Click (placeholder)
    "R3": "v",               # Right Stick Click (placeholder)
    "UP": "up",              # D-Pad Up
    "DOWN": "down",          # D-Pad Down
    "LEFT": "left",          # D-Pad Left
    "RIGHT": "right",        # D-Pad Right
}

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("GameController")

# Optional vgamepad support on Windows
HAS_VGAMEPAD = False
try:
    import vgamepad as vg
    _test = vg.VX360Gamepad()
    _test.reset()
    del _test
    HAS_VGAMEPAD = True
except Exception:
    HAS_VGAMEPAD = False


class VirtualXboxController:
    """Windows Xbox 360 virtual gamepad using vgamepad and ViGEmBus."""
    def __init__(self):
        self.gamepad = vg.VX360Gamepad()
        self.btn_map = {
            "A": vg.XUSB_BUTTON.XUSB_GAMEPAD_A,
            "B": vg.XUSB_BUTTON.XUSB_GAMEPAD_B,
            "X": vg.XUSB_BUTTON.XUSB_GAMEPAD_X,
            "Y": vg.XUSB_BUTTON.XUSB_GAMEPAD_Y,
            "BACK": vg.XUSB_BUTTON.XUSB_GAMEPAD_BACK,
            "SELECT": vg.XUSB_BUTTON.XUSB_GAMEPAD_BACK,
            "START": vg.XUSB_BUTTON.XUSB_GAMEPAD_START,
            "L3": vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_THUMB,
            "R3": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_THUMB,
            "LS": vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_THUMB,
            "RS": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_THUMB,
            "UP": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_UP,
            "DOWN": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_DOWN,
            "LEFT": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_LEFT,
            "RIGHT": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_RIGHT,
            "LB": vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_SHOULDER,
            "RB": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_SHOULDER,
            "SHIFTDOWN": vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_SHOULDER,
            "SHIFTUP": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_SHOULDER,
            "DPADUP": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_UP,
            "DPADDOWN": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_DOWN,
            "DPADLEFT": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_LEFT,
            "DPADRIGHT": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_RIGHT,
        }
        self.held_buttons = set()
        logger.info("Output mode: Virtual Xbox 360 Gamepad (vgamepad)")

    def update(self, s: float, t: float, b: float, held_buttons: list):
        self.gamepad.left_joystick_float(x_value_float=s, y_value_float=0.0)
        self.gamepad.right_trigger_float(value_float=t)
        self.gamepad.left_trigger_float(value_float=b)

        current_set = {str(x).upper() for x in held_buttons}
        for btn in current_set - self.held_buttons:
            vg_code = self.btn_map.get(btn)
            if vg_code:
                self.gamepad.press_button(button=vg_code)

        for btn in self.held_buttons - current_set:
            vg_code = self.btn_map.get(btn)
            if vg_code:
                self.gamepad.release_button(button=vg_code)

        self.held_buttons = current_set
        self.gamepad.update()

    def reset(self):
        self.gamepad.reset()
        self.gamepad.update()
        self.held_buttons.clear()


class KeyboardFallbackController:
    """Keyboard simulation using pynput (active only when --keyboard is set)."""
    def __init__(self, key_map: dict):
        from pynput.keyboard import Controller as KeyboardController, Key
        self.Key = Key
        self.key_map = key_map
        self.keyboard = KeyboardController()
        self.currently_pressed = set()
        logger.info("Keyboard fallback output mode ENABLED (--keyboard)")

    def _resolve_key(self, key_name: str):
        mapping = self.key_map.get(key_name)
        if not mapping:
            return None
        if isinstance(mapping, self.Key):
            return mapping
        if isinstance(mapping, str):
            specials = {
                "enter": self.Key.enter,
                "return": self.Key.enter,
                "space": self.Key.space,
                "esc": self.Key.esc,
                "escape": self.Key.esc,
                "up": self.Key.up,
                "down": self.Key.down,
                "left": self.Key.left,
                "right": self.Key.right,
                "shift": self.Key.shift,
                "ctrl": self.Key.ctrl,
                "alt": self.Key.alt,
                "tab": self.Key.tab,
                "backspace": self.Key.backspace,
            }
            return specials.get(mapping.lower(), mapping.lower())
        return mapping

    def update(self, s: float, t: float, b: float, held_buttons: list):
        desired_actions = set()

        if s < -0.15:
            desired_actions.add("STEER_LEFT")
        elif s > 0.15:
            desired_actions.add("STEER_RIGHT")

        if t > 0.10:
            desired_actions.add("THROTTLE")

        if b > 0.10:
            desired_actions.add("BRAKE")

        # Normalize button names for key map
        name_alias = {
            "shiftdown": "LB", "shiftup": "RB",
            "dpadup": "UP", "dpaddown": "DOWN",
            "dpadleft": "LEFT", "dpadright": "RIGHT",
            "a": "A", "b": "B", "start": "START",
            "x": "X", "y": "Y", "back": "BACK",
            "l3": "L3", "r3": "R3",
            "ls": "L3", "rs": "R3", "select": "BACK", "view": "BACK",
        }
        for btn in held_buttons:
            raw = str(btn).lower()
            mapped = name_alias.get(raw, str(btn).upper())
            if mapped in self.key_map:
                desired_actions.add(mapped)

        for action in desired_actions - self.currently_pressed:
            k = self._resolve_key(action)
            if k is not None:
                try:
                    self.keyboard.press(k)
                except Exception as e:
                    logger.debug(f"Error pressing {action} ({k}): {e}")

        for action in self.currently_pressed - desired_actions:
            k = self._resolve_key(action)
            if k is not None:
                try:
                    self.keyboard.release(k)
                except Exception as e:
                    logger.debug(f"Error releasing {action} ({k}): {e}")

        self.currently_pressed = desired_actions

    def reset(self):
        for action in list(self.currently_pressed):
            k = self._resolve_key(action)
            if k is not None:
                try:
                    self.keyboard.release(k)
                except Exception:
                    pass
        self.currently_pressed.clear()


# ==============================================================================
# GAMEPAD BROADCASTER (For Chrome Extension at ws://127.0.0.1:8765/pad)
# ==============================================================================
class GamepadBroadcaster:
    """
    Broadcasts gamepad telemetry over WebSocket to Chrome Extension and test page.
    Endpoint: ws://127.0.0.1:8765/pad
    Payload: {"connected": bool, "axes": [lx, 0, 0, 0], "buttons": [17 numbers 0..1]}
    """
    def __init__(self):
        self.clients = set()
        self.phone_connected = False
        self.axes = [0.0, 0.0, 0.0, 0.0]
        self.buttons = [0.0] * 17
        self.raw_s = 0.0

    def add_client(self, ws: web.WebSocketResponse):
        self.clients.add(ws)
        # Immediately send current state to newly connected client
        asyncio.create_task(self._send_to_client(ws, self.get_payload()))

    def remove_client(self, ws: web.WebSocketResponse):
        self.clients.discard(ws)

    def get_payload(self) -> dict:
        return {
            "connected": self.phone_connected,
            "axes": [round(float(a), 4) for a in self.axes],
            "buttons": [round(float(b), 4) for b in self.buttons],
            "raw_s": round(float(self.raw_s), 4),
            "steer": round(float(self.axes[0]), 4),
            "steer_sign": STEER_SIGN,
        }

    async def _send_to_client(self, ws: web.WebSocketResponse, payload: dict):
        if not ws.closed:
            try:
                await ws.send_str(json.dumps(payload))
            except Exception:
                self.clients.discard(ws)

    async def broadcast(self):
        if not self.clients:
            return
        payload = self.get_payload()
        msg = json.dumps(payload)
        closed = []
        for ws in list(self.clients):
            if ws.closed:
                closed.append(ws)
            else:
                try:
                    await ws.send_str(msg)
                except Exception:
                    closed.append(ws)
        for ws in closed:
            self.clients.discard(ws)

    def set_phone_connected(self, connected: bool):
        self.phone_connected = connected
        if not connected:
            self.axes = [0.0, 0.0, 0.0, 0.0]
            self.buttons = [0.0] * 17
            self.raw_s = 0.0
        asyncio.create_task(self.broadcast())

    def update_input(self, s: float, t: float, b: float, held_buttons: list, raw_s: float = None):
        self.phone_connected = True
        self.axes = [s, 0.0, 0.0, 0.0]
        self.raw_s = s if raw_s is None else raw_s

        btn_arr = [0.0] * 17
        btn_arr[6] = b   # LT (Brake)
        btn_arr[7] = t   # RT (Throttle)

        for btn in held_buttons:
            idx = BUTTON_INDEX_MAP.get(str(btn).lower())
            if idx is not None:
                btn_arr[idx] = 1.0

        self.buttons = btn_arr
        asyncio.create_task(self.broadcast())

    async def heartbeat_loop(self):
        """1 s heartbeat as requested."""
        while True:
            await asyncio.sleep(1.0)
            if self.clients:
                await self.broadcast()


# ==============================================================================
# NETWORK & SSL HELPERS
# ==============================================================================
def get_lan_ip() -> str:
    """Discover the local LAN IP address accessible by other devices on Wi-Fi."""
    env_ip = os.environ.get("SERVER_IP")
    if env_ip:
        return env_ip

    # 1. Try UDP connect trick (doesn't send data)
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass

    # 2. Try inspecting ifconfig output
    try:
        out = subprocess.check_output(["ifconfig"], text=True)
        ips = re.findall(r"inet\s+(\d+\.\d+\.\d+\.\d+)", out)
        for ip in ips:
            if not ip.startswith("127."):
                return ip
    except Exception:
        pass

    # 3. Hostname lookup
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass

    return "127.0.0.1"


def get_or_create_ssl_context(ip_str: str, cert_dir: Path) -> ssl.SSLContext:
    """Generate or load cached certificate with LAN IP in SAN for phone motion access."""
    cert_dir.mkdir(parents=True, exist_ok=True)
    clean_ip = ip_str.replace(":", "_")
    cert_path = cert_dir / f"cert_{clean_ip}.pem"
    key_path = cert_dir / f"key_{clean_ip}.pem"

    if not (cert_path.exists() and key_path.exists()):
        logger.info(f"Generating new self-signed certificate for SAN IP: {ip_str}")
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

        subject = issuer = x509.Name([
            x509.NameAttribute(NameOID.COMMON_NAME, ip_str),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "LibreCorsa Controller"),
        ])

        san_entries = []
        try:
            san_entries.append(x509.IPAddress(ipaddress.ip_address(ip_str)))
        except ValueError:
            san_entries.append(x509.DNSName(ip_str))

        if ip_str != "127.0.0.1":
            san_entries.append(x509.IPAddress(ipaddress.ip_address("127.0.0.1")))
            san_entries.append(x509.DNSName("localhost"))

        now = datetime.datetime.now(datetime.timezone.utc)
        cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(issuer)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=730))
            .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
            .sign(key, hashes.SHA256())
        )

        with open(key_path, "wb") as f:
            f.write(
                key.private_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PrivateFormat.TraditionalOpenSSL,
                    encryption_algorithm=serialization.NoEncryption(),
                )
            )

        with open(cert_path, "wb") as f:
            f.write(cert.public_bytes(serialization.Encoding.PEM))
    else:
        logger.info(f"Loaded existing cached certificate from {cert_path}")

    ssl_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ssl_ctx.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))
    return ssl_ctx


def print_server_banner(phone_url: str, local_pad_url: str, test_page_url: str):
    """Print connection URLs and terminal QR code."""
    print("\n" + "=" * 66)
    print(" 🏎️  LIBRECORSA PHONE GAME CONTROLLER SERVER")
    print("=" * 66)
    print(f"\n 1. PHONE CONNECTION (Connect phone to same Wi-Fi):")
    print(f"    >>>  {phone_url}  <<<\n")
    print("    Scan this QR Code with your phone's camera:\n")
    try:
        qr = qrcode.QRCode(border=1)
        qr.add_data(phone_url)
        qr.make(fit=True)
        qr.print_ascii(invert=True)
    except Exception as e:
        logger.warning(f"Could not render ASCII QR code: {e}")

    print("\n" + "-" * 66)
    print(f" 2. CHROME EXTENSION WEBSOCKET (Bound to loopback only):")
    print(f"    >>>  {local_pad_url}  <<<")
    print(f"\n 3. EXTENSION / GAMEPAD TEST PAGE:")
    print(f"    >>>  {test_page_url}  <<<")
    print("=" * 66 + "\n")


# ==============================================================================
# INPUT VALIDATION
# ==============================================================================
def validate_and_clamp_payload(data: dict) -> tuple[float, float, float, list[str]]:
    """Validate and clamp incoming steering, throttle, brake, and button inputs."""
    try:
        s = float(data.get("s", 0.0))
        s = max(-1.0, min(1.0, s))
    except (ValueError, TypeError):
        s = 0.0

    try:
        t = float(data.get("t", 0.0))
        t = max(0.0, min(1.0, t))
    except (ValueError, TypeError):
        t = 0.0

    try:
        b = float(data.get("b", 0.0))
        b = max(0.0, min(1.0, b))
    except (ValueError, TypeError):
        b = 0.0

    raw_k = data.get("k", [])
    if isinstance(raw_k, list):
        k = [str(btn) for btn in raw_k if str(btn).lower() in BUTTON_INDEX_MAP]
    else:
        k = []

    return s, t, b, k


# ==============================================================================
# MAIN APPLICATION & HANDLERS
# ==============================================================================
async def handle_phone_index(request: web.Request) -> web.Response:
    html_path = Path(__file__).parent / "controller.html"
    if not html_path.exists():
        return web.Response(text="controller.html not found.", status=404)
    return web.FileResponse(html_path)


async def handle_test_page(request: web.Request) -> web.Response:
    test_path = Path(__file__).parent / "test.html"
    if not test_path.exists():
        return web.Response(text="test.html not found.", status=404)
    return web.FileResponse(test_path)


async def main_async():
    parser = argparse.ArgumentParser(description="LibreCorsa Phone Game Controller Server")
    parser.add_argument("--host", default=None, help="Host IP for phone server (defaults to LAN IP)")
    parser.add_argument("--port", type=int, default=8443, help="Port for phone HTTPS server (default: 8443)")
    parser.add_argument("--local-port", type=int, default=8765, help="Port for local extension/test server (default: 8765)")
    parser.add_argument("--keyboard", action="store_true", help="Enable keyboard emulation fallback via pynput")
    parser.add_argument("--no-ssl", action="store_true", help="Run phone server without SSL (testing only)")
    parser.add_argument("--cert-dir", default="certs", help="Directory to cache generated SSL certificates")
    args = parser.parse_args()

    lan_ip = args.host or get_lan_ip()
    phone_port = args.port
    local_port = args.local_port
    cert_dir = Path(__file__).parent / args.cert_dir

    # Output controllers: GamepadBroadcaster is default output mode
    broadcaster = GamepadBroadcaster()
    asyncio.create_task(broadcaster.heartbeat_loop())

    keyboard_controller = None
    if args.keyboard:
        keyboard_controller = KeyboardFallbackController(KEY_MAP)
    else:
        logger.info("Default output mode active: Chrome Extension WebSocket broadcast at ws://127.0.0.1:8765/pad")

    vgamepad_controller = None
    if HAS_VGAMEPAD:
        try:
            vgamepad_controller = VirtualXboxController()
        except Exception as e:
            logger.warning(f"Could not initialize vgamepad: {e}")

    # Phone WebSocket Handler
    async def handle_phone_ws(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=25.0)
        await ws.prepare(request)
        remote_ip = request.remote
        logger.info(f"📱 Phone connected from {remote_ip}")

        broadcaster.set_phone_connected(True)
        if keyboard_controller:
            keyboard_controller.reset()
        if vgamepad_controller:
            vgamepad_controller.reset()

        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    try:
                        data = json.loads(msg.data)
                    except json.JSONDecodeError:
                        continue

                    if isinstance(data, dict) and "ping" in data:
                        await ws.send_json({"ping": data["ping"]})
                        continue

                    if data.get("type") == "ping":
                        await ws.send_json({"type": "pong"})
                        continue

                    s, t, b, k = validate_and_clamp_payload(data)
                    raw_s = s
                    s = s * STEER_SIGN
                    if s == 0:
                        s = 0.0

                    # Update broadcaster (default output mode for Chrome Extension)
                    broadcaster.update_input(s, t, b, k, raw_s=raw_s)

                    if keyboard_controller:
                        keyboard_controller.update(s, t, b, k)

                    if vgamepad_controller:
                        vgamepad_controller.update(s, t, b, k)

                elif msg.type == WSMsgType.ERROR:
                    logger.warning(f"Phone WebSocket error: {ws.exception()}")
                    break

        except asyncio.CancelledError:
            pass
        finally:
            logger.info(f"📱 Phone disconnected ({remote_ip}). Resetting controller to neutral.")
            broadcaster.set_phone_connected(False)
            if keyboard_controller:
                keyboard_controller.reset()
            if vgamepad_controller:
                vgamepad_controller.reset()

        return ws

    # Local WebSocket Handler (ws://127.0.0.1:8765/pad)
    async def handle_pad_ws(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=10.0)
        await ws.prepare(request)
        logger.info(f"🔌 Extension / Test client connected to /pad from {request.remote}")
        broadcaster.add_client(ws)

        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    if msg.data == "ping":
                        await ws.send_str("pong")
                elif msg.type == WSMsgType.ERROR:
                    break
        except asyncio.CancelledError:
            pass
        finally:
            logger.info("🔌 Extension / Test client disconnected from /pad")
            broadcaster.remove_client(ws)

        return ws

    # 1. Setup Phone Server App (HTTPS on 0.0.0.0:phone_port)
    phone_app = web.Application()
    phone_app.router.add_get("/", handle_phone_index)
    phone_app.router.add_get("/ws", handle_phone_ws)

    ssl_context = None
    protocol = "http"
    if not args.no_ssl:
        ssl_context = get_or_create_ssl_context(lan_ip, cert_dir)
        protocol = "https"

    phone_runner = web.AppRunner(phone_app)
    await phone_runner.setup()
    phone_site = web.TCPSite(phone_runner, host="0.0.0.0", port=phone_port, ssl_context=ssl_context)
    await phone_site.start()

    # 2. Setup Local Server App (Plain HTTP bound strictly to 127.0.0.1:local_port)
    local_app = web.Application()
    local_app.router.add_get("/pad", handle_pad_ws)
    local_app.router.add_get("/test", handle_test_page)

    local_runner = web.AppRunner(local_app)
    await local_runner.setup()
    local_site = web.TCPSite(local_runner, host="127.0.0.1", port=local_port)
    await local_site.start()

    phone_url = f"{protocol}://{lan_ip}:{phone_port}/"
    local_pad_url = f"ws://127.0.0.1:{local_port}/pad"
    test_page_url = f"http://127.0.0.1:{local_port}/test"

    print_server_banner(phone_url, local_pad_url, test_page_url)

    # Keep running until interrupted
    try:
        while True:
            await asyncio.sleep(3600)
    except (asyncio.CancelledError, KeyboardInterrupt):
        pass
    finally:
        broadcaster.set_phone_connected(False)
        if keyboard_controller:
            keyboard_controller.reset()
        if vgamepad_controller:
            vgamepad_controller.reset()
        await phone_runner.cleanup()
        await local_runner.cleanup()


def main():
    try:
        asyncio.run(main_async())
    except KeyboardInterrupt:
        logger.info("Server stopped by user.")


if __name__ == "__main__":
    main()
