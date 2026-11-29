#!/usr/bin/env python3
"""
Fake-client test for server.py latency ping echo:
- Verifies {"ping": <timestamp>} on /ws is echoed back immediately with the exact value.
- Verifies {"ping": ...} is NOT treated as steering input and does NOT alter /pad state.
- Verifies normal steering input and {"type": "ping"} heartbeat still work unchanged.
"""

import asyncio
import json
import os
import ssl
import subprocess
import sys
import time
import aiohttp


async def wait_for_server(url: str, ssl_ctx: ssl.SSLContext, timeout: float = 5.0):
    deadline = time.monotonic() + timeout
    async with aiohttp.ClientSession() as session:
        while time.monotonic() < deadline:
            try:
                async with session.get(url, ssl=ssl_ctx) as resp:
                    if resp.status == 200:
                        return
            except Exception:
                await asyncio.sleep(0.1)
    raise RuntimeError(f"Server at {url} did not become ready within {timeout}s")


async def run_test(phone_port: int = 8450, local_port: int = 8770):
    ssl_ctx = ssl.create_default_context()
    ssl_ctx.check_hostname = False
    ssl_ctx.verify_mode = ssl.CERT_NONE

    phone_http_url = f"https://127.0.0.1:{phone_port}/"
    phone_ws_url = f"https://127.0.0.1:{phone_port}/ws"
    pad_ws_url = f"ws://127.0.0.1:{local_port}/pad"

    await wait_for_server(phone_http_url, ssl_ctx)

    async with aiohttp.ClientSession() as session:
        # 1. Verify controller.html includes the latency readout and 500ms ping
        async with session.get(phone_http_url, ssl=ssl_ctx) as resp:
            assert resp.status == 200
            html = await resp.text()
            assert 'id="latency-readout"' in html
            assert "performance.now()" in html

        # 2. Connect fake /pad listener and fake phone /ws client
        async with session.ws_connect(pad_ws_url) as pad_ws:
            init_pad = json.loads(await asyncio.wait_for(pad_ws.receive_str(), timeout=2.0))
            assert init_pad["connected"] is False

            async with session.ws_connect(phone_ws_url, ssl=ssl_ctx) as phone_ws:
                conn_pad = json.loads(await asyncio.wait_for(pad_ws.receive_str(), timeout=2.0))
                assert conn_pad["connected"] is True

                # Send normal steering input first so axes[0] != 0
                await phone_ws.send_json({"s": 0.42, "t": 0.5, "b": 0.0, "k": []})
                steer_pad = json.loads(await asyncio.wait_for(pad_ws.receive_str(), timeout=2.0))
                assert steer_pad["raw_s"] == 0.42
                assert steer_pad["axes"][0] == 0.42 * steer_pad["steer_sign"]
                assert steer_pad["buttons"][7] == 0.5

                # Send latency ping; expect immediate echo and NO /pad update
                ts = 123456.789
                t0 = time.perf_counter()
                await phone_ws.send_json({"ping": ts})
                echo_msg = await asyncio.wait_for(phone_ws.receive_json(), timeout=2.0)
                rtt_ms = (time.perf_counter() - t0) * 1000.0
                assert echo_msg == {"ping": ts}, f"Unexpected echo: {echo_msg}"
                print(f"Ping echo verified: {echo_msg} (RTT {rtt_ms:.2f} ms)")

                # Confirm /pad receives no steering/input broadcast from the ping
                # (1s heartbeat is the only background broadcast, so 200ms wait is clean)
                try:
                    unexpected = await asyncio.wait_for(pad_ws.receive_str(), timeout=0.2)
                    raise AssertionError(f"Ping unexpectedly triggered /pad broadcast: {unexpected}")
                except asyncio.TimeoutError:
                    pass
                print("Confirmed ping was not treated as steering input.")

                # Confirm existing {"type": "ping"} -> {"type": "pong"} still works
                await phone_ws.send_json({"type": "ping"})
                pong_msg = await asyncio.wait_for(phone_ws.receive_json(), timeout=2.0)
                assert pong_msg == {"type": "pong"}, f"Unexpected pong: {pong_msg}"
                print("Confirmed existing {type: ping} -> {type: pong} still works.")


def main():
    server_dir = os.path.dirname(os.path.abspath(__file__))
    proc = subprocess.Popen(
        [sys.executable, "server.py", "--port", "8450", "--local-port", "8770"],
        cwd=server_dir,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        asyncio.run(run_test(8450, 8770))
        print("All fake-client latency ping tests passed!")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    main()
