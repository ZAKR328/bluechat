"""
AppWindow — Main UI Controller
Manages Devices screen and Chat screen, wires BLE backend to UI.
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import threading
import time
import math
import os
import uuid

from src.protocol import (
    make_text_packet, make_file_meta_packet, make_file_chunk_packet, CHUNK_SIZE
)
from src.ble_server import BLEServer
from src.ble_client import BLEClient


# ─── Color Palette ────────────────────────────────────────────────────────────
BG         = "#0e1117"
BG2        = "#161b22"
BG3        = "#1c2128"
ACCENT     = "#25d366"       # WhatsApp green
ACCENT2    = "#128c7e"
SENT_BG    = "#005c4b"
RECV_BG    = "#1f2c34"
TEXT_WHITE = "#e9edef"
TEXT_GREY  = "#8696a0"
RED        = "#ef4444"
BLUE       = "#3b82f6"
FONT_MAIN  = ("Segoe UI", 10)
FONT_BOLD  = ("Segoe UI", 10, "bold")
FONT_SMALL = ("Segoe UI", 8)
FONT_TITLE = ("Segoe UI", 14, "bold")


class AppWindow:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.configure(bg=BG)
        self._setup_styles()

        self._role = None          # "server" or "client"
        self._connected = False
        self._peer_name = ""
        self._messages = []        # list of msg dicts
        self._acked_ids = set()
        self._incoming_files = {}  # file_id -> {meta, progress}

        self._server: BLEServer = None
        self._client: BLEClient = None

        self._current_frame = None
        self._show_role_screen()

    # ─── Styles ──────────────────────────────────────────────────────────────

    def _setup_styles(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TButton",
            background=ACCENT, foreground="black",
            font=FONT_BOLD, borderwidth=0, relief="flat",
            padding=(12, 8))
        style.map("TButton",
            background=[("active", ACCENT2), ("disabled", "#2d3748")])
        style.configure("Red.TButton",
            background=RED, foreground="white")
        style.map("Red.TButton",
            background=[("active", "#dc2626")])
        style.configure("TEntry",
            fieldbackground=BG3, foreground=TEXT_WHITE,
            insertcolor=TEXT_WHITE, borderwidth=0, relief="flat")
        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=BG, foreground=TEXT_WHITE)
        style.configure("Horizontal.TProgressbar",
            background=ACCENT, troughcolor=BG3, borderwidth=0)

    # ─── Screen Switcher ─────────────────────────────────────────────────────

    def _clear(self):
        if self._current_frame:
            self._current_frame.destroy()

    def _show_role_screen(self):
        self._clear()
        frame = tk.Frame(self.root, bg=BG)
        frame.pack(fill="both", expand=True)
        self._current_frame = frame

        # Logo area
        logo_frame = tk.Frame(frame, bg=BG)
        logo_frame.pack(pady=(80, 20))

        # Draw a simple BT icon with canvas
        canvas = tk.Canvas(logo_frame, width=80, height=80, bg=BG, highlightthickness=0)
        canvas.pack()
        canvas.create_oval(5, 5, 75, 75, fill=ACCENT, outline="")
        canvas.create_text(40, 40, text="🔵", font=("Segoe UI Emoji", 30))

        tk.Label(frame, text="BlueChat", font=("Segoe UI", 24, "bold"),
                 bg=BG, fg=TEXT_WHITE).pack()
        tk.Label(frame, text="Bluetooth P2P Messenger", font=FONT_MAIN,
                 bg=BG, fg=TEXT_GREY).pack(pady=(4, 0))

        # Role selection
        card = tk.Frame(frame, bg=BG2, padx=24, pady=24)
        card.pack(padx=32, pady=40, fill="x")

        tk.Label(card, text="Choose your role", font=FONT_BOLD,
                 bg=BG2, fg=TEXT_WHITE).pack(pady=(0, 16))

        tk.Label(card, text="Run this app on BOTH devices.\nOne device = Host, other = Join.",
                 font=FONT_SMALL, bg=BG2, fg=TEXT_GREY, justify="center").pack(pady=(0, 16))

        btn_host = tk.Button(card, text="📡  Host (Advertise)",
            bg=ACCENT, fg="black", font=FONT_BOLD,
            relief="flat", cursor="hand2", pady=10,
            command=self._start_as_server)
        btn_host.pack(fill="x", pady=4)

        btn_join = tk.Button(card, text="🔍  Join (Scan & Connect)",
            bg=BG3, fg=TEXT_WHITE, font=FONT_BOLD,
            relief="flat", cursor="hand2", pady=10,
            command=self._show_scan_screen)
        btn_join.pack(fill="x", pady=4)

        # Simulation note
        tk.Label(frame, text="No BLE hardware? Use Simulation mode.\nRun Host on one terminal, Join on another.",
                 font=FONT_SMALL, bg=BG, fg=TEXT_GREY, justify="center").pack(pady=8)

    def _start_as_server(self):
        self._role = "server"
        self._server = BLEServer(
            on_message=self._on_recv_message,
            on_file_chunk=self._on_recv_file_chunk,
            on_connected=self._on_connected,
            on_disconnected=self._on_disconnected,
            on_ack=self._on_ack
        )
        self._server.start()
        self._show_waiting_screen()

    def _show_waiting_screen(self):
        self._clear()
        frame = tk.Frame(self.root, bg=BG)
        frame.pack(fill="both", expand=True)
        self._current_frame = frame

        tk.Label(frame, text="📡 Hosting…", font=FONT_TITLE, bg=BG, fg=ACCENT).pack(pady=(80, 8))
        tk.Label(frame, text="Advertising as 'BlueChat'\nWaiting for peer to connect…",
                 font=FONT_MAIN, bg=BG, fg=TEXT_GREY, justify="center").pack()

        # Animated dots
        self._dot_label = tk.Label(frame, text="●  ○  ○", font=("Segoe UI", 16),
                                    bg=BG, fg=ACCENT)
        self._dot_label.pack(pady=24)
        self._animate_dots(0)

        tk.Button(frame, text="Cancel", bg=BG3, fg=TEXT_WHITE,
                  font=FONT_MAIN, relief="flat", pady=8, cursor="hand2",
                  command=self._back_to_role).pack(pady=16)

        self._status_label = tk.Label(frame, text="", font=FONT_SMALL, bg=BG, fg=TEXT_GREY)
        self._status_label.pack()

    def _animate_dots(self, step):
        if not self._connected and self._current_frame:
            patterns = ["●  ○  ○", "○  ●  ○", "○  ○  ●"]
            try:
                self._dot_label.config(text=patterns[step % 3])
            except:
                return
            self.root.after(500, lambda: self._animate_dots(step + 1))

    def _show_scan_screen(self):
        self._role = "client"
        self._clear()
        frame = tk.Frame(self.root, bg=BG)
        frame.pack(fill="both", expand=True)
        self._current_frame = frame

        # Header
        hdr = tk.Frame(frame, bg=BG2, pady=14)
        hdr.pack(fill="x")
        tk.Button(hdr, text="←", bg=BG2, fg=TEXT_WHITE, font=("Segoe UI", 14),
                  relief="flat", cursor="hand2",
                  command=self._back_to_role).pack(side="left", padx=12)
        tk.Label(hdr, text="Nearby Devices", font=FONT_BOLD,
                 bg=BG2, fg=TEXT_WHITE).pack(side="left")

        # Status
        self._scan_status = tk.Label(frame, text="Tap Scan to find devices",
                                      font=FONT_SMALL, bg=BG, fg=TEXT_GREY)
        self._scan_status.pack(pady=8)

        # Device list
        list_frame = tk.Frame(frame, bg=BG)
        list_frame.pack(fill="both", expand=True, padx=16)

        self._device_listbox = tk.Listbox(
            list_frame, bg=BG2, fg=TEXT_WHITE,
            font=FONT_MAIN, selectbackground=ACCENT2,
            selectforeground="white", borderwidth=0,
            highlightthickness=0, relief="flat",
            activestyle="none", cursor="hand2"
        )
        self._device_listbox.pack(fill="both", expand=True)
        self._device_listbox.bind("<Double-Button-1>", self._on_device_select)

        self._devices_data = []

        # Simulation mode option
        sim_frame = tk.Frame(frame, bg=BG, pady=8)
        sim_frame.pack(fill="x", padx=16)
        tk.Label(sim_frame, text="── or ──", bg=BG, fg=TEXT_GREY, font=FONT_SMALL).pack()
        tk.Button(sim_frame, text="🖥  Connect to Simulation (localhost)",
                  bg=BG3, fg=TEXT_WHITE, font=FONT_SMALL,
                  relief="flat", cursor="hand2", pady=6,
                  command=self._connect_simulation).pack(fill="x", pady=4)

        # Buttons
        btn_frame = tk.Frame(frame, bg=BG, pady=12)
        btn_frame.pack(fill="x", padx=16)
        self._scan_btn = tk.Button(btn_frame, text="🔍  Scan",
            bg=ACCENT, fg="black", font=FONT_BOLD,
            relief="flat", cursor="hand2", pady=10,
            command=self._do_scan)
        self._scan_btn.pack(fill="x")

        # Init client
        self._client = BLEClient(
            on_message=self._on_recv_message,
            on_file_chunk=self._on_recv_file_chunk,
            on_connected=self._on_connected,
            on_disconnected=self._on_disconnected,
            on_ack=self._on_ack,
            on_devices_found=self._on_devices_found
        )
        self._client.start()

    def _do_scan(self):
        self._scan_status.config(text="Scanning…", fg=ACCENT)
        self._scan_btn.config(state="disabled")
        self._device_listbox.delete(0, "end")
        self._devices_data = []
        self._client.scan()
        self.root.after(6000, lambda: self._scan_btn.config(state="normal"))

    def _on_devices_found(self, devices):
        self.root.after(0, lambda: self._populate_devices(devices))

    def _populate_devices(self, devices):
        self._devices_data = devices
        self._device_listbox.delete(0, "end")
        if not devices:
            self._scan_status.config(text="No devices found. Try Simulation mode.", fg=RED)
            return
        self._scan_status.config(text=f"Found {len(devices)} device(s). Double-click to connect.", fg=ACCENT)
        for d in devices:
            name = d.get("name") or "Unknown"
            addr = d.get("address", "")
            self._device_listbox.insert("end", f"  🔵  {name}   ({addr})")

    def _on_device_select(self, event):
        sel = self._device_listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        device = self._devices_data[idx]
        self._scan_status.config(text=f"Connecting to {device['name']}…", fg=ACCENT)
        self._peer_name = device.get("name", "Peer")
        self._client.connect_to(device["address"])

    def _connect_simulation(self):
        self._peer_name = "Simulation Peer"
        self._client.connect_simulation()

    # ─── Chat Screen ─────────────────────────────────────────────────────────

    def _show_chat_screen(self, peer: str):
        self._clear()
        frame = tk.Frame(self.root, bg=BG)
        frame.pack(fill="both", expand=True)
        self._current_frame = frame

        # ── Header ──
        hdr = tk.Frame(frame, bg=BG2, pady=10)
        hdr.pack(fill="x")

        tk.Label(hdr, text="●", font=("Segoe UI", 18), bg=BG2, fg=ACCENT).pack(side="left", padx=(10, 6))
        left = tk.Frame(hdr, bg=BG2)
        left.pack(side="left")
        tk.Label(left, text=peer, font=FONT_BOLD, bg=BG2, fg=TEXT_WHITE).pack(anchor="w")
        self._status_badge = tk.Label(left, text="Connected", font=FONT_SMALL, bg=BG2, fg=ACCENT)
        self._status_badge.pack(anchor="w")

        tk.Button(hdr, text="✕", bg=BG2, fg=RED, font=("Segoe UI", 12),
                  relief="flat", cursor="hand2",
                  command=self._disconnect_and_back).pack(side="right", padx=10)

        # ── Message list ──
        msg_frame = tk.Frame(frame, bg=BG)
        msg_frame.pack(fill="both", expand=True)

        self._canvas = tk.Canvas(msg_frame, bg=BG, highlightthickness=0, bd=0)
        scrollbar = tk.Scrollbar(msg_frame, orient="vertical", command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self._canvas.pack(side="left", fill="both", expand=True)

        self._msg_inner = tk.Frame(self._canvas, bg=BG)
        self._canvas_window = self._canvas.create_window((0, 0), window=self._msg_inner, anchor="nw")
        self._msg_inner.bind("<Configure>", self._on_msg_frame_configure)
        self._canvas.bind("<Configure>", self._on_canvas_configure)
        self._canvas.bind("<MouseWheel>", lambda e: self._canvas.yview_scroll(-1*(e.delta//120), "units"))

        # ── File progress area ──
        self._progress_frame = tk.Frame(frame, bg=BG2)
        self._progress_bar = ttk.Progressbar(self._progress_frame, mode="determinate",
                                              style="Horizontal.TProgressbar")
        self._progress_label = tk.Label(self._progress_frame, text="", font=FONT_SMALL,
                                         bg=BG2, fg=TEXT_GREY)
        self._progress_bar.pack(fill="x", padx=12, pady=(8, 2))
        self._progress_label.pack(pady=(0, 6))
        # Hidden until file transfer starts
        self._progress_visible = False

        # ── Input bar ──
        input_bar = tk.Frame(frame, bg=BG2, pady=8)
        input_bar.pack(fill="x", side="bottom")

        tk.Button(input_bar, text="📎", font=("Segoe UI", 14),
                  bg=BG2, fg=TEXT_WHITE, relief="flat", cursor="hand2",
                  command=self._pick_file).pack(side="left", padx=(8, 4))

        self._text_input = tk.Text(input_bar, height=2, bg=BG3, fg=TEXT_WHITE,
                                    font=FONT_MAIN, relief="flat", wrap="word",
                                    insertbackground=TEXT_WHITE, bd=0,
                                    padx=8, pady=6)
        self._text_input.pack(side="left", fill="x", expand=True, padx=4)
        self._text_input.bind("<Return>", self._on_enter_key)
        self._text_input.bind("<Shift-Return>", lambda e: None)

        tk.Button(input_bar, text="➤", font=("Segoe UI", 14),
                  bg=ACCENT, fg="black", relief="flat", cursor="hand2",
                  padx=10, pady=6,
                  command=self._send_text).pack(side="right", padx=(4, 8))

        # Replay buffered messages
        for msg in self._messages:
            self._render_message(msg)
        self._scroll_bottom()

    def _on_msg_frame_configure(self, event):
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        self._canvas.itemconfig(self._canvas_window, width=event.width)

    def _scroll_bottom(self):
        self.root.after(50, lambda: self._canvas.yview_moveto(1.0))

    # ─── Message Rendering ───────────────────────────────────────────────────

    def _render_message(self, msg: dict):
        sent = msg.get("sent", False)
        text = msg.get("text", "")
        ts   = msg.get("ts", 0)
        mid  = msg.get("id", "")
        ack  = msg.get("acked", False)
        is_file = msg.get("is_file", False)

        row = tk.Frame(self._msg_inner, bg=BG)
        row.pack(fill="x", padx=8, pady=3)

        bubble_bg = SENT_BG if sent else RECV_BG
        align = "e" if sent else "w"

        bubble = tk.Frame(row, bg=bubble_bg, padx=10, pady=6)
        bubble.pack(anchor=align, padx=(40 if sent else 0, 0 if sent else 40))

        icon = "📎 " if is_file else ""
        tk.Label(bubble, text=icon + text, bg=bubble_bg, fg=TEXT_WHITE,
                 font=FONT_MAIN, wraplength=240, justify="left").pack(anchor="w")

        # Timestamp + receipt
        time_str = time.strftime("%H:%M", time.localtime(ts)) if ts else ""
        receipt = ""
        if sent:
            receipt = " ✓✓" if (ack or mid in self._acked_ids) else " ✓"
        meta_text = time_str + receipt
        meta_lbl = tk.Label(bubble, text=meta_text, bg=bubble_bg,
                             fg=TEXT_GREY, font=FONT_SMALL)
        meta_lbl.pack(anchor="e")

        # Store reference for ACK update
        if sent and mid:
            msg["_receipt_label"] = meta_lbl

    def _update_ack_label(self, msg_id: str):
        for msg in self._messages:
            if msg.get("id") == msg_id and msg.get("sent"):
                lbl = msg.get("_receipt_label")
                if lbl:
                    try:
                        ts = msg.get("ts", 0)
                        time_str = time.strftime("%H:%M", time.localtime(ts)) if ts else ""
                        lbl.config(text=time_str + " ✓✓")
                    except:
                        pass
                break

    # ─── Progress Bar ────────────────────────────────────────────────────────

    def _show_progress(self, label: str, pct: float):
        if not self._progress_visible:
            self._progress_frame.pack(fill="x", before=self._current_frame.winfo_children()[-1])
            self._progress_visible = True
        self._progress_bar["value"] = pct
        self._progress_label.config(text=f"{label}  {pct:.0f}%")

    def _hide_progress(self):
        if self._progress_visible:
            self._progress_frame.pack_forget()
            self._progress_visible = False

    # ─── Send Logic ──────────────────────────────────────────────────────────

    def _on_enter_key(self, event):
        if not event.state & 1:   # Shift not held
            self._send_text()
            return "break"

    def _send_text(self):
        text = self._text_input.get("1.0", "end").strip()
        if not text or not self._connected:
            return
        self._text_input.delete("1.0", "end")

        mid = str(uuid.uuid4())
        packet = make_text_packet(text, mid)
        self._do_send(packet)

        msg = {"id": mid, "text": text, "ts": int(time.time()), "sent": True}
        self._messages.append(msg)
        self._render_message(msg)
        self._scroll_bottom()

    def _pick_file(self):
        if not self._connected:
            messagebox.showwarning("Not Connected", "Connect to a device first.")
            return
        path = filedialog.askopenfilename(title="Select file to send")
        if not path:
            return
        threading.Thread(target=self._send_file, args=(path,), daemon=True).start()

    def _send_file(self, path: str):
        filename = os.path.basename(path)
        file_id = str(uuid.uuid4())
        with open(path, "rb") as f:
            data = f.read()
        total_size = len(data)
        chunks = [data[i:i+CHUNK_SIZE] for i in range(0, len(data), CHUNK_SIZE)]
        total_chunks = len(chunks)

        # Send meta
        meta_pkt = make_file_meta_packet(filename, total_size, total_chunks, file_id)
        self._do_send(meta_pkt)

        # Show progress
        self.root.after(0, lambda: self._show_progress(f"Sending {filename}", 0))

        for idx, chunk in enumerate(chunks):
            pkt = make_file_chunk_packet(file_id, idx, total_chunks, chunk)
            self._do_send(pkt)
            pct = (idx + 1) / total_chunks * 100
            self.root.after(0, lambda p=pct: self._show_progress(f"Sending {filename}", p))
            time.sleep(0.05)   # Rate limiting for BLE

        self.root.after(0, self._hide_progress)
        msg = {"id": file_id, "text": f"📎 Sent: {filename}", "ts": int(time.time()),
               "sent": True, "is_file": True}
        self._messages.append(msg)
        self.root.after(0, lambda: (self._render_message(msg), self._scroll_bottom()))

    def _do_send(self, packet: bytes):
        if self._role == "server" and self._server:
            self._server.send_data(packet)
        elif self._role == "client" and self._client:
            self._client.send_data(packet)

    # ─── BLE Callbacks (called from background thread) ────────────────────────

    def _on_connected(self, peer: str):
        self._connected = True
        self._peer_name = peer or "Peer"
        self.root.after(0, lambda: self._show_chat_screen(self._peer_name))

    def _on_disconnected(self):
        self._connected = False
        def _upd():
            try:
                self._status_badge.config(text="Disconnected", fg=RED)
            except:
                pass
        self.root.after(0, _upd)

    def _on_recv_message(self, payload: dict):
        msg = {
            "id": payload.get("id", ""),
            "text": payload.get("text", ""),
            "ts": payload.get("ts", int(time.time())),
            "sent": False,
            "is_file": payload.get("is_file", False)
        }
        self._messages.append(msg)
        self.root.after(0, lambda: (self._render_message(msg), self._scroll_bottom()))

    def _on_recv_file_chunk(self, meta: dict, chunk_data, received: int, total: int):
        filename = meta.get("filename", "file")
        pct = received / total * 100 if total else 0
        label = f"Receiving {filename}"
        self.root.after(0, lambda: self._show_progress(label, pct))
        if received == total:
            self.root.after(500, self._hide_progress)

    def _on_ack(self, msg_id: str):
        self._acked_ids.add(msg_id)
        self.root.after(0, lambda: self._update_ack_label(msg_id))

    # ─── Navigation ──────────────────────────────────────────────────────────

    def _back_to_role(self):
        if self._server:
            self._server.stop()
            self._server = None
        if self._client:
            self._client.stop()
            self._client = None
        self._connected = False
        self._messages = []
        self._show_role_screen()

    def _disconnect_and_back(self):
        self._back_to_role()
