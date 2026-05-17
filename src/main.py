"""
BlueChat - Bluetooth Messaging App
CNDC BSCS-6B SZABIST-ISB Assignment
Option C: Python + bleak (BLE)
"""

import asyncio
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import sys
import os

# Add parent dir to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.ble_server import BLEServer
from src.ble_client import BLEClient
from src.ui.app_window import AppWindow


def main():
    root = tk.Tk()
    root.title("BlueChat")
    root.geometry("420x750")
    root.resizable(False, False)
    root.configure(bg="#0f0f0f")

    # Set icon if available
    try:
        root.iconbitmap("assets/icon.ico")
    except:
        pass

    app = AppWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
