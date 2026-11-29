#!/usr/bin/env python3
"""
Test script to verify that each of the new buttons (x, y, back, l3, r3)
produces the correct index in the /pad WebSocket broadcast:
x -> buttons[2]
y -> buttons[3]
back -> buttons[8]
l3 -> buttons[10]
r3 -> buttons[11]
"""

import asyncio
import json
import ssl
import sys
import aiohttp

async def run_button_test(phone_port=8445, local_port=8766):
    phone_ws_url = f"https://127.0.0.1:{phone_port}/ws"
    pad_ws_url = f"ws://127.0.0.1:{local_port}/pad"

    ssl_ctx = ssl.create_default_context()
    ssl_ctx.check_hostname = False
    ssl_ctx.verify_mode = ssl.CERT_NONE

    print(f"Connecting to server for button verification:")
    print(f"  Phone WS: {phone_ws_url}")
    print(f"  Pad WS:   {pad_ws_url}")

    async with aiohttp.ClientSession() as session:
        async with session.ws_connect(pad_ws_url) as pad_ws:
            print("✓ Connected to /pad WebSocket")
            # Consume initial state
            await pad_ws.receive_str()

            async with session.ws_connect(phone_ws_url, ssl=ssl_ctx) as phone_ws:
                print("✓ Connected fake phone to /ws")
                # Consume connection broadcast
                await pad_ws.receive_str()

                # Test each button individually
                button_expectations = [
                    ("x", 2),
                    ("y", 3),
                    ("back", 8),
                    ("l3", 10),
                    ("r3", 11),
                ]

                for btn_name, expected_idx in button_expectations:
                    payload = {"s": 0.0, "t": 0.0, "b": 0.0, "k": [btn_name]}
                    await phone_ws.send_json(payload)

                    resp = await asyncio.wait_for(pad_ws.receive_str(), timeout=3.0)
                    data = json.loads(resp)

                    assert data["buttons"][expected_idx] == 1.0, (
                        f"Button '{btn_name}' failed! Expected buttons[{expected_idx}] == 1.0, got {data['buttons'][expected_idx]}"
                    )
                    # Verify other button indices are 0.0
                    for i in range(17):
                        if i != expected_idx:
                            assert data["buttons"][i] == 0.0, f"Unexpected active button at index {i} when testing '{btn_name}'"

                    print(f"✓ Confirmed: '{btn_name}' -> buttons[{expected_idx}] == 1.0")

                # Test all 5 buttons pressed simultaneously along with steering and pedals
                combo_payload = {
                    "s": -0.65,
                    "t": 0.85,
                    "b": 0.40,
                    "k": ["x", "y", "back", "l3", "r3"]
                }
                await phone_ws.send_json(combo_payload)

                combo_resp = await asyncio.wait_for(pad_ws.receive_str(), timeout=3.0)
                combo_data = json.loads(combo_resp)

                assert combo_data["axes"][0] == 0.65, f"Expected axes[0] == 0.65 (flipped by STEER_SIGN=-1), got {combo_data['axes'][0]}"
                assert combo_data["buttons"][2] == 1.0, "x (buttons[2]) must be 1.0"
                assert combo_data["buttons"][3] == 1.0, "y (buttons[3]) must be 1.0"
                assert combo_data["buttons"][6] == 0.40, "brake (buttons[6]) must be 0.40"
                assert combo_data["buttons"][7] == 0.85, "throttle (buttons[7]) must be 0.85"
                assert combo_data["buttons"][8] == 1.0, "back (buttons[8]) must be 1.0"
                assert combo_data["buttons"][10] == 1.0, "l3 (buttons[10]) must be 1.0"
                assert combo_data["buttons"][11] == 1.0, "r3 (buttons[11]) must be 1.0"
                print("✓ Confirmed: Simultaneous combination of all 5 buttons + steering + pedals mapped accurately")

                # Test releasing all buttons
                release_payload = {"s": 0.0, "t": 0.0, "b": 0.0, "k": []}
                await phone_ws.send_json(release_payload)
                rel_resp = await asyncio.wait_for(pad_ws.receive_str(), timeout=3.0)
                rel_data = json.loads(rel_resp)
                assert rel_data["buttons"] == [0.0] * 17, "All buttons should be 0.0 on release"
                print("✓ Confirmed: Releasing all buttons resets all indices to 0.0")

    print("\n🎉 ALL new button mapping tests PASSED successfully!")

if __name__ == "__main__":
    p_port = int(sys.argv[1]) if len(sys.argv) > 1 else 8445
    l_port = int(sys.argv[2]) if len(sys.argv) > 2 else 8766
    asyncio.run(run_button_test(p_port, l_port))
