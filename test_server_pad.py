#!/usr/bin/env python3
"""
Integration test for server.py:
Verifies /pad WebSocket broadcast mapping from phone inputs and /test endpoint.
"""

import asyncio
import json
import ssl
import sys
import aiohttp

async def run_integration_test(phone_port=8445, local_port=8766):
    phone_ws_url = f"https://127.0.0.1:{phone_port}/ws"
    pad_ws_url = f"ws://127.0.0.1:{local_port}/pad"
    test_page_url = f"http://127.0.0.1:{local_port}/test"

    ssl_ctx = ssl.create_default_context()
    ssl_ctx.check_hostname = False
    ssl_ctx.verify_mode = ssl.CERT_NONE

    print(f"Connecting to test server:")
    print(f"  Phone WS: {phone_ws_url}")
    print(f"  Pad WS:   {pad_ws_url}")
    print(f"  Test Page:{test_page_url}")

    async with aiohttp.ClientSession() as session:
        # 1. Test HTTP GET /test
        async with session.get(test_page_url) as resp:
            assert resp.status == 200, f"Expected status 200, got {resp.status}"
            text = await resp.text()
            assert "LibreCorsa Gamepad API Test Page" in text, "Missing title in test.html"
            print("✓ HTTP GET /test served test.html successfully (200 OK)")

        # 2. Connect client to ws://127.0.0.1:8766/pad
        async with session.ws_connect(pad_ws_url) as pad_ws:
            print("✓ Connected to /pad WebSocket")

            # Receive initial state (no phone connected yet)
            init_msg = await asyncio.wait_for(pad_ws.receive_str(), timeout=3.0)
            init_data = json.loads(init_msg)
            print(f"  Initial /pad payload: connected={init_data.get('connected')}")
            assert init_data["connected"] is False, "Initial connected must be false"
            assert init_data["axes"] == [0.0, 0.0, 0.0, 0.0]
            assert init_data["buttons"] == [0.0] * 17

            # 3. Connect fake phone client to wss://127.0.0.1:8445/ws
            async with session.ws_connect(phone_ws_url, ssl=ssl_ctx) as phone_ws:
                print("✓ Fake phone connected to /ws")

                # Receive /pad broadcast on phone connect
                conn_msg = await asyncio.wait_for(pad_ws.receive_str(), timeout=3.0)
                conn_data = json.loads(conn_msg)
                print(f"  Broadcast on phone connect: connected={conn_data.get('connected')}")
                assert conn_data["connected"] is True, "Connected must be true when phone connects"

                # 4. Send phone telemetry frame 1
                # Steering -0.80, throttle 1.0, brake 0.0, shiftUp, a, dpadUp
                frame1 = {
                    "s": -0.80,
                    "t": 1.0,
                    "b": 0.0,
                    "k": ["shiftUp", "a", "dpadUp"]
                }
                await phone_ws.send_json(frame1)

                pad_msg1 = await asyncio.wait_for(pad_ws.receive_str(), timeout=3.0)
                data1 = json.loads(pad_msg1)

                assert data1["connected"] is True
                assert data1["axes"][0] == 0.80, f"Expected axes[0] == 0.80 (flipped by STEER_SIGN=-1), got {data1['axes'][0]}"
                assert data1["buttons"][0] == 1.0, "Button 0 (a) should be 1.0"
                assert data1["buttons"][5] == 1.0, "Button 5 (shiftUp) should be 1.0"
                assert data1["buttons"][6] == 0.0, "Button 6 (brake) should be 0.0"
                assert data1["buttons"][7] == 1.0, "Button 7 (throttle) should be 1.0"
                assert data1["buttons"][12] == 1.0, "Button 12 (dpadUp) should be 1.0"
                print("✓ Frame 1 mapped and broadcast accurately to /pad:")
                print(f"   axes: {data1['axes']}")
                print(f"   buttons: 0(a)=1, 5(shiftUp)=1, 7(throttle)=1, 12(dpadUp)=1")

                # 5. Send phone telemetry frame 2
                # Steering +0.55, throttle 0.25, brake 0.75, shiftDown, b, start, dpadDown, dpadLeft, dpadRight
                frame2 = {
                    "s": 0.55,
                    "t": 0.25,
                    "b": 0.75,
                    "k": ["shiftDown", "b", "start", "dpadDown", "dpadLeft", "dpadRight"]
                }
                await phone_ws.send_json(frame2)

                pad_msg2 = await asyncio.wait_for(pad_ws.receive_str(), timeout=3.0)
                data2 = json.loads(pad_msg2)

                assert data2["connected"] is True
                assert data2["axes"][0] == -0.55, f"Expected axes[0] == -0.55 (flipped by STEER_SIGN=-1), got {data2['axes'][0]}"
                assert data2["buttons"][1] == 1.0, "Button 1 (b) should be 1.0"
                assert data2["buttons"][4] == 1.0, "Button 4 (shiftDown) should be 1.0"
                assert data2["buttons"][6] == 0.75, f"Button 6 (brake) should be 0.75, got {data2['buttons'][6]}"
                assert data2["buttons"][7] == 0.25, f"Button 7 (throttle) should be 0.25, got {data2['buttons'][7]}"
                assert data2["buttons"][9] == 1.0, "Button 9 (start) should be 1.0"
                assert data2["buttons"][13] == 1.0, "Button 13 (dpadDown) should be 1.0"
                assert data2["buttons"][14] == 1.0, "Button 14 (dpadLeft) should be 1.0"
                assert data2["buttons"][15] == 1.0, "Button 15 (dpadRight) should be 1.0"
                print("✓ Frame 2 mapped and broadcast accurately to /pad:")
                print(f"   axes: {data2['axes']}")
                print(f"   buttons: 1(b)=1, 4(shiftDown)=1, 6(brake)=0.75, 7(throttle)=0.25, 9(start)=1, 13..15=1")

                # Disconnect phone
                await phone_ws.close()
                print("✓ Phone disconnected")

            # 6. Verify neutral broadcast on phone disconnect
            disconn_msg = await asyncio.wait_for(pad_ws.receive_str(), timeout=3.0)
            disconn_data = json.loads(disconn_msg)
            assert disconn_data["connected"] is False, "Connected must be false after phone disconnect"
            assert disconn_data["axes"] == [0.0, 0.0, 0.0, 0.0], "Axes must reset to neutral"
            assert disconn_data["buttons"] == [0.0] * 17, "Buttons must reset to neutral"
            print("✓ Disconnect broadcast verified: neutral axes and buttons, connected=false")

    print("\n🎉 ALL server /pad broadcast and mapping tests passed successfully!")

if __name__ == "__main__":
    p_port = int(sys.argv[1]) if len(sys.argv) > 1 else 8445
    l_port = int(sys.argv[2]) if len(sys.argv) > 2 else 8766
    asyncio.run(run_integration_test(p_port, l_port))
