# 🔵 BlueChat — Bluetooth P2P Messenger

**CNDC BSCS-6B | SZABIST Islamabad**  
Assignment: Bluetooth Messaging Application  
Option C — Python + BLE (bleak / bless)

---

## Features

| # | Feature | Status |
|---|---|---|
| 1 | Device Discovery (BLE scan) | ✅ |
| 2 | Text Messaging (real-time) | ✅ |
| 3 | File Transfer with progress bar | ✅ |
| 4 | Connection status indicators | ✅ |
| 5 | Message timestamps | ✅ |
| 6 | Delivery receipts (✓ / ✓✓) | ✅ |
| + | Simulation mode (no BLE hardware needed) | ✅ |

---

## Requirements

- Python 3.9+
- OS: Windows 10/11, macOS 12+, or Linux with BlueZ 5.43+
- BLE-capable adapter (built-in or USB dongle)

---

## Installation

```bash
# 1. Clone the repo
git clone https://github.com/YOUR_USERNAME/bluechat.git
cd bluechat

# 2. Create a virtual environment (recommended)
python -m venv venv
source venv/bin/activate        # Linux / macOS
venv\Scripts\activate.bat       # Windows

# 3. Install dependencies
pip install -r requirements.txt
```

> **Windows Note:** On Windows you may need to install the WinRT Bluetooth stack.  
> Run: `pip install bleak bless`

> **Linux Note:** Ensure BlueZ is installed and the user has bluetooth permissions:  
> `sudo apt install bluetooth bluez`  
> `sudo usermod -aG bluetooth $USER`

---

## Running the App

```bash
python -m src.main
```

Or on Windows:
```
python src\main.py
```

---

## Usage

### With Real BLE Hardware (two laptops/devices)

1. **Device A** → click **"Host (Advertise)"**  
   The app starts advertising as `BlueChat` and waits.

2. **Device B** → click **"Join (Scan & Connect)"** → **"Scan"**  
   Find `BlueChat` in the list → **double-click** to connect.

3. Both devices land on the **Chat screen** — start messaging!

4. To **send a file**: click the 📎 button, pick any file. A progress bar shows transfer status.

### Without BLE Hardware (Simulation Mode)

Run two terminals on the **same machine**:

```bash
# Terminal 1
python -m src.main
# Click → Host

# Terminal 2  
python -m src.main
# Click → Join → "Connect to Simulation (localhost)"
```

Both windows will connect over TCP and you can test all features.

---

## Project Structure

```
bluechat/
├── src/
│   ├── main.py          # Entry point
│   ├── protocol.py      # Packet structures & serialization
│   ├── ble_server.py    # BLE Peripheral (Host) role
│   ├── ble_client.py    # BLE Central (Join) role
│   └── ui/
│       └── app_window.py  # Tkinter UI (all screens)
├── PROTOCOL.md          # Protocol design document
├── requirements.txt
└── README.md
```

---

## Protocol Summary

All data is serialized as:
```
[1B type][4B length][N bytes JSON payload]
```
Wrapped in a 4-byte length-prefixed TCP/BLE stream frame.

See [PROTOCOL.md](PROTOCOL.md) for full byte-level specification.

---

## Demo Video Checklist

- [ ] Device A hosts, Device B scans and connects  
- [ ] Send a text message (show timestamps + ✓✓ receipt)  
- [ ] Send a file and watch the progress bar  
- [ ] Disconnect and reconnect

---

## Libraries Used

| Library | Purpose |
|---|---|
| `bleak` | BLE Central (scan & connect) |
| `bless` | BLE Peripheral (advertise & serve) |
| `tkinter` | Cross-platform GUI |
| `asyncio` | Async BLE event loop |
| `threading` | Background BLE thread |

---

*Made for CNDC Assignment — BSCS-6B, SZABIST Islamabad*
