from __future__ import annotations

import json
import ctypes
import hashlib
import hmac
import math
import os
import queue
import re
import sys
import threading
import time
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any
from ctypes import wintypes

from pynput import keyboard, mouse
from pynput.keyboard import Key, KeyCode


APP_TITLE = "Macro Studio"
SCHEMA_VERSION = 3
DEFAULT_SHORTCUTS = {
    "record": "Ctrl+Alt+R",
    "stop": "Ctrl+Alt+T",
    "play": "Ctrl+Alt+P",
    "pause": "Ctrl+Alt+J",
    "save": "Ctrl+Alt+S",
    "emergency": "Ctrl+Shift+F12",
}

user32 = ctypes.WinDLL("user32", use_last_error=True)
GA_ROOTOWNER = 3
SW_RESTORE = 9


class RECT(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG), ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [EnumWindowsProc, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
def resource_path(relative_path: str) -> Path:
    bundle_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return bundle_root / relative_path


def key_to_name(key: Key | KeyCode) -> str:
    if isinstance(key, KeyCode):
        return f"char:{key.char}" if key.char is not None else f"vk:{key.vk}"
    return f"key:{key.name}"


def name_to_key(value: str) -> Key | KeyCode:
    kind, _, payload = value.partition(":")
    if kind == "char":
        return KeyCode.from_char(payload)
    if kind == "vk":
        return KeyCode.from_vk(int(payload))
    if kind == "key" and hasattr(Key, payload):
        return getattr(Key, payload)
    raise ValueError(f"Tombol tidak dikenal: {value}")


@dataclass
class MacroEvent:
    at: float
    action: str
    data: dict[str, Any]


@dataclass
class TargetWindow:
    hwnd: int
    pid: int
    title: str

    @property
    def label(self) -> str:
        return f"{self.title}  ·  PID {self.pid}"


def visible_windows(excluded_pid: int) -> list[TargetWindow]:
    found: list[TargetWindow] = []

    @EnumWindowsProc
    def collect(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        size = user32.GetWindowTextLengthW(hwnd)
        if size <= 0:
            return True
        title_buffer = ctypes.create_unicode_buffer(size + 1)
        user32.GetWindowTextW(hwnd, title_buffer, size + 1)
        title = title_buffer.value.strip()
        if not title:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value != excluded_pid:
            found.append(TargetWindow(int(hwnd), int(pid.value), title))
        return True

    user32.EnumWindows(collect, 0)
    found.sort(key=lambda item: item.title.casefold())
    return found


class MacroRecorderApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Macro Studio")
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        window_width = min(1280, max(820, screen_width - 48))
        window_height = min(820, max(560, screen_height - 112))
        x = max(0, (screen_width - window_width) // 2)
        y = max(0, (screen_height - window_height) // 2)
        self.root.geometry(f"{window_width}x{window_height}+{x}+{y}")
        self.root.minsize(min(720, window_width), min(500, window_height))
        self.root.configure(bg="#0d0e15")
        self.logo_source = tk.PhotoImage(file=str(resource_path("assets/aemeath-logo.png")))
        self.logo_image = self.logo_source.subsample(2, 2)
        self.root.iconphoto(True, self.logo_image)

        self.events: list[MacroEvent] = []
        self.event_lock = threading.Lock()
        self.record_started = 0.0
        self.last_move_at = 0.0
        self.last_move: tuple[int, int] | None = None
        self.mouse_listener: mouse.Listener | None = None
        self.keyboard_listener: keyboard.Listener | None = None
        self.hotkey_listener: keyboard.GlobalHotKeys | None = None
        self.ui_queue: queue.Queue[tuple[Any, tuple[Any, ...]]] = queue.Queue()
        self.play_thread: threading.Thread | None = None
        self.stop_event = threading.Event()
        self.pause_event = threading.Event()
        self.pause_event.set()
        self.state = "idle"
        self.current_path: Path | None = None
        self.macro_target_title: str | None = None
        self.targets: list[TargetWindow] = []
        self.target_by_label: dict[str, TargetWindow] = {}
        self.target_var = tk.StringVar(value="")
        self.target_hint = tk.StringVar(value="Pilih aplikasi yang akan menerima macro.")
        self.active_target_hwnd: int | None = None
        self._focus_attempts = 0
        self.coordinate_space = "window_relative"
        self.playback_speed = 1.0
        self.repeat_count = tk.IntVar(value=self._load_repeat_count())
        self.playback_repeat_count = self.repeat_count.get()
        self.speed = tk.DoubleVar(value=1.0)
        self.playback_cycle_text = tk.StringVar(value="Putaran —")
        self.mini_activity_text = tk.StringVar(value="Siap")
        self.status = tk.StringVar(value="Siap. Pilih Rekam untuk mulai.")
        self.count = tk.StringVar(value="0 aksi")
        self.file_label = tk.StringVar(value="Belum ada file dibuka")
        self.target_state_text = tk.StringVar(value="Pilih jendela target")
        self.target_state_color = "#efbb58"
        self.shortcuts = self._load_shortcuts()
        self.mini_window: tk.Toplevel | None = None
        self.mini_status: tk.Label | None = None
        self.mini_target: tk.Label | None = None
        self.mini_cycle: tk.Label | None = None
        self.mini_progress: ttk.Progressbar | None = None
        self.mini_buttons: dict[str, ttk.Button] = {}
        self._mini_auto_restore = False
        self._mini_drag_anchor: tuple[int, int] | None = None

        self._style()
        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(20, self._drain_ui_queue)
        self.root.after(400, self._refresh_target_status)

    def _style(self) -> None:
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", background="#0d0e15")
        style.configure("Panel.TFrame", background="#141722")
        style.configure("Inset.TFrame", background="#1c1f2e")
        style.configure("TLabel", background="#0d0e15", foreground="#f4f3f8", font=("Segoe UI", 10))
        style.configure("Muted.TLabel", background="#0d0e15", foreground="#a4a7b8", font=("Segoe UI", 9))
        style.configure("Panel.TLabel", background="#141722", foreground="#f4f3f8", font=("Segoe UI", 10))
        style.configure("Inset.TLabel", background="#1c1f2e", foreground="#f4f3f8", font=("Segoe UI", 9))
        style.configure("Title.TLabel", background="#0d0e15", foreground="#faf9fc", font=("Segoe UI", 21, "bold"))
        style.configure("TButton", font=("Segoe UI", 9, "bold"), padding=(9, 7), background="#1c1f2e", foreground="#ecebf2", bordercolor="#303448", focusthickness=0)
        style.map("TButton", background=[("active", "#292d40"), ("disabled", "#222431")], foreground=[("disabled", "#777b8e")])
        style.configure("Accent.TButton", background="#8b5cf6", foreground="white", bordercolor="#8b5cf6")
        style.map("Accent.TButton", background=[("active", "#7447dd"), ("disabled", "#463866")])
        style.configure("Record.TButton", background="#ff2e63", foreground="white", bordercolor="#ff2e63", padding=(10, 10))
        style.map("Record.TButton", background=[("active", "#e52355"), ("disabled", "#65263b")])
        style.configure("Danger.TButton", background="#291923", foreground="#ff7b97", bordercolor="#623047")
        style.map("Danger.TButton", background=[("active", "#40202f")])
        style.configure("Mini.TButton", font=("Segoe UI Symbol", 10, "bold"), padding=(5, 3), background="#202333", foreground="#f3f1f8", bordercolor="#303448")
        style.map("Mini.TButton", background=[("active", "#392d5d"), ("disabled", "#202333")], foreground=[("disabled", "#777583")])
        style.configure("Horizontal.TProgressbar", background="#8b5cf6", troughcolor="#303448", bordercolor="#303448")
        style.configure("TCombobox", fieldbackground="#1c1f2e", background="#1c1f2e", foreground="#f3f1f8", arrowcolor="#a4a7b8", padding=5)
        style.map("TCombobox", fieldbackground=[("readonly", "#1c1f2e")], foreground=[("readonly", "#f3f1f8")])
        style.configure("TSpinbox", fieldbackground="#1c1f2e", background="#1c1f2e", foreground="#f3f1f8", arrowcolor="#a4a7b8", bordercolor="#303448", padding=5)
        style.configure("Vertical.TScrollbar", background="#202333", troughcolor="#141722", bordercolor="#141722", arrowcolor="#a4a7b8")
        style.configure("Action.Treeview", background="#141722", fieldbackground="#141722", foreground="#e6e4ec", rowheight=31, font=("Segoe UI", 9), borderwidth=0)
        style.configure("Action.Treeview.Heading", background="#1c1f2e", foreground="#aeb1c1", font=("Segoe UI", 9, "bold"), padding=(8, 9), relief="flat")
        style.map("Action.Treeview", background=[("selected", "#392d5d")], foreground=[("selected", "#f5f1ff")])

    def _build_ui(self) -> None:
        menu = tk.Menu(self.root, tearoff=False)
        file_menu = tk.Menu(menu, tearoff=False)
        file_menu.add_command(label="Rekaman baru", command=self.start_recording, accelerator="Ctrl+N")
        file_menu.add_command(label="Buka macro…", command=self.open_file, accelerator="Ctrl+O")
        file_menu.add_command(label="Simpan", command=self.save_file, accelerator="Ctrl+S")
        file_menu.add_separator()
        file_menu.add_command(label="Keluar", command=self.close)
        menu.add_cascade(label="Berkas", menu=file_menu)
        settings_menu = tk.Menu(menu, tearoff=False)
        settings_menu.add_command(label="Shortcut & playback…", command=self.open_shortcut_settings)
        menu.add_cascade(label="Pengaturan", menu=settings_menu)
        self.root.configure(menu=menu)
        self.root.bind_all("<Control-n>", lambda _event: self.start_recording())
        self.root.bind_all("<Control-o>", lambda _event: self.open_file())
        self.root.bind_all("<Control-s>", lambda _event: self.save_file())

        outer = ttk.Frame(self.root, padding=(16, 12, 16, 10))
        outer.pack(fill="both", expand=True)
        heading = ttk.Frame(outer)
        heading.pack(fill="x", pady=(0, 10))
        identity = ttk.Frame(heading)
        identity.pack(side="left", anchor="w")
        logo_wrap = tk.Frame(identity, bg="#1c1f2e", highlightthickness=1, highlightbackground="#34384d")
        logo_wrap.pack(side="left", padx=(0, 12))
        tk.Label(logo_wrap, image=self.logo_image, bg="#1c1f2e").pack(padx=5, pady=5)
        title_group = ttk.Frame(identity)
        title_group.pack(side="left", anchor="w")
        ttk.Label(title_group, text="Macro Studio", style="Title.TLabel").pack(anchor="w")
        ttk.Label(title_group, text="Perekam macro desktop · Rekam, tinjau, dan putar ulang.", style="Muted.TLabel").pack(anchor="w", pady=(4, 0))
        brand_art = tk.Canvas(heading, width=106, height=36, bg="#0d0e15", highlightthickness=0)
        brand_art.pack(side="right", padx=(12, 6))
        brand_art.create_line(4, 27, 24, 27, 36, 17, 57, 17, 71, 8, 101, 8, fill="#514174", width=2, smooth=True)
        for x, y, color, radius in ((8, 27, "#8b5cf6", 3), (36, 17, "#8b5cf6", 4), (71, 8, "#10b981", 3), (99, 8, "#ffb800", 3)):
            brand_art.create_oval(x-radius, y-radius, x+radius, y+radius, fill=color, outline="")
        self.state_badge = tk.Label(heading, text="● SIAP", bg="#123027", fg="#10b981", font=("Segoe UI", 9, "bold"), padx=11, pady=7)
        self.state_badge.pack(side="right", anchor="center", padx=(10, 4))
        body = ttk.Frame(outer)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=4, minsize=305)
        body.columnconfigure(1, weight=7, minsize=390)
        body.rowconfigure(0, weight=1)

        left = ttk.Frame(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        right = ttk.Frame(body)
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        right.rowconfigure(0, weight=1)
        right.columnconfigure(0, weight=1)

        control = ttk.Frame(left, style="Panel.TFrame", padding=12)
        control.pack(fill="x", pady=(0, 8))
        for column in range(3):
            control.columnconfigure(column, weight=1, uniform="ctrl")
        self.record_button = ttk.Button(control, text="●  REKAM", style="Record.TButton", command=self.start_recording)
        self.record_button.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 8))
        self.stop_button = ttk.Button(control, text="■ Stop", command=self.stop_macro, state="disabled")
        self.stop_button.grid(row=1, column=0, sticky="ew", padx=(0, 4))
        self.play_button = ttk.Button(control, text="▶ Putar", style="Accent.TButton", command=self.start_playback, state="disabled")
        self.play_button.grid(row=1, column=1, sticky="ew", padx=4)
        self.pause_button = ttk.Button(control, text="Ⅱ Jeda", command=self.toggle_pause, state="disabled")
        self.pause_button.grid(row=1, column=2, sticky="ew", padx=(4, 0))
        ttk.Separator(control).grid(row=2, column=0, columnspan=3, sticky="ew", pady=9)
        self.emergency_button = ttk.Button(control, text="! Hentikan darurat", style="Danger.TButton", command=self.emergency_stop, state="disabled")
        self.emergency_button.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(0, 7))
        ttk.Button(control, text="Buka macro", command=self.open_file).grid(row=4, column=0, sticky="ew", padx=(0, 4), pady=(0, 5))
        ttk.Button(control, text="Simpan", command=self.save_file).grid(row=4, column=1, sticky="ew", padx=4, pady=(0, 5))
        ttk.Button(control, text="Mode mini", command=self.enter_mini_mode).grid(row=4, column=2, sticky="ew", padx=(4, 0), pady=(0, 5))
        ttk.Button(control, text="Pengaturan", command=self.open_shortcut_settings).grid(row=5, column=0, columnspan=3, sticky="ew")

        targetbar = ttk.Frame(left, style="Panel.TFrame", padding=12)
        targetbar.pack(fill="x", pady=(0, 8))
        ttk.Label(targetbar, text="JENDELA TARGET", style="Panel.TLabel", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 7))
        target_row = ttk.Frame(targetbar, style="Panel.TFrame")
        target_row.pack(fill="x")
        self.target_box = ttk.Combobox(target_row, textvariable=self.target_var, state="readonly")
        self.target_box.pack(side="left", fill="x", expand=True)
        self.target_box.bind("<<ComboboxSelected>>", lambda _event: self._update_target_status())
        self.refresh_target_button = ttk.Button(target_row, text="↻", width=3, command=self.refresh_windows)
        self.refresh_target_button.pack(side="left", padx=(6, 0))
        self.target_status_label = tk.Label(targetbar, textvariable=self.target_state_text, bg="#141722", fg=self.target_state_color, font=("Segoe UI", 8, "bold"), anchor="w", wraplength=320)
        self.target_status_label.pack(fill="x", pady=(7, 0))

        speed_panel = ttk.Frame(left, style="Panel.TFrame", padding=12)
        speed_panel.pack(fill="x", pady=(0, 8))
        ttk.Label(speed_panel, text="KECEPATAN PLAYBACK", style="Panel.TLabel", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 7))
        speed_row = ttk.Frame(speed_panel, style="Panel.TFrame")
        speed_row.pack(fill="x")
        for column in range(4):
            speed_row.columnconfigure(column, weight=1, uniform="speed")
        self.speed_buttons = []
        for column, value in enumerate((0.5, 1.0, 1.5, 2.0)):
            button = ttk.Button(speed_row, text=f"{value:.1f}×", command=lambda selected=value: self._set_speed(selected))
            button.grid(row=0, column=column, sticky="ew", padx=(0 if column == 0 else 3, 0 if column == 3 else 3))
            self.speed_buttons.append((button, value))
        speed_custom = ttk.Frame(speed_panel, style="Panel.TFrame")
        speed_custom.pack(fill="x", pady=(8, 0))
        ttk.Label(speed_custom, text="Kustom", style="Muted.TLabel").pack(side="left")
        self.speed_box = ttk.Combobox(speed_custom, textvariable=self.speed, values=(0.5, 0.75, 1.0, 1.25, 1.5, 2.0), width=7, state="readonly")
        self.speed_box.pack(side="right")
        self.speed_box.bind("<<ComboboxSelected>>", self._speed_selected)
        self._refresh_speed_buttons()

        footer_left = ttk.Frame(left)
        footer_left.pack(fill="both", expand=True)
        ttk.Label(footer_left, text="Shortcut dapat diubah dari Pengaturan", style="Muted.TLabel", wraplength=330).pack(anchor="w", side="bottom", pady=(5, 0))
        self.progress = ttk.Progressbar(footer_left, mode="determinate", maximum=100, style="Horizontal.TProgressbar")
        self.progress.pack(fill="x", side="bottom", pady=(0, 6))

        detail = ttk.Frame(right, style="Panel.TFrame", padding=(12, 11, 12, 10))
        detail.grid(row=0, column=0, sticky="nsew")
        detail.rowconfigure(1, weight=1)
        detail.columnconfigure(0, weight=1)
        list_header = ttk.Frame(detail, style="Panel.TFrame")
        list_header.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(list_header, text="Langkah macro", style="Panel.TLabel", font=("Segoe UI", 11, "bold")).pack(side="left")
        self.delete_button = ttk.Button(list_header, text="Hapus langkah terpilih", style="Danger.TButton", command=self.delete_selected, state="disabled")
        self.delete_button.pack(side="right")
        ttk.Label(list_header, textvariable=self.count, style="Inset.TLabel", padding=(9, 5)).pack(side="right", padx=(0, 8))

        table_frame = ttk.Frame(detail, style="Panel.TFrame")
        table_frame.grid(row=1, column=0, sticky="nsew")
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)
        columns = ("number", "time", "action", "details", "status")
        self.actions = ttk.Treeview(table_frame, columns=columns, show="headings", style="Action.Treeview", selectmode="extended")
        self.actions.heading("number", text="#")
        self.actions.heading("time", text="WAKTU")
        self.actions.heading("action", text="AKSI")
        self.actions.heading("details", text="RINCIAN")
        self.actions.heading("status", text="STATUS")
        self.actions.column("number", width=48, minwidth=42, stretch=False, anchor="center")
        self.actions.column("time", width=86, minwidth=72, stretch=False)
        self.actions.column("action", width=130, minwidth=108, stretch=False)
        self.actions.column("details", width=310, minwidth=120, stretch=True)
        self.actions.column("status", width=84, minwidth=70, stretch=False, anchor="center")
        self.actions.tag_configure("mouse", foreground="#7bb8f4")
        self.actions.tag_configure("keyboard", foreground="#8b68ed")
        self.actions.tag_configure("scroll", foreground="#4bcc95")
        self.actions.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.actions.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.actions.configure(yscrollcommand=scrollbar.set)
        self.empty_state = ttk.Frame(table_frame, style="Panel.TFrame")
        self.empty_state.place(relx=0.5, rely=0.5, anchor="center")
        self.empty_frames = []
        try:
            gif_path = str(resource_path("assets/aemeath-empty.gif"))
            frame_index = 0
            while True:
                frame = tk.PhotoImage(file=gif_path, format=f"gif -index {frame_index}")
                self.empty_frames.append(frame.subsample(2, 2))
                frame_index += 1
        except tk.TclError:
            pass
        self.empty_frame_index = 0
        self.empty_image_label = tk.Label(self.empty_state, image=self.empty_frames[0] if self.empty_frames else "", bg="#141722")
        self.empty_image_label.pack(pady=(0, 7))
        tk.Label(self.empty_state, text="Belum ada langkah macro terekam.", bg="#141722", fg="#f4f3f8", font=("Segoe UI", 11, "bold")).pack()
        tk.Label(self.empty_state, text="Tekan REKAM atau gunakan shortcut Rekam dari Pengaturan.\nAksi mouse dan keyboard akan tampil di sini.", bg="#141722", fg="#a4a7b8", font=("Segoe UI", 9), justify="center").pack(pady=(5, 0))
        self._update_empty_state()
        self.root.after(100, self._animate_empty_state)
        self.actions.bind("<<TreeviewSelect>>", lambda _event: self.delete_button.configure(state="normal" if self.actions.selection() and self.state == "idle" else "disabled"))
        bottom = ttk.Frame(outer)
        bottom.pack(fill="x", pady=(9, 0))
        ttk.Label(bottom, textvariable=self.status, style="Muted.TLabel").pack(side="left", fill="x", expand=True)
        ttk.Label(bottom, textvariable=self.file_label, style="Muted.TLabel").pack(side="right")
        self.log = tk.Text(outer, height=2, bg="#141722", fg="#a4a7b8", insertbackground="#f4f3f8", relief="flat", wrap="word", font=("Consolas", 8), padx=8, pady=5, state="disabled")
        self.log.pack(fill="x", pady=(5, 0))
        ttk.Label(outer, text="Catatan: input keyboard dan koordinat klik tersimpan di macro. Jangan merekam kata sandi atau data pribadi.", style="Muted.TLabel").pack(anchor="w", pady=(4, 0))
        self._log("Siap. Tekan Rekam untuk menangkap aksi mouse dan keyboard.")
        self.refresh_windows()
        self._start_emergency_listener()

    def _set_speed(self, value: float) -> None:
        self.speed.set(float(value))
        self.playback_speed = float(value)
        self._refresh_speed_buttons()

    def _speed_selected(self, _event: Any = None) -> None:
        try:
            self.playback_speed = float(self.speed.get())
        except (TypeError, ValueError):
            self.playback_speed = 1.0
        self._refresh_speed_buttons()

    def _refresh_speed_buttons(self) -> None:
        for button, value in getattr(self, "speed_buttons", []):
            button.configure(style="Accent.TButton" if abs(float(self.speed.get()) - value) < 0.001 else "TButton")

    def _update_empty_state(self) -> None:
        if not hasattr(self, "empty_state"):
            return
        if self.events:
            self.empty_state.place_forget()
        else:
            self.empty_state.place(relx=0.5, rely=0.5, anchor="center")

    def _animate_empty_state(self) -> None:
        if self.empty_frames and hasattr(self, "empty_image_label"):
            self.empty_frame_index = (self.empty_frame_index + 1) % len(self.empty_frames)
            try:
                self.empty_image_label.configure(image=self.empty_frames[self.empty_frame_index])
                self.root.after(110, self._animate_empty_state)
            except tk.TclError:
                return

    def _event_label(self, event: MacroEvent) -> tuple[str, str, str]:
        if event.action == "move":
            action = "Gerakkan mouse"
            details = f"X {event.data['x']} · Y {event.data['y']}"
            tag = "mouse"
        elif event.action == "click":
            action = f"Klik {event.data['button']} {'tekan' if event.data['pressed'] else 'lepas'}"
            details = f"X {event.data['x']} · Y {event.data['y']}"
            tag = "mouse"
        elif event.action == "scroll":
            action = "Scroll mouse"
            details = f"X {event.data['x']} · Y {event.data['y']} · Δ {event.data['dx']}, {event.data['dy']}"
            tag = "scroll"
        else:
            action = "Tekan tombol" if event.action == "key_down" else "Lepas tombol"
            details = event.data["key"].replace("key:", "").replace("char:", "").replace("vk:", "VK ")
            tag = "keyboard"
        return action, details, tag

    def refresh_windows(self) -> None:
        previous = self.target_by_label.get(self.target_var.get())
        self.targets = visible_windows(os.getpid())
        self.target_by_label = {target.label: target for target in self.targets}
        labels = list(self.target_by_label)
        self.target_box.configure(values=labels)
        kept = next((target.label for target in self.targets if previous and target.hwnd == previous.hwnd), "")
        if not kept and labels:
            kept = labels[0]
        self.target_var.set(kept)
        if kept:
            self.target_hint.set(f"{len(labels)} jendela tersedia")
        else:
            self.target_hint.set("Tidak ada jendela aplikasi yang bisa dipilih.")
        self._update_target_status()

    def _selected_target(self) -> TargetWindow | None:
        return self.target_by_label.get(self.target_var.get())

    def _foreground_matches_target(self) -> bool:
        return self._window_is_foreground(self.active_target_hwnd)

    @staticmethod
    def _window_is_foreground(hwnd: int | None) -> bool:
        if not hwnd or not user32.IsWindow(hwnd):
            return False
        foreground = user32.GetForegroundWindow()
        return bool(foreground and (foreground == hwnd or user32.GetAncestor(foreground, GA_ROOTOWNER) == hwnd))

    def _update_target_status(self) -> None:
        target = self._selected_target()
        if not target or not user32.IsWindow(target.hwnd):
            text, color = "Pilih jendela target", "#efbb58"
        elif self._window_is_foreground(target.hwnd):
            text, color = "✓ Jendela target aktif · input siap", "#4bcc95"
        else:
            text, color = "○ Target dipilih · klik jendelanya agar input terekam", "#efbb58"
        if self.state == "recording" and target and not self._window_is_foreground(target.hwnd):
            text, color = "! Target tidak fokus · aksi diabaikan", "#f27f90"
        self.target_state_text.set(text)
        self.target_state_color = color
        self.target_status_label.configure(fg=color)
        if self.mini_status:
            self.mini_status.configure(fg=color)
        if self.mini_target:
            title = target.title if target else "Belum ada target"
            self.mini_target.configure(text=(title[:27] + "…") if len(title) > 28 else title)

    def _refresh_target_status(self) -> None:
        self._update_target_status()
        self.root.after(400, self._refresh_target_status)

    def _target_rect(self) -> tuple[int, int, int, int] | None:
        hwnd = self.active_target_hwnd
        if not hwnd or not user32.IsWindow(hwnd):
            return None
        rect = RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)

    def _relative_position(self, x: int, y: int) -> tuple[int, int] | None:
        rect = self._target_rect()
        if not rect:
            return None
        left, top, right, bottom = rect
        if x < left or y < top or x >= right or y >= bottom:
            return None
        return int(x - left), int(y - top)

    def _screen_position(self, x: int, y: int) -> tuple[int, int] | None:
        rect = self._target_rect()
        if not rect:
            return None
        left, top, right, bottom = rect
        screen_x, screen_y = left + int(x), top + int(y)
        if screen_x < left or screen_y < top or screen_x >= right or screen_y >= bottom:
            return None
        return screen_x, screen_y

    def _insert_action_row(self, index: int, event: MacroEvent) -> None:
        action, details, tag = self._event_label(event)
        self.actions.insert("", min(index, len(self.actions.get_children())), iid=str(index), values=(index + 1, f"{event.at:0.2f} dtk", action, details, "Terekam"), tags=(tag,))

    def _refresh_actions(self) -> None:
        self.actions.delete(*self.actions.get_children())
        for index, event in enumerate(self.events):
            self._insert_action_row(index, event)
        self.count.set(f"{len(self.events)} aksi")
        self._update_empty_state()

    def _config_path(self) -> Path:
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
        folder = base / "MacroStudio"
        folder.mkdir(parents=True, exist_ok=True)
        return folder / "settings.json"

    def _read_settings(self) -> dict[str, Any]:
        try:
            saved = json.loads(self._config_path().read_text(encoding="utf-8"))
            return saved if isinstance(saved, dict) else {}
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return {}

    def _load_repeat_count(self) -> int:
        value = self._read_settings().get("repeat_count", 1)
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
            return 1
        return value

    def _save_settings(self, updates: dict[str, Any]) -> None:
        current = self._read_settings()
        current.update(updates)
        self._config_path().write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")

    def _load_shortcuts(self) -> dict[str, str]:
        result = dict(DEFAULT_SHORTCUTS)
        try:
            saved = self._read_settings()
            for name in result:
                value = saved.get(name)
                if isinstance(value, str):
                    self._shortcut_spec(value)
                    result[name] = value
            if len({self._shortcut_spec(value) for value in result.values()}) != len(result):
                return dict(DEFAULT_SHORTCUTS)
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            pass
        return result

    @staticmethod
    def _shortcut_spec(label: str) -> str:
        pieces = [part.strip().lower() for part in label.replace(" ", "").split("+") if part.strip()]
        modifiers = {"ctrl": "<ctrl>", "control": "<ctrl>", "alt": "<alt>", "shift": "<shift>"}
        if len(pieces) < 2:
            raise ValueError("Shortcut harus berisi modifier dan tombol, contoh Ctrl+Alt+R.")
        normalized: list[str] = []
        key_count = 0
        for piece in pieces:
            if piece in modifiers:
                token = modifiers[piece]
            else:
                key_count += 1
                if len(piece) == 1 and piece.isalnum():
                    token = piece
                elif piece in {"space", "enter", "tab", "esc", "escape", "backspace", "delete", "home", "end", "up", "down", "left", "right", "insert", "f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8", "f9", "f10", "f11", "f12"}:
                    aliases = {"escape": "esc"}
                    token = f"<{aliases.get(piece, piece)}>"
                else:
                    raise ValueError(f"Tombol shortcut tidak dikenal: {piece}")
            normalized.append(token)
        if key_count != 1:
            raise ValueError("Shortcut harus memiliki tepat satu tombol utama.")
        if len(set(normalized)) != len(normalized):
            raise ValueError("Modifier pada shortcut tidak boleh berulang.")
        return "+".join(normalized)

    def _stop_hotkey_listener(self) -> None:
        listener = self.hotkey_listener
        self.hotkey_listener = None
        if listener is not None:
            try:
                listener.stop()
            except Exception:
                pass

    def _start_emergency_listener(self) -> None:
        self._stop_hotkey_listener()
        mapping: dict[str, Any] = {}
        for action, label in self.shortcuts.items():
            spec = self._shortcut_spec(label)
            mapping[spec] = lambda selected=action: self._ui(self._run_hotkey_action, selected)
        try:
            self.hotkey_listener = keyboard.GlobalHotKeys(mapping)
            self.hotkey_listener.start()
        except Exception as exc:
            self.hotkey_listener = None
            self._log(f"Shortcut global tidak aktif: {exc}. Tombol pada UI tetap bisa dipakai.")

    def _run_hotkey_action(self, action: str) -> None:
        if action == "record":
            self.start_recording()
        elif action == "stop":
            if self.state == "recording":
                self.stop_recording()
            else:
                self.emergency_stop()
        elif action == "play":
            self.start_playback()
        elif action == "pause":
            self.toggle_pause()
        elif action == "save":
            self.save_file()
        elif action == "emergency":
            self.emergency_stop()

    def open_shortcut_settings(self) -> None:
        self._stop_hotkey_listener()
        dialog = tk.Toplevel(self.root)
        dialog.title("Pengaturan Macro Studio")
        dialog.transient(self.root)
        dialog.resizable(False, False)
        body = ttk.Frame(dialog, padding=20)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Shortcut dan pengulangan", font=("Segoe UI", 15, "bold")).grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(body, text="Atur shortcut global dan berapa kali macro diputar.", style="Muted.TLabel").grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 14))
        names = {"record": "Mulai rekam", "stop": "Stop / selesai rekam", "play": "Putar", "pause": "Jeda / lanjut", "save": "Simpan", "emergency": "Stop darurat"}
        entries: dict[str, ttk.Entry] = {}
        for row, key in enumerate(names, start=2):
            ttk.Label(body, text=names[key]).grid(row=row, column=0, sticky="w", padx=(0, 18), pady=5)
            entry = ttk.Entry(body, width=22)
            entry.insert(0, self.shortcuts[key])
            entry.grid(row=row, column=1, sticky="ew", pady=5)
            entry.bind("<KeyPress>", lambda event, field=entry: self._capture_shortcut_key(event, field))
            entries[key] = entry

        repeat_row = ttk.Frame(body)
        repeat_row.grid(row=8, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        ttk.Label(repeat_row, text="Jumlah putaran", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 16))
        repeat_var = tk.IntVar(value=self.repeat_count.get())
        repeat_entry = ttk.Spinbox(repeat_row, from_=0, to=100, increment=1, textvariable=repeat_var, width=7, justify="center")
        repeat_entry.pack(side="left")
        ttk.Label(repeat_row, text="0 = tanpa batas sampai Stop · 1–100 = jumlah putaran", style="Muted.TLabel").pack(side="left", padx=(10, 0))

        buttons = ttk.Frame(body)
        buttons.grid(row=9, column=0, columnspan=2, sticky="e", pady=(16, 0))

        def close_dialog() -> None:
            try:
                dialog.destroy()
            finally:
                self._start_emergency_listener()

        def reset_defaults() -> None:
            for key, entry in entries.items():
                entry.delete(0, "end")
                entry.insert(0, DEFAULT_SHORTCUTS[key])

        def save_settings() -> None:
            candidate = {key: entry.get().strip() for key, entry in entries.items()}
            try:
                specs = [self._shortcut_spec(value) for value in candidate.values()]
                if len(set(specs)) != len(specs):
                    raise ValueError("Ada shortcut yang sama. Buat setiap kombinasi berbeda.")
                repeat_value = repeat_var.get()
                if not 0 <= repeat_value <= 100:
                    raise ValueError("Jumlah pengulangan harus antara 0 sampai 100.")
                self._save_settings({**candidate, "repeat_count": repeat_value})
            except (OSError, ValueError, tk.TclError) as exc:
                messagebox.showerror("Shortcut belum disimpan", str(exc), parent=dialog)
                return
            self.shortcuts = candidate
            self.repeat_count.set(repeat_value)
            self._start_emergency_listener()
            repeat_text = "tanpa batas" if repeat_value == 0 else f"{repeat_value} kali"
            self._log(f"Pengaturan disimpan · pengulangan {repeat_text}.")
            dialog.destroy()

        ttk.Button(buttons, text="Default", command=reset_defaults).pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="Batal", command=close_dialog).pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="Simpan", style="Accent.TButton", command=save_settings).pack(side="left")
        dialog.protocol("WM_DELETE_WINDOW", close_dialog)
        dialog.bind("<Return>", lambda _event: save_settings())
        dialog.bind("<Escape>", lambda _event: close_dialog())
        dialog.update_idletasks()
        dialog.grab_set()

    @staticmethod
    def _capture_shortcut_key(event: tk.Event, entry: ttk.Entry) -> str:
        modifiers: list[str] = []
        if event.state & 0x0004:
            modifiers.append("Ctrl")
        if event.state & 0x0008 or event.state & 0x20000:
            modifiers.append("Alt")
        if event.state & 0x0001:
            modifiers.append("Shift")
        keysym = str(event.keysym)
        if keysym in {"Control_L", "Control_R", "Alt_L", "Alt_R", "Shift_L", "Shift_R"}:
            return "break"
        aliases = {"Escape": "Esc", "Return": "Enter", "space": "Space", "Prior": "PageUp", "Next": "PageDown"}
        if keysym.startswith("F") and keysym[1:].isdigit():
            key_name = keysym.upper()
        else:
            key_name = aliases.get(keysym, keysym.upper() if len(keysym) == 1 else keysym.title())
        if not modifiers:
            return "break"
        entry.delete(0, "end")
        entry.insert(0, "+".join([*modifiers, key_name]))
        return "break"

    def enter_mini_mode(self, automatic: bool = False) -> None:
        if self.mini_window and self.mini_window.winfo_exists():
            return
        if automatic:
            self._mini_auto_restore = True
        target = self._selected_target()
        self.root.withdraw()
        mini = tk.Toplevel(self.root)
        self.mini_window = mini
        mini.title("Macro Studio · Kontrol mini")
        mini.overrideredirect(True)
        mini.attributes("-topmost", True)
        mini.configure(bg="#30313d")
        mini.protocol("WM_DELETE_WINDOW", self.exit_mini_mode)
        width, height = 720, 58
        x = max(0, (mini.winfo_screenwidth() - width) // 2)
        mini.geometry(f"{width}x{height}+{x}+28")

        frame = ttk.Frame(mini, style="Panel.TFrame", padding=(8, 6))
        frame.pack(fill="both", expand=True, padx=1, pady=1)
        grip = tk.Label(frame, text="⠿", bg="#191a22", fg="#777583", font=("Segoe UI Symbol", 11), cursor="fleur")
        grip.pack(side="left", padx=(0, 7))
        target_title = target.title if target else "Belum ada target"
        self.mini_target = tk.Label(frame, text=target_title[:30], anchor="w", bg="#191a22", fg="#f3f1f8", font=("Segoe UI", 9, "bold"), width=19)
        self.mini_target.pack(side="left", padx=(0, 8))
        self.mini_status = tk.Label(frame, textvariable=self.mini_activity_text, anchor="w", bg="#191a22", fg="#a8a6b3", font=("Segoe UI", 9), width=10)
        self.mini_status.pack(side="left", padx=(0, 7))

        controls = ttk.Frame(frame, style="Panel.TFrame")
        controls.pack(side="left", padx=(0, 8))
        for key, label, command, style in (
            ("record", "●", self.start_recording, "Mini.TButton"),
            ("play", "▶", self.start_playback, "Mini.TButton"),
            ("pause", "Ⅱ", self.toggle_pause, "Mini.TButton"),
            ("stop", "■", self.stop_macro, "Danger.TButton"),
        ):
            button = ttk.Button(controls, text=label, command=command, style=style, width=3)
            button.pack(side="left", padx=(0, 4))
            self.mini_buttons[key] = button

        self.mini_progress = ttk.Progressbar(frame, mode="determinate", maximum=100, style="Horizontal.TProgressbar", length=115)
        self.mini_progress.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.mini_cycle = tk.Label(frame, textvariable=self.playback_cycle_text, anchor="e", bg="#191a22", fg="#c5b4ff", font=("Segoe UI", 9, "bold"), width=14)
        self.mini_cycle.pack(side="left", padx=(0, 7))
        restore_button = ttk.Button(frame, text="↗", command=self.exit_mini_mode, style="Mini.TButton", width=3)
        restore_button.pack(side="right")
        restore_button.configure(cursor="hand2")
        for widget in (mini, frame, grip, self.mini_target, self.mini_status):
            widget.bind("<ButtonPress-1>", self._mini_drag_start)
            widget.bind("<B1-Motion>", self._mini_drag_move)
        self._sync_mini_controls()
        self._set_mini_activity()

    def _mini_drag_start(self, event: tk.Event) -> None:
        if self.mini_window:
            self._mini_drag_anchor = (event.x_root - self.mini_window.winfo_x(), event.y_root - self.mini_window.winfo_y())

    def _mini_drag_move(self, event: tk.Event) -> None:
        if self.mini_window and self._mini_drag_anchor:
            x = event.x_root - self._mini_drag_anchor[0]
            y = max(0, event.y_root - self._mini_drag_anchor[1])
            self.mini_window.geometry(f"+{x}+{y}")

    def _set_mini_activity(self) -> None:
        activity = {
            "idle": "Siap",
            "arming": "Menyiapkan…",
            "recording": "Merekam",
            "playing": "Memutar",
            "paused": "Dijeda",
        }.get(self.state, "Siap")
        self.mini_activity_text.set(activity)

    def _restore_auto_mini_mode(self) -> None:
        if self._mini_auto_restore:
            self.exit_mini_mode()

    def exit_mini_mode(self) -> None:
        self._mini_auto_restore = False
        if self.mini_window:
            try:
                self.mini_window.destroy()
            except tk.TclError:
                pass
        self.mini_window = None
        self.mini_status = None
        self.mini_target = None
        self.mini_cycle = None
        self.mini_progress = None
        self.mini_buttons.clear()
        try:
            self.root.deiconify()
            self.root.lift()
        except tk.TclError:
            pass

    def _sync_mini_controls(self) -> None:
        if not self.mini_window or not self.mini_window.winfo_exists():
            return
        if self.mini_target:
            target = self._selected_target()
            title = target.title if target else "Belum ada target"
            self.mini_target.configure(text=(title[:27] + "…") if len(title) > 28 else title)
        busy = self.state in ("recording", "playing", "paused", "arming")
        self.mini_buttons["record"].configure(state="disabled" if busy else "normal")
        self.mini_buttons["play"].configure(state="disabled" if busy or not self.events else "normal")
        self.mini_buttons["stop"].configure(state="normal" if busy else "disabled")
        self.mini_buttons["pause"].configure(state="normal" if self.state in ("playing", "paused") else "disabled", text="▶" if self.state == "paused" else "Ⅱ")
        self._set_mini_activity()

    def delete_selected(self) -> None:
        if self.state != "idle":
            return
        selected = sorted((int(item) for item in self.actions.selection()), reverse=True)
        if not selected:
            return
        for index in selected:
            del self.events[index]
        # Keep recorded delays intact while preserving monotonic event order.
        self._refresh_actions()
        self.current_path = None
        self.file_label.set("Perubahan belum disimpan")
        self._log(f"{len(selected)} langkah dihapus.")

    def _ui(self, callback: Any, *args: Any) -> None:
        self.ui_queue.put((callback, args))

    def _drain_ui_queue(self) -> None:
        while True:
            try:
                callback, args = self.ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                callback(*args)
            except Exception as exc:
                try:
                    self._log(f"Pembaruan tampilan gagal: {exc}")
                except Exception:
                    pass
        try:
            if self.root.winfo_exists():
                self.root.after(20, self._drain_ui_queue)
        except tk.TclError:
            return

    def _set_state(self, state: str, text: str) -> None:
        self.state = state
        color, badge = {
            "idle": ("#4bcc95", "● SIAP"),
            "arming": ("#8b68ed", "● MENYIAPKAN"),
            "recording": ("#ff6e85", "● MEREKAM"),
            "playing": ("#8b68ed", "● MEMUTAR"),
            "paused": ("#efbb58", "● DIJEDA"),
        }[state]
        badge_bg = {"idle": "#123027", "arming": "#251b3d", "recording": "#3b1826", "playing": "#251b3d", "paused": "#392e16"}[state]
        self.state_badge.configure(text=badge, fg=color, bg=badge_bg)
        self.status.set(text)
        recording = state == "recording"
        playing = state in ("playing", "paused")
        arming = state == "arming"
        busy = recording or playing or arming
        self.record_button.configure(state="disabled" if busy else "normal")
        self.stop_button.configure(state="normal" if recording else "disabled")
        self.play_button.configure(state="disabled" if busy or not self.events else "normal")
        self.pause_button.configure(state="normal" if playing else "disabled", text="▶  Lanjut" if state == "paused" else "Ⅱ  Jeda")
        self.emergency_button.configure(state="normal" if recording or playing or arming else "disabled")
        self.target_box.configure(state="disabled" if recording or playing or arming else "readonly")
        self.refresh_target_button.configure(state="disabled" if recording or playing or arming else "normal")
        if hasattr(self, "delete_button"):
            self.delete_button.configure(state="normal" if state == "idle" and self.actions.selection() else "disabled")
        self._sync_mini_controls()

    def _log(self, message: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", f"{time.strftime('%H:%M:%S')}  {message}\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _append_event(self, action: str, data: dict[str, Any], at: float | None = None) -> None:
        if self.state != "recording":
            return
        with self.event_lock:
            elapsed = max(0.0, (at if at is not None else time.monotonic()) - self.record_started)
            if self.events:
                elapsed = max(elapsed, self.events[-1].at)
            self.events.append(MacroEvent(round(elapsed, 4), action, data))
            index = len(self.events) - 1
            event = self.events[-1]
            self._ui(self._insert_recorded_event, index, event)

    def _insert_recorded_event(self, index: int, event: MacroEvent) -> None:
        if str(index) in self.actions.get_children():
            return
        self._insert_action_row(index, event)
        self.count.set(f"{len(self.events)} aksi")
        self._update_empty_state()
        self.actions.yview_moveto(1.0)

    def start_recording(self) -> None:
        if self.state != "idle":
            return
        target = self._selected_target()
        if not target or not user32.IsWindow(target.hwnd):
            messagebox.showwarning("Pilih jendela target", "Pilih jendela aplikasi terlebih dahulu. Tekan Muat ulang jika aplikasinya belum muncul.", parent=self.root)
            return
        if self.events and not messagebox.askyesno("Mulai rekam baru", "Rekaman saat ini akan diganti. Lanjutkan?", parent=self.root):
            return
        self.active_target_hwnd = target.hwnd
        self.macro_target_title = target.title
        self.coordinate_space = "window_relative"
        self.events.clear()
        self._refresh_actions()
        self.current_path = None
        self.file_label.set("Rekaman baru · belum disimpan")
        self.count.set("0 aksi")
        self.progress.configure(value=0)
        self._focus_attempts = 0
        self.playback_cycle_text.set("Putaran —")
        self._set_progress(0)
        self.enter_mini_mode(automatic=True)
        self._activate_target(target.hwnd)
        self._set_state("arming", f"Mengaktifkan jendela target sebelum merekam: {target.title}…")
        self._log(f"Menyiapkan rekaman untuk {target.title} (PID {target.pid}). Input hanya dicatat saat jendela ini aktif.")
        self.root.after(120, self._launch_recording)

    def _activate_target(self, hwnd: int) -> None:
        if not user32.IsWindow(hwnd):
            return
        user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetForegroundWindow(hwnd)

    def _launch_recording(self) -> None:
        if self.state != "arming":
            return
        if not self._foreground_matches_target():
            self._focus_attempts += 1
            if self._focus_attempts < 16:
                target = self._selected_target()
                if target:
                    self._activate_target(target.hwnd)
                self.root.after(120, self._launch_recording)
                return
            target = self._selected_target()
            title = target.title if target else "jendela target"
            self.active_target_hwnd = None
            self._set_state("idle", f"Rekaman batal: {title} tidak mendapat fokus. Klik jendelanya lalu coba lagi.")
            self._log("Rekaman batal karena Windows tidak mengaktifkan jendela target. Tidak ada aksi yang direkam.")
            self._restore_auto_mini_mode()
            return
        self.record_started = time.monotonic()
        self.last_move_at = 0.0
        self.last_move = None
        target = self._selected_target()
        target_title = target.title if target else "target"
        self._set_state("recording", f"Merekam di {target_title}. Pindah fokus akan mengabaikan input.")
        self._log(f"Rekaman dimulai di {target_title}.")
        self.keyboard_listener = keyboard.Listener(on_press=self._on_key_press, on_release=self._on_key_release)
        self.mouse_listener = mouse.Listener(on_move=self._on_move, on_click=self._on_click, on_scroll=self._on_scroll)
        try:
            self.keyboard_listener.start()
            self.mouse_listener.start()
        except Exception as exc:
            for listener in (self.keyboard_listener, self.mouse_listener):
                if listener:
                    try:
                        listener.stop()
                    except Exception:
                        pass
            self.keyboard_listener = None
            self.mouse_listener = None
            self._set_state("idle", "Rekaman tidak dapat dimulai. Periksa izin input Windows.")
            self._log(f"Listener input gagal dimulai: {exc}")
            self._restore_auto_mini_mode()

    def _on_key_press(self, key: Key | KeyCode) -> None:
        if not self._foreground_matches_target():
            return
        self._append_event("key_down", {"key": key_to_name(key)})

    def _on_key_release(self, key: Key | KeyCode) -> None:
        if not self._foreground_matches_target():
            return
        self._append_event("key_up", {"key": key_to_name(key)})

    def _on_move(self, x: int, y: int) -> None:
        if not self._foreground_matches_target():
            return
        now = time.monotonic()
        pos = (int(x), int(y))
        relative = self._relative_position(*pos)
        if relative is None:
            return
        if now - self.last_move_at < 0.045:
            return
        if self.last_move is not None and abs(pos[0] - self.last_move[0]) + abs(pos[1] - self.last_move[1]) < 4:
            return
        self.last_move_at = now
        self.last_move = pos
        self._append_event("move", {"x": relative[0], "y": relative[1]}, now)

    def _on_click(self, x: int, y: int, button: mouse.Button, pressed: bool) -> None:
        if not self._foreground_matches_target():
            return
        relative = self._relative_position(int(x), int(y))
        if relative is None:
            return
        self._append_event("click", {"x": relative[0], "y": relative[1], "button": button.name, "pressed": pressed})

    def _on_scroll(self, x: int, y: int, dx: int, dy: int) -> None:
        if not self._foreground_matches_target():
            return
        relative = self._relative_position(int(x), int(y))
        if relative is None:
            return
        self._append_event("scroll", {"x": relative[0], "y": relative[1], "dx": int(dx), "dy": int(dy)})

    def stop_recording(self) -> None:
        if self.state != "recording":
            return
        for listener in (self.keyboard_listener, self.mouse_listener):
            if listener is not None:
                listener.stop()
        self.keyboard_listener = None
        self.mouse_listener = None
        if self.events:
            self._set_state("idle", f"Rekaman selesai: {len(self.events)} langkah siap diperiksa.")
            self._log(f"Rekaman selesai ({len(self.events)} langkah).")
        else:
            self._set_state("idle", "Belum ada langkah. Pastikan indikator target hijau dan lakukan aksi di jendela itu.")
            self._log("Rekaman kosong: aksi hanya dicatat ketika jendela target aktif dan pointer berada di dalamnya.")
        self._restore_auto_mini_mode()

    def start_playback(self) -> None:
        if self.state != "idle":
            return
        if not self.events:
            self.status.set("Macro kosong. Pilih target, rekam langkah, lalu tekan Stop.")
            self._log("Playback tidak dimulai karena belum ada langkah macro.")
            return
        target = self._selected_target()
        if not target or not user32.IsWindow(target.hwnd):
            messagebox.showwarning("Pilih jendela target", "Pilih jendela aplikasi yang akan menerima macro.", parent=self.root)
            return
        if self.macro_target_title and target.title != self.macro_target_title:
            if not messagebox.askyesno("Target berbeda", f"Macro ini direkam untuk:\n{self.macro_target_title}\n\nTarget yang dipilih sekarang:\n{target.title}\n\nTetap jalankan di target ini?", parent=self.root):
                return
        self.active_target_hwnd = target.hwnd
        self.playback_speed = max(0.25, float(self.speed.get()))
        self.playback_repeat_count = self.repeat_count.get()
        self._focus_attempts = 0
        self.playback_cycle_text.set("Putaran —")
        self._set_progress(0)
        self.enter_mini_mode(automatic=True)
        self._activate_target(target.hwnd)
        self._set_state("arming", f"Memastikan fokus di jendela target: {target.title}…")
        self.root.after(120, self._launch_playback)

    def _launch_playback(self) -> None:
        if self.state != "arming":
            return
        if not self._foreground_matches_target():
            self._focus_attempts += 1
            if self._focus_attempts < 16 and self.active_target_hwnd:
                self._activate_target(self.active_target_hwnd)
                self.root.after(120, self._launch_playback)
                return
            self.active_target_hwnd = None
            self._set_state("idle", "Playback batal: jendela target tidak mendapat fokus.")
            self._log("Playback batal setelah mencoba mengaktifkan target. Tidak ada input yang dikirim.")
            self._restore_auto_mini_mode()
            return
        self.stop_event.clear()
        self.pause_event.set()
        self.progress.configure(value=0)
        target = self._selected_target()
        target_title = target.title if target else "target"
        repeat_text = "terus sampai dihentikan" if self.playback_repeat_count == 0 else f"{self.playback_repeat_count} kali"
        self._set_state("playing", f"Memutar di {target_title} · {repeat_text}. Fokus target dijaga otomatis.")
        self._log(f"Playback dimulai di {target_title} · pengulangan {repeat_text}.")
        self._schedule_playback_focus()
        self.play_thread = threading.Thread(target=self._play_events, daemon=True)
        self.play_thread.start()

    def _schedule_playback_focus(self) -> None:
        """Keep the chosen window foreground during playback, when Windows allows it."""
        if self.state != "playing" or self.stop_event.is_set():
            return
        hwnd = self.active_target_hwnd
        if not hwnd or not user32.IsWindow(hwnd):
            self.stop_event.set()
            self._log("Playback dihentikan: jendela target sudah ditutup.")
            return
        if not self._window_is_foreground(hwnd):
            self._activate_target(hwnd)
        self.root.after(180, self._schedule_playback_focus)

    def _wait_for_target_foreground(self) -> bool:
        """Wait until the selected target is foreground before emitting desktop input."""
        notified = False
        while not self.stop_event.is_set():
            hwnd = self.active_target_hwnd
            if not hwnd or not user32.IsWindow(hwnd):
                self._ui(self._log, "Playback dihentikan: jendela target sudah ditutup.")
                self.stop_event.set()
                return False
            if self._window_is_foreground(hwnd):
                if notified:
                    self._ui(self._log, "Fokus target kembali. Playback dilanjutkan.")
                return True
            if not notified:
                self._ui(self._log, "Fokus berpindah. Mencoba mengaktifkan kembali jendela target; input menunggu.")
                notified = True
            self.stop_event.wait(0.08)
        return False


    def _wait_interruptible(self, seconds: float) -> bool:
        remaining = max(0.0, seconds)
        while remaining > 0:
            if self.stop_event.is_set():
                return False
            if not self.pause_event.wait(0.05):
                continue
            started = time.monotonic()
            self.stop_event.wait(min(0.025, remaining))
            if not self.pause_event.is_set():
                continue
            remaining -= max(0.0, time.monotonic() - started)
        return not self.stop_event.is_set()

    def _set_progress(self, value: int) -> None:
        self.progress.configure(value=value)
        if self.mini_progress:
            self.mini_progress.configure(value=value)

    def _update_cycle_display(self, cycle_number: int, repeat_limit: int) -> None:
        limit = "∞" if repeat_limit == 0 else str(repeat_limit)
        self.playback_cycle_text.set(f"Putaran {cycle_number} / {limit}")

    def _play_events(self) -> None:
        held_keys: list[Key | KeyCode] = []
        held_buttons: list[mouse.Button] = []
        events = self.events
        total = max(1, len(events))
        speed = self.playback_speed
        repeat_limit = self.playback_repeat_count
        completed_runs = 0
        current_run = 0
        kb: keyboard.Controller | None = None
        ms: mouse.Controller | None = None
        try:
            kb = keyboard.Controller()
            ms = mouse.Controller()
            while repeat_limit == 0 or completed_runs < repeat_limit:
                current_run = completed_runs + 1
                self._ui(self._update_cycle_display, current_run, repeat_limit)
                last_at = 0.0
                for index, event in enumerate(events):
                    delay = max(0.0, (event.at - last_at) / speed)
                    if not self._wait_interruptible(delay):
                        break
                    last_at = event.at
                    if self.stop_event.is_set():
                        break
                    self.pause_event.wait()
                    if not self._wait_for_target_foreground():
                        break
                    if event.action == "move":
                        point = self._screen_position(event.data["x"], event.data["y"]) if self.coordinate_space == "window_relative" else (event.data["x"], event.data["y"])
                        if point is None or not self._point_inside_target(*point):
                            raise RuntimeError("Posisi mouse berada di luar jendela target; playback dihentikan.")
                        ms.position = point
                    elif event.action == "click":
                        point = self._screen_position(event.data["x"], event.data["y"]) if self.coordinate_space == "window_relative" else (event.data["x"], event.data["y"])
                        if point is None or not self._point_inside_target(*point):
                            raise RuntimeError("Klik berada di luar jendela target; playback dihentikan.")
                        ms.position = point
                        button = getattr(mouse.Button, event.data["button"])
                        if event.data["pressed"]:
                            ms.press(button)
                            held_buttons.append(button)
                        else:
                            ms.release(button)
                            held_buttons = [item for item in held_buttons if item != button]
                    elif event.action == "scroll":
                        point = self._screen_position(event.data["x"], event.data["y"]) if self.coordinate_space == "window_relative" else (event.data["x"], event.data["y"])
                        if point is None or not self._point_inside_target(*point):
                            raise RuntimeError("Scroll berada di luar jendela target; playback dihentikan.")
                        ms.position = point
                        ms.scroll(event.data["dx"], event.data["dy"])
                    elif event.action == "key_down":
                        key = name_to_key(event.data["key"])
                        kb.press(key)
                        held_keys.append(key)
                    elif event.action == "key_up":
                        key = name_to_key(event.data["key"])
                        kb.release(key)
                        held_keys = [item for item in held_keys if key_to_name(item) != key_to_name(key)]
                    progress = int((index + 1) * 100 / total) if repeat_limit == 0 else int((completed_runs * total + index + 1) * 100 / (total * repeat_limit))
                    if index % max(1, total // 100) == 0 or index + 1 == total:
                        self._ui(self._set_progress, progress)
                if self.stop_event.is_set():
                    break
                completed_runs += 1
                if repeat_limit == 0:
                    self._ui(self._set_progress, 0)
        except Exception as exc:
            self.stop_event.set()
            self._ui(self._log, f"Playback berhenti karena aksi gagal: {exc}")
        finally:
            for key in held_keys:
                try:
                    if kb:
                        kb.release(key)
                except Exception:
                    pass
            for button in held_buttons:
                try:
                    if ms:
                        ms.release(button)
                except Exception:
                    pass
            self._ui(self._set_progress, 100 if not self.stop_event.is_set() else 0)
            was_stopped = self.stop_event.is_set()
            self._ui(self._finish_playback, was_stopped, completed_runs, current_run, repeat_limit)

    def _point_inside_target(self, x: int, y: int) -> bool:
        rect = self._target_rect()
        if not rect:
            return False
        left, top, right, bottom = rect
        return left <= int(x) < right and top <= int(y) < bottom

    def _finish_playback(self, was_stopped: bool, completed_runs: int, current_run: int, repeat_limit: int) -> None:
        self.pause_event.set()
        result = f"Playback dihentikan setelah {completed_runs} putaran." if was_stopped else f"Playback selesai · {completed_runs} putaran."
        denominator = "∞" if repeat_limit == 0 else str(repeat_limit)
        shown_run = current_run if was_stopped else completed_runs
        self.playback_cycle_text.set(f"Putaran {shown_run} / {denominator} · {'stop' if was_stopped else 'selesai'}")
        self._set_state("idle", result)
        self._log(result)
        self._restore_auto_mini_mode()

    def toggle_pause(self) -> None:
        if self.state == "playing":
            self.pause_event.clear()
            self._set_state("paused", "Playback dijeda. Tekan Lanjut untuk meneruskan.")
            self._log("Playback dijeda.")
        elif self.state == "paused":
            self.pause_event.set()
            self._set_state("playing", "Playback berjalan kembali.")
            self._log("Playback dilanjutkan.")

    def stop_macro(self) -> None:
        if self.state == "recording":
            self.stop_recording()
        elif self.state in ("arming", "playing", "paused"):
            self.stop_event.set()
            self.pause_event.set()
            if self.state == "arming":
                self.active_target_hwnd = None
                self._set_state("idle", "Playback dibatalkan.")
                self._restore_auto_mini_mode()
            else:
                self.status.set("Menghentikan playback…")

    def emergency_stop(self) -> None:
        self.stop_macro()

    def save_file(self) -> None:
        if self.current_path is None or self.current_path.suffix.lower() != ".mcr":
            self.save_as()
            return
        self._write_file(self.current_path)

    def save_as(self) -> None:
        if not self.events:
            messagebox.showinfo("Belum ada aksi", "Rekam beberapa aksi sebelum menyimpan.", parent=self.root)
            return
        path = filedialog.asksaveasfilename(parent=self.root, title="Simpan macro aman", defaultextension=".mcr", filetypes=[("Macro Studio", "*.mcr")], initialfile="macro-baru.mcr")
        if path:
            output = Path(path)
            if output.suffix.lower() != ".mcr":
                output = output.with_suffix(".mcr")
            self._write_file(output)

    def _write_file(self, path: Path) -> None:
        payload = {
            "app": APP_TITLE,
            "schema_version": SCHEMA_VERSION,
            "coordinate_space": self.coordinate_space,
            "target_title": self.macro_target_title,
            "events": [event.__dict__ for event in self.events],
        }
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        envelope = {
            "format": "MACROSTUDIO_MCR",
            "sha256": hashlib.sha256(canonical).hexdigest(),
            "payload": payload,
        }
        try:
            path.write_text(json.dumps(envelope, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as exc:
            messagebox.showerror("Gagal menyimpan", str(exc), parent=self.root)
            return
        self.current_path = path
        self.file_label.set(str(path))
        self._log(f"Macro disimpan: {path.name}")

    @staticmethod
    def _parse_jitbit_mcr(text: str) -> dict[str, Any]:
        events: list[dict[str, Any]] = []
        elapsed_ms = 0
        for line_number, raw_line in enumerate(text.splitlines(), start=1):
            line = raw_line.strip()
            if not line:
                continue
            fields = [part.strip() for part in re.split(r"\s*:\s*", line)]
            kind = fields[0].casefold()
            if kind == "delay" and len(fields) == 2:
                try:
                    delay = int(fields[1])
                except ValueError as exc:
                    raise ValueError(f"Delay Jitbit tidak valid pada baris {line_number}.") from exc
                if delay < 0 or delay > 86_400_000 or elapsed_ms + delay > 86_400_000:
                    raise ValueError(f"Durasi macro melewati batas 24 jam pada baris {line_number}.")
                elapsed_ms += delay
                continue

            action: str
            data: dict[str, Any]
            if kind == "mouse" and len(fields) == 7:
                try:
                    x, y = int(fields[1]), int(fields[2])
                    extra = [int(value) for value in fields[4:]]
                except ValueError as exc:
                    raise ValueError(f"Koordinat mouse Jitbit tidak valid pada baris {line_number}.") from exc
                if abs(x) > 100_000 or abs(y) > 100_000:
                    raise ValueError(f"Koordinat mouse melewati batas aman pada baris {line_number}.")
                mouse_action = fields[3].casefold()
                if mouse_action == "move":
                    action = "move"
                    data = {"x": x, "y": y}
                elif mouse_action in {"leftbuttondown", "leftbuttonup"}:
                    action = "click"
                    data = {"x": x, "y": y, "button": "left", "pressed": mouse_action == "leftbuttondown"}
                else:
                    raise ValueError(f"Aksi mouse Jitbit '{fields[3]}' belum didukung (baris {line_number}).")
                if len(extra) != 3:
                    raise ValueError(f"Data mouse Jitbit tidak lengkap pada baris {line_number}.")
            elif kind == "keyboard" and len(fields) == 3:
                key_name = fields[1].strip()
                direction = fields[2].casefold()
                if direction not in {"keydown", "keyup"}:
                    raise ValueError(f"Aksi keyboard Jitbit tidak dikenal pada baris {line_number}.")
                normalized = key_name.casefold()
                aliases = {
                    "space": "key:space", "spacebar": "key:space",
                    "return": "key:enter", "enter": "key:enter",
                    "esc": "key:esc", "escape": "key:esc",
                    "ctrl": "key:ctrl_l", "control": "key:ctrl_l",
                    "shift": "key:shift", "alt": "key:alt_l",
                    "tab": "key:tab", "backspace": "key:backspace",
                    "delete": "key:delete", "up": "key:up", "down": "key:down",
                    "left": "key:left", "right": "key:right",
                }
                if normalized in aliases:
                    key = aliases[normalized]
                elif re.fullmatch(r"[a-z0-9]", normalized):
                    key = f"vk:{ord(normalized.upper())}"
                elif re.fullmatch(r"f(?:[1-9]|1[0-2])", normalized):
                    key = f"key:{normalized}"
                elif len(key_name) == 1:
                    key = f"char:{key_name}"
                else:
                    raise ValueError(f"Tombol Jitbit '{key_name}' belum didukung (baris {line_number}).")
                try:
                    name_to_key(key)
                except (ValueError, TypeError) as exc:
                    raise ValueError(f"Tombol Jitbit '{key_name}' tidak dikenali (baris {line_number}).") from exc
                action = "key_down" if direction == "keydown" else "key_up"
                data = {"key": key}
            else:
                raise ValueError(f"Format Jitbit tidak dikenal pada baris {line_number}.")

            if len(events) >= 100_000:
                raise ValueError("Macro Jitbit berisi terlalu banyak aksi (batas 100.000).")
            events.append({"at": round(elapsed_ms / 1000, 4), "action": action, "data": data})

        if not events:
            raise ValueError("File Jitbit tidak berisi aksi yang bisa diimpor.")
        return {
            "app": "Jitbit Macro Recorder import",
            "schema_version": 1,
            "coordinate_space": "screen_absolute",
            "events": events,
        }

    def open_file(self) -> None:
        if self.state != "idle":
            return
        path = filedialog.askopenfilename(parent=self.root, title="Buka macro", filetypes=[("File macro (.mcr)", "*.mcr"), ("Macro lama JSON", "*.json"), ("Semua file", "*.*")])
        if not path:
            return
        imported_jitbit = False
        try:
            source_path = Path(path)
            if source_path.stat().st_size > 50 * 1024 * 1024:
                raise ValueError("Ukuran file melebihi batas 50 MB.")
            raw_text = source_path.read_text(encoding="utf-8-sig")
            try:
                loaded_file = json.loads(raw_text)
            except json.JSONDecodeError:
                if source_path.suffix.lower() != ".mcr":
                    raise
                loaded_file = self._parse_jitbit_mcr(raw_text)
                imported_jitbit = True
            if isinstance(loaded_file, dict) and loaded_file.get("format") == "MACROSTUDIO_MCR":
                payload = loaded_file.get("payload")
                if not isinstance(payload, dict):
                    raise ValueError("Isi file macro tidak valid.")
                canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
                expected = hashlib.sha256(canonical).hexdigest()
                if not hmac.compare_digest(str(loaded_file.get("sha256", "")), expected):
                    raise ValueError("Pemeriksaan integritas gagal. File rusak atau telah berubah.")
            else:
                if source_path.suffix.lower() == ".mcr" and not imported_jitbit:
                    raise ValueError("File .mcr tidak memiliki header Macro Studio yang valid.")
                payload = loaded_file
                if not isinstance(payload, dict):
                    raise ValueError("Isi file macro tidak valid.")
            version = payload.get("schema_version")
            if version not in (1, 2, SCHEMA_VERSION) or not isinstance(payload.get("events"), list):
                raise ValueError("Versi atau format file tidak didukung.")
            coordinate_space = "screen_absolute" if version == 1 else payload.get("coordinate_space", "window_relative")
            if coordinate_space not in ("screen_absolute", "window_relative"):
                raise ValueError("Format koordinat pada macro tidak dikenal.")
            if len(payload["events"]) > 100_000:
                raise ValueError("Macro berisi terlalu banyak langkah (batas 100.000).")
            loaded: list[MacroEvent] = []
            allowed = {"move", "click", "scroll", "key_down", "key_up"}
            last_at = -1.0
            for item in payload["events"]:
                if not isinstance(item, dict) or item.get("action") not in allowed:
                    raise ValueError("Ada aksi yang formatnya tidak valid.")
                at = float(item["at"])
                data = item["data"]
                action = item["action"]
                if not math.isfinite(at) or at < last_at or at > 86_400 or not isinstance(data, dict):
                    raise ValueError("Waktu atau rincian langkah tidak valid.")
                last_at = at
                if action in {"move", "click", "scroll"}:
                    x, y = int(data["x"]), int(data["y"])
                    if abs(x) > 100_000 or abs(y) > 100_000:
                        raise ValueError("Koordinat langkah berada di luar batas aman.")
                    data["x"], data["y"] = x, y
                if action == "click" and (data.get("button") not in {"left", "right", "middle"} or not isinstance(data.get("pressed"), bool)):
                    raise ValueError("Aksi klik tidak valid.")
                if action == "scroll":
                    data["dx"], data["dy"] = int(data["dx"]), int(data["dy"])
                    if abs(data["dx"]) > 1000 or abs(data["dy"]) > 1000:
                        raise ValueError("Nilai scroll berada di luar batas aman.")
                if action in {"key_down", "key_up"}:
                    if not isinstance(data.get("key"), str) or len(data["key"]) > 100:
                        raise ValueError("Aksi keyboard tidak valid.")
                    name_to_key(data["key"])
                loaded.append(MacroEvent(at, action, data))
        except (OSError, ValueError, TypeError, KeyError, OverflowError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            messagebox.showerror("File tidak bisa dibuka", str(exc), parent=self.root)
            return
        self.events = loaded
        self.coordinate_space = coordinate_space
        self.macro_target_title = payload.get("target_title") if isinstance(payload.get("target_title"), str) else None
        self.current_path = None if imported_jitbit else Path(path)
        self.file_label.set(f"Impor Jitbit: {Path(path).name} · belum disimpan" if imported_jitbit else str(self.current_path))
        self._refresh_actions()
        self._set_state("idle", f"Macro dimuat: {len(self.events)} aksi. Periksa dulu sebelum memutar.")
        if self.coordinate_space == "screen_absolute":
            self._log("Macro memakai koordinat layar. Untuk impor Jitbit, tempatkan target di posisi serupa; aksi di luar batas target akan menghentikan playback.")
        self._log(f"Macro {'diimpor' if imported_jitbit else 'dibuka'}: {Path(path).name} · {len(self.events)} aksi.")

    def close(self) -> None:
        if self.state == "recording":
            self.stop_recording()
        self.stop_event.set()
        self.pause_event.set()
        for listener in (self.keyboard_listener, self.mouse_listener, self.hotkey_listener):
            if listener is not None:
                try:
                    listener.stop()
                except Exception:
                    pass
        if self.mini_window:
            try:
                self.mini_window.destroy()
            except tk.TclError:
                pass
        self.root.destroy()


def main() -> None:
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass
    root = tk.Tk()
    MacroRecorderApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()

