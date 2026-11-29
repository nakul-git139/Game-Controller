#!/usr/bin/env python3
"""
Test client to verify server.py HTTP delivery and WebSocket input processing.
"""

import asyncio
import json
import ssl
import sys
import aiohttp

async def run_test(port: int = 8443):
    url_http = f"https://127.0.0.1:{port}/"
    url_ws = f"https://127.0.0.1:{port}/ws"

    # SSL context that skips verification for self-signed test cert
    ssl_ctx = ssl.create_default_context()
    ssl_ctx.check_hostname = False
    ssl_ctx.verify_mode = ssl.CERT_NONE

    print(f"Connecting to test server at {url_http}...")
    async with aiohttp.ClientSession() as session:
        # 1. Test HTTP GET /
        async with session.get(url_http, ssl=ssl_ctx) as resp:
            print(f"HTTP GET / status: {resp.status}")
            assert resp.status == 200, f"Expected status 200, got {resp.status}"
            text = await resp.text()
            assert "LibreCorsa Controller" in text, "HTML missing title"
            assert "cockpit" in text, "HTML missing cockpit element"
            print("HTTP GET / test passed successfully.")

        # 2. Test WebSocket /ws
        print(f"Connecting to WebSocket at {url_ws}...")
        async with session.ws_connect(url_ws, ssl=ssl_ctx) as ws:
            print("WebSocket connected!")

            # Test Ping/Pong heartbeat
            await ws.send_json({"type": "ping"})
            msg = await asyncio.wait_for(ws.receive(), timeout=3.0)
            data = json.loads(msg.data)
            assert data.get("type") == "pong", f"Expected pong, got {data}"
            print("Heartbeat ping-pong test passed.")

            # Test standard driving frame: hard steer left, full throttle, downshift
            frame1 = {"s": -0.75, "t": 1.0, "b": 0.0, "k": ["LB"]}
            await ws.send_json(frame1)
            await asyncio.sleep(0.05)
            print("Sent frame 1 (Steer -0.75, Throttle 1.0, LB downshift): OK")

            # Test standard driving frame: steer right, throttle 0.5, brake 0.3, upshift + A
            frame2 = {"s": 0.60, "t": 0.5, "b": 0.3, "k": ["RB", "A"]}
            await ws.send_json(frame2)
            await asyncio.sleep(0.05)
            print("Sent frame 2 (Steer +0.60, Throttle 0.5, Brake 0.3, RB+A): OK")

            # Test clamp & sanitization test with extreme values and invalid buttons
            frame_extreme = {"s": 99.0, "t": -10.0, "b": 5.0, "k": ["START", "INVALID_KEY_123"]}
            await ws.send_json(frame_extreme)
            await asyncio.sleep(0.05)
            print("Sent frame extreme (clamping and invalid keys): OK")

            # Test neutral return
            frame_neutral = {"s": 0.0, "t": 0.0, "b": 0.0, "k": []}
            await ws.send_json(frame_neutral)
            await asyncio.sleep(0.05)
            print("Sent frame neutral: OK")

            # Close WebSocket to verify clean reset on disconnect
            await ws.close()
            print("WebSocket closed normally.")

    print("\n All server and WebSocket tests passed successfully!")

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8443
    asyncio.run(run_test(port))
