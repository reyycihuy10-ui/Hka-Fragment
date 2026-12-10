"""Jalankan di mesin InstaBox: jembatan WebSocket -> runtime Copilot (TCP 127.0.0.1:4321).
Hanya klien yang mengirim 'AUTH <BRIDGE_TOKEN>' sebagai pesan pertama yang boleh lewat.
  pip install websockets
  BRIDGE_TOKEN=rahasia python3 hka_bridge_server.py
"""
import asyncio, hmac, os, sys
import websockets

TOK = os.environ.get('BRIDGE_TOKEN', '')
TARGET = (os.environ.get('RT_HOST', '127.0.0.1'), int(os.environ.get('RT_PORT', 4321)))
PORT = int(os.environ.get('BRIDGE_PORT', 8765))
if len(TOK) < 16:
    sys.exit('BRIDGE_TOKEN wajib, minimal 16 karakter')


async def handler(ws):
    try:
        first = await asyncio.wait_for(ws.recv(), 10)
    except Exception:
        return
    if not isinstance(first, str) or not hmac.compare_digest(first.encode(), ('AUTH ' + TOK).encode()):
        await ws.close(1008, 'unauthorized')
        return
    try:
        r, w = await asyncio.open_connection(*TARGET)
    except Exception as ex:
        await ws.close(1011, 'runtime tidak aktif')
        print('runtime tidak terjangkau:', ex, flush=True)
        return

    async def up():
        async for m in ws:
            w.write(m if isinstance(m, bytes) else m.encode())
            await w.drain()

    async def down():
        while True:
            d = await r.read(65536)
            if not d:
                break
            await ws.send(d)

    ts = [asyncio.create_task(up()), asyncio.create_task(down())]
    try:
        await asyncio.wait(ts, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in ts:
            t.cancel()
        w.close()


async def main():
    async with websockets.serve(handler, '0.0.0.0', PORT, max_size=None, ping_interval=20, ping_timeout=60):
        print('bridge siap di port', PORT, flush=True)
        await asyncio.Future()

asyncio.run(main())
