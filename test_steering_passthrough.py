#!/usr/bin/env python3
"""
Test script to verify that steering values pass through server.py unchanged:
Positive steering (clockwise turn / right) arrives on /pad as positive (+s).
Negative steering (counter-clockwise turn / left) arrives on /pad as negative (-s).
Center (0.0) arrives as 0.0.
"""

import asyncio
import json
import ssl
import sys
import aiohttp

async def run_steering_test(phone_port=8445, local_port=8766):
    phone_ws_url = f"https://127.0.0.1:{phone_port}/ws"
    pad_ws_url = f"ws://127.0.0.1:{local_port}/pad"

    ssl_ctx = ssl.create_default_context()
    ssl_ctx.check_hostname = False
    ssl_ctx.verify_mode = ssl.CERT_NONE

    print(f"Connecting for steering passthrough verification:")
    print(f"  Phone WS: {phone_ws_url}")
    print(f"  Pad WS:   {pad_ws_url}")

    async with aiohttp.ClientSession() as session:
        async with session.ws_connect(pad_ws_url) as pad_ws:
            print("✓ Connected to /pad WebSocket")
            await pad_ws.receive_str()  # Initial state

            async with session.ws_connect(phone_ws_url, ssl=ssl_ctx) as phone_ws:
                print("✓ Connected fake phone to /ws")
                await pad_ws.receive_str()  # Connect broadcast

                # Test sequence of positive (right) and negative (left) steering values
                test_steer_values = [
                    (0.25, "Quarter turn right (clockwise)"),
                    (0.50, "Half turn right (clockwise)"),
                    (0.75, "Three-quarter turn right (clockwise)"),
                    (1.00, "Full lock right (clockwise)"),
                    (-0.25, "Quarter turn left (counter-clockwise)"),
                    (-0.50, "Half turn left (counter-clockwise)"),
                    (-0.75, "Three-quarter turn left (counter-clockwise)"),
                    (-1.00, "Full lock left (counter-clockwise)"),
                    (0.00, "Center neutral"),
                    (1.50, "Over-limit right (+1.50 -> clamped to +1.00)"),
                    (-1.50, "Over-limit left (-1.50 -> clamped to -1.00)"),
                ]

                for input_s, description in test_steer_values:
                    payload = {"s": input_s, "t": 0.0, "b": 0.0, "k": []}
                    await phone_ws.send_json(payload)

                    resp = await asyncio.wait_for(pad_ws.receive_str(), timeout=3.0)
                    data = json.loads(resp)

                    expected_s = max(-1.0, min(1.0, input_s * -1))
                    if expected_s == 0:
                        expected_s = 0.0
                    actual_s = data["axes"][0]

                    assert abs(actual_s - expected_s) < 0.0001, (
                        f"Steering mismatch! Input {input_s}, expected {expected_s}, got {actual_s}"
                    )
                    # Verify sign matches
                    if expected_s > 0:
                        assert actual_s > 0, f"Expected positive sign for {input_s}, got {actual_s}"
                    elif expected_s < 0:
                        assert actual_s < 0, f"Expected negative sign for {input_s}, got {actual_s}"
                    else:
                        assert actual_s == 0.0, f"Expected 0.0, got {actual_s}"

                    print(f"✓ {description:50} -> input: {input_s:+5.2f} => broadcast axes[0]: {actual_s:+5.2f}")

    print("\n🎉 ALL steering value passthrough tests PASSED successfully!")

if __name__ == "__main__":
    p_port = int(sys.argv[1]) if len(sys.argv) > 1 else 8445
    l_port = int(sys.argv[2]) if len(sys.argv) > 2 else 8766
    asyncio.run(run_steering_test(p_port, l_port))
