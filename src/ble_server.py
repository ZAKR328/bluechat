"""
BLE Server (Peripheral mode)
Advertises as "BlueChat" and waits for a client to connect.
Uses bleak's BleakServer (bless library for server side).
"""

import asyncio
import threading
import logging
from typing import Callable, Optional
from src.protocol import (
    SERVICE_UUID, TX_CHAR_UUID, RX_CHAR_UUID, DEVICE_NAME,
    parse_packet, MSG_TEXT, MSG_FILE_META, MSG_FILE_CHUNK, MSG_ACK, MSG_HEARTBEAT,
    make_ack_packet, make_heartbeat_packet, CHUNK_SIZE
)

logger = logging.getLogger(__name__)


class BLEServer:
    """
    Peripheral role: advertises BlueChat service, receives data on RX char,
    sends data by notifying on TX char.
    """

    def __init__(self, on_message: Callable, on_file_chunk: Callable,
                 on_connected: Callable, on_disconnected: Callable,
                 on_ack: Callable):
        self.on_message = on_message
        self.on_file_chunk = on_file_chunk
        self.on_connected = on_connected
        self.on_disconnected = on_disconnected
        self.on_ack = on_ack

        self._server = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._connected_address: Optional[str] = None
        self._recv_buffer = bytearray()

        # Incoming file reassembly buffer
        self._file_buffers = {}   # file_id -> {meta, chunks: {idx: bytes}}

    # ─── Public API ──────────────────────────────────────────────────────────

    def start(self):
        """Start BLE server in a background thread."""
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)

    def send_data(self, data: bytes):
        """Queue data to be sent via TX characteristic notification."""
        if self._loop and self._running:
            asyncio.run_coroutine_threadsafe(self._notify(data), self._loop)

    # ─── Internal ────────────────────────────────────────────────────────────

    def _run_loop(self):
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._serve())
        except Exception as e:
            logger.error(f"BLE Server error: {e}")

    async def _serve(self):
        try:
            from bless import BlessServer, BlessGATTCharacteristicProperties, BlessGATTCharacteristicPermissions
        except ImportError:
            logger.warning("bless not available – running in SIMULATION mode")
            await self._simulation_mode()
            return

        self._server = BlessServer(name=DEVICE_NAME, loop=self._loop)
        self._server.read_request_func = self._handle_read
        self._server.write_request_func = self._handle_write

        await self._server.add_new_service(SERVICE_UUID)

        # TX characteristic (notify) – server → client
        tx_flags = (BlessGATTCharacteristicProperties.notify |
                    BlessGATTCharacteristicProperties.read)
        tx_perms = BlessGATTCharacteristicPermissions.readable
        await self._server.add_new_characteristic(
            SERVICE_UUID, TX_CHAR_UUID, tx_flags, None, tx_perms)

        # RX characteristic (write) – client → server
        rx_flags = BlessGATTCharacteristicProperties.write
        rx_perms = BlessGATTCharacteristicPermissions.writeable
        await self._server.add_new_characteristic(
            SERVICE_UUID, RX_CHAR_UUID, rx_flags, None, rx_perms)

        self._running = True
        await self._server.start()
        logger.info(f"BLE Server advertising as '{DEVICE_NAME}'")
        self.on_connected("Advertising – waiting for peer...")

        while self._running:
            await asyncio.sleep(1)

        await self._server.stop()

    async def _simulation_mode(self):
        """
        Simulation for environments without real BLE hardware.
        Connects to a local TCP socket so two instances on the same machine
        can be tested without Bluetooth.
        """
        import socket
        HOST, PORT = "127.0.0.1", 55555
        self._running = True
        logger.info("Simulation: TCP server on %s:%d", HOST, PORT)
        self.on_connected("Simulation mode – listening on localhost:55555")

        server = await asyncio.start_server(self._sim_handle_client, HOST, PORT)
        async with server:
            await server.serve_forever()

    async def _sim_handle_client(self, reader, writer):
        self._sim_writer = writer
        addr = writer.get_extra_info("peername")
        self.on_connected(str(addr))
        logger.info("Simulation: client connected from %s", addr)
        buf = bytearray()
        try:
            while True:
                data = await reader.read(4096)
                if not data:
                    break
                buf.extend(data)
                buf = self._process_buffer(buf)
        except Exception as e:
            logger.error("Sim client error: %s", e)
        finally:
            self.on_disconnected()
            writer.close()

    async def _notify(self, data: bytes):
        """Send data to connected client."""
        # Prefix with 4-byte length for framing
        import struct
        framed = struct.pack(">I", len(data)) + data
        try:
            if hasattr(self, "_sim_writer") and self._sim_writer:
                self._sim_writer.write(framed)
                await self._sim_writer.drain()
            elif self._server:
                # Split into MTU-sized chunks for real BLE
                for i in range(0, len(framed), CHUNK_SIZE):
                    self._server.get_characteristic(TX_CHAR_UUID).value = framed[i:i+CHUNK_SIZE]
                    self._server.update_value(SERVICE_UUID, TX_CHAR_UUID)
                    await asyncio.sleep(0.02)
        except Exception as e:
            logger.error("Notify error: %s", e)

    def _handle_write(self, characteristic, value):
        """Callback when client writes to RX characteristic."""
        self._recv_buffer.extend(bytes(value))
        self._recv_buffer = bytearray(self._process_buffer(self._recv_buffer))

    def _handle_read(self, characteristic):
        return characteristic.value or b""

    def _process_buffer(self, buf: bytearray) -> bytearray:
        """Extract complete packets from stream buffer."""
        import struct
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
            # Send ACK
            ack = make_ack_packet(payload.get("id", ""))
            self.send_data(ack)

        elif ptype == MSG_FILE_META:
            fid = payload["file_id"]
            self._file_buffers[fid] = {"meta": payload, "chunks": {}}
            self.on_file_chunk(payload, None, 0, payload["total_chunks"])

        elif ptype == MSG_FILE_CHUNK:
            fid = payload["file_id"]
            import base64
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
            # Respond with heartbeat
            self.send_data(make_heartbeat_packet())

    def _assemble_file(self, file_id: str):
        info = self._file_buffers.pop(file_id, None)
        if not info:
            return
        meta = info["meta"]
        chunks = info["chunks"]
        assembled = b"".join(chunks[i] for i in sorted(chunks.keys()))
        # Save to Downloads or current dir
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

import os
