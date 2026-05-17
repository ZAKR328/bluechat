"""
BLE Client (Central mode)
Scans for BlueChat devices and connects to the selected one.
"""

import asyncio
import threading
import logging
import struct
import base64
import os
from typing import Callable, Optional, List
from src.protocol import (
    SERVICE_UUID, TX_CHAR_UUID, RX_CHAR_UUID, DEVICE_NAME,
    parse_packet, MSG_TEXT, MSG_FILE_META, MSG_FILE_CHUNK, MSG_ACK, MSG_HEARTBEAT,
    make_ack_packet, make_heartbeat_packet, CHUNK_SIZE,
    make_text_packet, make_file_meta_packet, make_file_chunk_packet
)

logger = logging.getLogger(__name__)


class BLEClient:
    """
    Central role: scans for BlueChat peripherals, connects, and exchanges data.
    """

    def __init__(self, on_message: Callable, on_file_chunk: Callable,
                 on_connected: Callable, on_disconnected: Callable,
                 on_ack: Callable, on_devices_found: Callable):
        self.on_message = on_message
        self.on_file_chunk = on_file_chunk
        self.on_connected = on_connected
        self.on_disconnected = on_disconnected
        self.on_ack = on_ack
        self.on_devices_found = on_devices_found

        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._client = None
        self._running = False
        self._connected = False
        self._recv_buffer = bytearray()
        self._file_buffers = {}

        # Simulation mode
        self._sim_reader = None
        self._sim_writer = None

    # ─── Public API ──────────────────────────────────────────────────────────

    def start(self):
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self._disconnect(), self._loop)

    def scan(self):
        if self._loop:
            asyncio.run_coroutine_threadsafe(self._scan(), self._loop)

    def connect_to(self, address: str):
        if self._loop:
            asyncio.run_coroutine_threadsafe(self._connect(address), self._loop)

    def connect_simulation(self):
        """Connect to local TCP server for simulation/demo."""
        if self._loop:
            asyncio.run_coroutine_threadsafe(self._connect_sim(), self._loop)

    def send_data(self, data: bytes):
        if self._loop and self._running:
            asyncio.run_coroutine_threadsafe(self._write(data), self._loop)

    # ─── Internal ────────────────────────────────────────────────────────────

    def _run_loop(self):
        asyncio.set_event_loop(self._loop)
        self._running = True
        self._loop.run_forever()

    async def _scan(self):
        try:
            from bleak import BleakScanner
            devices = await BleakScanner.discover(timeout=5.0)
            found = [{"name": d.name or "Unknown", "address": d.address}
                     for d in devices]
            self.on_devices_found(found)
        except ImportError:
            logger.warning("bleak not available – offering simulation mode")
            self.on_devices_found([
                {"name": "BlueChat (Simulation)", "address": "SIM:127.0.0.1:55555"}
            ])
        except Exception as e:
            logger.error("Scan error: %s", e)
            self.on_devices_found([])

    async def _connect(self, address: str):
        if address.startswith("SIM:"):
            await self._connect_sim()
            return
        try:
            from bleak import BleakClient
            self._client = BleakClient(address, disconnected_callback=self._on_disconnect_cb)
            await self._client.connect()
            self._connected = True
            self.on_connected(address)
            await self._client.start_notify(TX_CHAR_UUID, self._notification_handler)
        except Exception as e:
            logger.error("Connect error: %s", e)
            self.on_disconnected()

    async def _connect_sim(self):
        """TCP simulation: connect to local BLE server simulation."""
        HOST, PORT = "127.0.0.1", 55555
        try:
            self._sim_reader, self._sim_writer = await asyncio.open_connection(HOST, PORT)
            self._connected = True
            self.on_connected(f"Simulation: {HOST}:{PORT}")
            asyncio.ensure_future(self._sim_receive_loop())
        except Exception as e:
            logger.error("Sim connect error: %s", e)
            self.on_disconnected()

    async def _sim_receive_loop(self):
        buf = bytearray()
        try:
            while self._connected:
                data = await self._sim_reader.read(4096)
                if not data:
                    break
                buf.extend(data)
                buf = self._process_buffer(buf)
        except Exception as e:
            logger.error("Sim receive error: %s", e)
        self._connected = False
        self.on_disconnected()

    async def _write(self, data: bytes):
        """Write data to RX characteristic or TCP sim."""
        framed = struct.pack(">I", len(data)) + data
        try:
            if self._sim_writer:
                self._sim_writer.write(framed)
                await self._sim_writer.drain()
            elif self._client and self._connected:
                for i in range(0, len(framed), CHUNK_SIZE):
                    await self._client.write_gatt_char(
                        RX_CHAR_UUID, framed[i:i+CHUNK_SIZE], response=True)
                    await asyncio.sleep(0.02)
        except Exception as e:
            logger.error("Write error: %s", e)

    async def _disconnect(self):
        self._connected = False
        if self._client:
            await self._client.disconnect()
        if self._sim_writer:
            self._sim_writer.close()

    def _on_disconnect_cb(self, client):
        self._connected = False
        self.on_disconnected()

    def _notification_handler(self, sender, data):
        self._recv_buffer.extend(bytes(data))
        self._recv_buffer = bytearray(self._process_buffer(self._recv_buffer))

    def _process_buffer(self, buf: bytearray) -> bytearray:
        while len(buf) >= 4:
            length = struct.unpack(">I", bytes(buf[:4]))[0]
            if len(buf) < 4 + length:
                break
            packet_data = bytes(buf[4:4 + length])
            buf = buf[4 + length:]
            self._dispatch_packet(packet_data)
        return buf

    def _dispatch_packet(self, data: bytes):
        try:
            ptype, payload = parse_packet(data)
        except Exception as e:
            logger.warning("Bad packet: %s", e)
            return

        if ptype == MSG_TEXT:
            self.on_message(payload)
            ack = make_ack_packet(payload.get("id", ""))
            self.send_data(ack)

        elif ptype == MSG_FILE_META:
            fid = payload["file_id"]
            self._file_buffers[fid] = {"meta": payload, "chunks": {}}
            self.on_file_chunk(payload, None, 0, payload["total_chunks"])

        elif ptype == MSG_FILE_CHUNK:
            fid = payload["file_id"]
            chunk_data = base64.b64decode(payload["data"])
            if fid in self._file_buffers:
                self._file_buffers[fid]["chunks"][payload["index"]] = chunk_data
                received = len(self._file_buffers[fid]["chunks"])
                total = payload["total"]
                self.on_file_chunk(
                    self._file_buffers[fid]["meta"],
                    chunk_data, received, total
                )
                if received == total:
                    self._assemble_file(fid)

        elif ptype == MSG_ACK:
            self.on_ack(payload.get("ref_id", ""))

        elif ptype == MSG_HEARTBEAT:
            self.send_data(make_heartbeat_packet())

    def _assemble_file(self, file_id: str):
        info = self._file_buffers.pop(file_id, None)
        if not info:
            return
        meta = info["meta"]
        chunks = info["chunks"]
        assembled = b"".join(chunks[i] for i in sorted(chunks.keys()))
        save_dir = os.path.expanduser("~/Downloads")
        os.makedirs(save_dir, exist_ok=True)
        save_path = os.path.join(save_dir, meta["filename"])
        with open(save_path, "wb") as f:
            f.write(assembled)
        logger.info("File saved: %s", save_path)
        self.on_message({
            "id": file_id,
            "text": f"📎 File received: {meta['filename']} → saved to {save_path}",
            "ts": meta["ts"],
            "is_file": True
        })
