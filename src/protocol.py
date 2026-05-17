"""
BlueChat Protocol Definition
=============================
All messages are encoded as UTF-8 JSON over BLE GATT characteristics.

Packet Structure (byte level):
  [1 byte: type] [4 bytes: length (big-endian uint32)] [N bytes: payload]

Types:
  0x01 = TEXT message
  0x02 = FILE_META  (filename, size, total chunks)
  0x03 = FILE_CHUNK (chunk index, data as base64)
  0x04 = ACK        (delivery receipt)
  0x05 = HEARTBEAT  (keep-alive / status ping)
"""

import struct
import json
import base64
import time
import uuid

# ─── Packet Type Bytes ────────────────────────────────────────────────────────
MSG_TEXT       = 0x01
MSG_FILE_META  = 0x02
MSG_FILE_CHUNK = 0x03
MSG_ACK        = 0x04
MSG_HEARTBEAT  = 0x05

# ─── BLE UUIDs ────────────────────────────────────────────────────────────────
SERVICE_UUID  = "12345678-1234-5678-1234-56789abcdef0"
TX_CHAR_UUID  = "12345678-1234-5678-1234-56789abcdef1"   # server notifies, client reads
RX_CHAR_UUID  = "12345678-1234-5678-1234-56789abcdef2"   # client writes here
CHUNK_SIZE    = 400   # bytes per BLE chunk (safe for most stacks)
DEVICE_NAME   = "BlueChat"

# ─── Packet Builder ───────────────────────────────────────────────────────────
def build_packet(ptype: int, payload: dict) -> bytes:
    """
    Serialize a packet:
      [1B type][4B len big-endian][NB UTF-8 JSON payload]
    """
    body = json.dumps(payload).encode("utf-8")
    header = struct.pack(">BI", ptype, len(body))
    return header + body


def parse_packet(data: bytes):
    """
    Returns (ptype, payload_dict) or raises ValueError.
    """
    if len(data) < 5:
        raise ValueError("Packet too short")
    ptype, length = struct.unpack(">BI", data[:5])
    if len(data) < 5 + length:
        raise ValueError("Truncated payload")
    payload = json.loads(data[5:5 + length].decode("utf-8"))
    return ptype, payload


# ─── Message Factories ────────────────────────────────────────────────────────
def make_text_packet(text: str, msg_id: str = None) -> bytes:
    return build_packet(MSG_TEXT, {
        "id":   msg_id or str(uuid.uuid4()),
        "text": text,
        "ts":   int(time.time())
    })


def make_file_meta_packet(filename: str, size: int, total_chunks: int, file_id: str = None) -> bytes:
    return build_packet(MSG_FILE_META, {
        "file_id":      file_id or str(uuid.uuid4()),
        "filename":     filename,
        "size":         size,
        "total_chunks": total_chunks,
        "ts":           int(time.time())
    })


def make_file_chunk_packet(file_id: str, index: int, total: int, data: bytes) -> bytes:
    return build_packet(MSG_FILE_CHUNK, {
        "file_id": file_id,
        "index":   index,
        "total":   total,
        "data":    base64.b64encode(data).decode("ascii")
    })


def make_ack_packet(ref_id: str) -> bytes:
    return build_packet(MSG_ACK, {
        "ref_id": ref_id,
        "ts":     int(time.time())
    })


def make_heartbeat_packet() -> bytes:
    return build_packet(MSG_HEARTBEAT, {"ts": int(time.time())})
