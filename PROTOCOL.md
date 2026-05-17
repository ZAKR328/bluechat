# BlueChat — Protocol Design Document
**CNDC BSCS-6B | SZABIST Islamabad**

---

## 1. Transport Layer

BlueChat uses **Bluetooth Low Energy (BLE)** via two GATT characteristics on a custom service:

| UUID Suffix | Role | Direction |
|---|---|---|
| `...def1` (TX) | Server → Client | Notify |
| `...def2` (RX) | Client → Server | Write |

Full Service UUID: `12345678-1234-5678-1234-56789abcdef0`

Because BLE MTU is limited (~23–244 bytes), a **TCP-style framing layer** is applied over the raw BLE stream:

```
[ 4 bytes: payload length (big-endian uint32) ] [ N bytes: packet ]
```

---

## 2. Packet Structure (Byte Level)

Every packet has a 5-byte header followed by a UTF-8 JSON payload:

```
Offset  Size  Field
──────────────────────────────
0       1B    Packet Type (uint8)
1       4B    Payload length in bytes (uint32, big-endian)
5       N B   JSON payload (UTF-8 encoded)
```

### Packet Types

| Byte | Name | Description |
|---|---|---|
| `0x01` | TEXT | A text chat message |
| `0x02` | FILE_META | File transfer announcement |
| `0x03` | FILE_CHUNK | One chunk of file data |
| `0x04` | ACK | Delivery acknowledgement |
| `0x05` | HEARTBEAT | Keep-alive ping |

---

## 3. Payload Schemas

### TEXT (0x01)
```json
{
  "id":   "<uuid-v4>",
  "text": "Hello!",
  "ts":   1716000000
}
```

### FILE_META (0x02)
```json
{
  "file_id":      "<uuid-v4>",
  "filename":     "photo.jpg",
  "size":         204800,
  "total_chunks": 512,
  "ts":           1716000000
}
```

### FILE_CHUNK (0x03)
```json
{
  "file_id": "<uuid-v4>",
  "index":   0,
  "total":   512,
  "data":    "<base64-encoded-400-bytes>"
}
```
Each chunk carries **400 bytes** of raw file data (safe below BLE MTU).  
Receiver reassembles by sorting chunks on `index`.

### ACK (0x04)
```json
{
  "ref_id": "<uuid-v4 of original TEXT or FILE>",
  "ts":     1716000000
}
```

### HEARTBEAT (0x05)
```json
{ "ts": 1716000000 }
```
Peer responds with its own HEARTBEAT. Absence for >10 s triggers disconnect.

---

## 4. File Transfer Flow

```
Sender                        Receiver
  │── FILE_META ──────────────► │  (announce filename, size, chunk count)
  │── FILE_CHUNK[0] ──────────► │
  │── FILE_CHUNK[1] ──────────► │
  │      …                      │
  │── FILE_CHUNK[N-1] ────────► │  (reassemble, write to ~/Downloads/)
```

No per-chunk ACK is sent to maximise throughput. A final implicit ACK is the successful file-saved notification displayed in the chat UI.

---

## 5. Delivery Receipts

- Single tick `✓` — packet delivered to BLE layer.  
- Double tick `✓✓` — ACK packet received from remote device.

The sender stores the message `id`; on receipt of an ACK with matching `ref_id`, the UI updates the receipt icon.

---

## 6. Simulation Mode

When no BLE hardware is present, BlueChat falls back to a **local TCP socket** (`127.0.0.1:55555`). The same framing and packet format is used unchanged, allowing full testing of the protocol without physical Bluetooth adapters.
