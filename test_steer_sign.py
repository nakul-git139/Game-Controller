#!/usr/bin/env python3
"""
Test script to verify STEER_SIGN behavior in server.py:
Sends phone messages with s = 0.5 and s = -0.5 and confirms that
axes[0] in the /pad broadcast is -0.5 and 0.5 respectively.
"""

import asyncio
import json
import ssl
import sys
import aiohttp

async def run_steer_sign_test(phone_port=8445, local_port=8766):
    phone_ws_url = f"https://127.0.0.1:{phone_port}/ws"
    pad_ws_url = f"ws://127.0.0.1:{local_port}/pad"

    ssl_ctx = ssl.create_default_context()
    ssl_ctx.check_hostname = False
    ssl_ctx.verify_mode = ssl.CERT_NONE

    print(f"Connecting to test STEER_SIGN inversion:")
    print(f"  Phone WS URL: {phone_ws_url}")
    print(f"  Pad WS URL:   {pad_ws_url}")

    async with aiohttp.ClientSession() as session:
        # 1. Connect client to /pad
        async with session.ws_connect(pad_ws_url) as pad_ws:
            print("✓ Connected to /pad WebSocket")
            init_msg = await asyncio.wait_for(pad_ws.receive_str(), timeout=3.0)
            init_data = json.loads(init_msg)
            print(f"  Initial /pad payload: connected={init_data.get('connected')}")

            # 2. Connect fake phone to /ws
            async with session.ws_connect(phone_ws_url, ssl=ssl_ctx) as phone_ws:
                print("✓ Connected fake phone to /ws")
                # Wait for phone connected broadcast (skipping any stale heartbeat)
                conn_data = {}
                while not conn_data.get("connected"):
                    conn_msg = await asyncio.wait_for(pad_ws.receive_str(), timeout=3.0)
                    conn_data = json.loads(conn_msg)
                assert conn_data["connected"] is True, "Expected connected=True"

                # 3. Test s = 0.5 -> expect axes[0] = -0.5
                print("\n--- Test Case 1: s = 0.5 ---")
                await phone_ws.send_json({"s": 0.5, "t": 0.0, "b": 0.0, "k": []})
                resp1 = await asyncio.wait_for(pad_ws.receive_str(), timeout=3.0)
                data1 = json.loads(resp1)
                print(f"Received /pad payload: axes[0]={data1['axes'][0]}, raw_s={data1.get('raw_s')}, steer={data1.get('steer')}")

                assert data1["axes"][0] == -0.5, f"Expected axes[0] == -0.5, got {data1['axes'][0]}"
                assert data1.get("raw_s") == 0.5, f"Expected raw_s == 0.5, got {data1.get('raw_s')}"
                assert data1.get("steer") == -0.5, f"Expected steer == -0.5, got {data1.get('steer')}"
                print("✓ Verified: phone s = 0.5 produced /pad axes[0] = -0.5")

                # 4. Test s = -0.5 -> expect axes[0] = 0.5
                print("\n--- Test Case 2: s = -0.5 ---")
                await phone_ws.send_json({"s": -0.5, "t": 0.0, "b": 0.0, "k": []})
                resp2 = await asyncio.wait_for(pad_ws.receive_str(), timeout=3.0)
                data2 = json.loads(resp2)
                print(f"Received /pad payload: axes[0]={data2['axes'][0]}, raw_s={data2.get('raw_s')}, steer={data2.get('steer')}")

                assert data2["axes"][0] == 0.5, f"Expected axes[0] == 0.5, got {data2['axes'][0]}"
                assert data2.get("raw_s") == -0.5, f"Expected raw_s == -0.5, got {data2.get('raw_s')}"
                assert data2.get("steer") == 0.5, f"Expected steer == 0.5, got {data2.get('steer')}"
                print("✓ Verified: phone s = -0.5 produced /pad axes[0] = 0.5")

                # 5. Test neutral s = 0.0 -> expect axes[0] = 0.0
                print("\n--- Test Case 3: s = 0.0 (Neutral) ---")
                await phone_ws.send_json({"s": 0.0, "t": 0.0, "b": 0.0, "k": []})
                resp3 = await asyncio.wait_for(pad_ws.receive_str(), timeout=3.0)
                data3 = json.loads(resp3)
                assert data3["axes"][0] == 0.0, f"Expected axes[0] == 0.0, got {data3['axes'][0]}"
                print("✓ Verified: phone s = 0.0 produced /pad axes[0] = 0.0")

                # 6. Test full lock: s = 1.0 -> expect axes[0] = -1.0, and s = -1.0 -> expect axes[0] = 1.0
                print("\n--- Test Case 4: Full locks ---")
                await phone_ws.send_json({"s": 1.0, "t": 0.0, "b": 0.0, "k": []})
                resp4 = await asyncio.wait_for(pad_ws.receive_str(), timeout=3.0)
                data4 = json.loads(resp4)
                assert data4["axes"][0] == -1.0, f"Expected axes[0] == -1.0, got {data4['axes'][0]}"

                await phone_ws.send_json({"s": -1.0, "t": 0.0, "b": 0.0, "k": []})
                resp5 = await asyncio.wait_for(pad_ws.receive_str(), timeout=3.0)
                data5 = json.loads(resp5)
                assert data5["axes"][0] == 1.0, f"Expected axes[0] == 1.0, got {data5['axes'][0]}"
                print("✓ Verified: phone full locks s=1.0 -> axes[0]=-1.0 and s=-1.0 -> axes[0]=1.0")

    print("\n🎉 ALL STEER_SIGN verification tests PASSED successfully!")

if __name__ == "__main__":
    p_port = int(sys.argv[1]) if len(sys.argv) > 1 else 8445
    l_port = int(sys.argv[2]) if len(sys.argv) > 2 else 8766
    asyncio.run(run_steer_sign_test(p_port, l_port))
