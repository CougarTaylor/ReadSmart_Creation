"""Simple Soundboard: a list of sounds, each with a global hotkey. No play limits.

Requires: pip install sounddevice soundfile numpy keyboard
"""
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import numpy as np
import sounddevice as sd
import soundfile as sf

try:
    import keyboard
except Exception:  # hotkeys unavailable (e.g. not on Windows)
    keyboard = None

APP_DIR = os.path.dirname(os.path.abspath(sys.argv[0]))
CONFIG_PATH = os.path.join(APP_DIR, "soundboard_config.json")
AUDIO_EXTS = {".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac", ".wma", ".opus", ".aiff", ".aif"}
NONE_DEVICE = "(none)"


# ---------------------------------------------------------------- audio ----

def load_audio(path):
    """Decode a file to float32 (frames, channels). Uses ffmpeg as a fallback."""
    try:
        data, sr = sf.read(path, dtype="float32", always_2d=True)
        return data, sr
    except Exception:
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise RuntimeError("unsupported format (install ffmpeg to play this file type)")
        out = subprocess.run(
            [ffmpeg, "-v", "error", "-i", path, "-f", "f32le", "-ac", "2", "-ar", "48000", "-"],
            capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if out.returncode != 0 or not out.stdout:
            raise RuntimeError(out.stderr.decode(errors="ignore").strip() or "ffmpeg failed")
        return np.frombuffer(out.stdout, dtype=np.float32).reshape(-1, 2).copy(), 48000


def convert(data, sr_from, sr_to, channels):
    if data.shape[1] != channels:
        if channels == 1:
            data = data.mean(axis=1, keepdims=True)
        elif data.shape[1] == 1:
            data = np.repeat(data, channels, axis=1)
        else:
            data = data[:, :channels]
    if sr_from != sr_to and len(data) > 1:
        n_out = max(1, int(round(len(data) * sr_to / sr_from)))
        x_old = np.arange(len(data))
        x_new = np.linspace(0, len(data) - 1, n_out)
        data = np.stack([np.interp(x_new, x_old, data[:, c]) for c in range(data.shape[1])], axis=1)
    return np.ascontiguousarray(data, dtype=np.float32)


class SoundCache:
    def __init__(self):
        self.lock = threading.Lock()
        self.raw = {}
        self.converted = {}

    def get(self, path, sr, channels):
        key = (path, sr, channels)
        with self.lock:
            if key in self.converted:
                return self.converted[key]
            raw = self.raw.get(path)
        if raw is None:
            raw = load_audio(path)
        data = convert(raw[0], raw[1], sr, channels)
        with self.lock:
            self.raw[path] = raw
            self.converted[key] = data
        return data

    def preload(self, path):
        with self.lock:
            if path in self.raw:
                return
        raw = load_audio(path)
        with self.lock:
            self.raw[path] = raw


class OutputBus:
    """One output device that mixes any number of playing sounds."""

    def __init__(self):
        self.lock = threading.Lock()
        self.voices = []  # [data, pos, gain, sound_id]
        self.stream = None
        self.samplerate = 48000
        self.channels = 2

    def open(self, device_index):
        self.close()
        if device_index is None:
            return
        info = sd.query_devices(device_index)
        self.channels = max(1, min(2, int(info["max_output_channels"])))
        self.samplerate = int(info["default_samplerate"])
        self.stream = sd.OutputStream(
            device=device_index, samplerate=self.samplerate, channels=self.channels,
            dtype="float32", callback=self._callback, latency="low",
        )
        self.stream.start()

    def close(self):
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None
        self.stop_all()

    def play(self, data, gain, sound_id):
        with self.lock:
            self.voices.append([data, 0, gain, sound_id])

    def stop_all(self):
        with self.lock:
            self.voices.clear()

    def _callback(self, outdata, frames, time_info, status):
        out = np.zeros((frames, self.channels), dtype=np.float32)
        with self.lock:
            alive = []
            for voice in self.voices:
                data, pos, gain = voice[0], voice[1], voice[2]
                chunk = data[pos:pos + frames]
                out[:len(chunk)] += chunk * gain
                voice[1] = pos + frames
                if voice[1] < len(data):
                    alive.append(voice)
            self.voices = alive
        np.clip(out, -1.0, 1.0, out=out)
        outdata[:] = out


# ------------------------------------------------------------------ app ----

def list_output_devices():
    hostapis = sd.query_hostapis()
    devices = []
    for i, d in enumerate(sd.query_devices()):
        if d["max_output_channels"] > 0:
            label = f"{d['name']}  [{hostapis[d['hostapi']]['name']}]"
            devices.append((label, i))
    return devices


def load_config():
    cfg = {"sounds": [], "device": "", "device2": "", "volume": 80, "stop_hotkey": "", "overlap": False}
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg.update(json.load(f))
    except FileNotFoundError:
        pass
    except Exception as e:
        print("Could not read config:", e)
    return cfg


class App:
    def __init__(self, root):
        self.root = root
        self.cfg = load_config()
        self.cache = SoundCache()
        self.buses = [OutputBus(), OutputBus()]
        self.messages = queue.Queue()
        self.devices = list_output_devices()
        self.capturing = False

        root.title("Soundboard")
        root.geometry("640x460")
        root.minsize(480, 320)
        self._build_ui()
        self._refresh_list()
        self._open_devices()
        self._register_hotkeys()
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        root.after(100, self._poll_messages)
        if keyboard is None:
            self._status("Hotkeys unavailable: install the 'keyboard' package.")

    # --- UI ---------------------------------------------------------------
    def _build_ui(self):
        top = ttk.Frame(self.root, padding=8)
        top.pack(fill="x")
        labels = [label for label, _ in self.devices]

        ttk.Label(top, text="Play to:").grid(row=0, column=0, sticky="w")
        self.dev_var = tk.StringVar(value=self._initial_device("device", default_output=True))
        cb = ttk.Combobox(top, textvariable=self.dev_var, values=[NONE_DEVICE] + labels, state="readonly")
        cb.grid(row=0, column=1, sticky="ew", padx=6)
        cb.bind("<<ComboboxSelected>>", lambda e: self._open_devices())

        ttk.Label(top, text="Also play to:").grid(row=1, column=0, sticky="w", pady=(4, 0))
        self.dev2_var = tk.StringVar(value=self._initial_device("device2", default_output=False))
        cb2 = ttk.Combobox(top, textvariable=self.dev2_var, values=[NONE_DEVICE] + labels, state="readonly")
        cb2.grid(row=1, column=1, sticky="ew", padx=6, pady=(4, 0))
        cb2.bind("<<ComboboxSelected>>", lambda e: self._open_devices())

        ttk.Label(top, text="Volume:").grid(row=0, column=2, sticky="e")
        self.vol_var = tk.IntVar(value=int(self.cfg.get("volume", 80)))
        ttk.Scale(top, from_=0, to=100, variable=self.vol_var, length=110,
                  command=lambda v: self._save()).grid(row=0, column=3, padx=(4, 0))
        top.columnconfigure(1, weight=1)

        mid = ttk.Frame(self.root, padding=(8, 0))
        mid.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(mid, columns=("hotkey",), show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="Sound")
        self.tree.heading("hotkey", text="Hotkey")
        self.tree.column("#0", width=380)
        self.tree.column("hotkey", width=160, anchor="center")
        sb = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda e: self._play_selected())
        self.tree.bind("<Return>", lambda e: self._play_selected())
        self.tree.bind("<Delete>", lambda e: self._remove())

        btns = ttk.Frame(self.root, padding=8)
        btns.pack(fill="x")
        for text, cmd in [
            ("Add files", self._add_files), ("Add folder", self._add_folder),
            ("Remove", self._remove), ("Rename", self._rename),
            ("Set hotkey", self._set_hotkey), ("Clear hotkey", self._clear_hotkey),
        ]:
            ttk.Button(btns, text=text, command=cmd).pack(side="left", padx=(0, 4))

        bottom = ttk.Frame(self.root, padding=(8, 0, 8, 8))
        bottom.pack(fill="x")
        ttk.Button(bottom, text="▶ Play", command=self._play_selected).pack(side="left")
        ttk.Button(bottom, text="■ Stop all", command=self.stop_all).pack(side="left", padx=4)
        self.stop_btn = ttk.Button(bottom, command=self._set_stop_hotkey)
        self.stop_btn.pack(side="left")
        self.overlap_var = tk.BooleanVar(value=bool(self.cfg.get("overlap", False)))
        ttk.Checkbutton(bottom, text="Allow overlapping sounds", variable=self.overlap_var,
                        command=self._save).pack(side="left", padx=8)
        self._update_stop_label()

        self.status_var = tk.StringVar(value="Add sounds, select one and click 'Set hotkey'.")
        ttk.Label(self.root, textvariable=self.status_var, relief="sunken", anchor="w",
                  padding=(6, 2)).pack(fill="x", side="bottom")

    def _initial_device(self, key, default_output):
        labels = {label for label, _ in self.devices}
        saved = self.cfg.get(key, "")
        if saved in labels or saved == NONE_DEVICE:
            return saved
        if default_output:
            try:
                idx = sd.default.device[1]
                for label, i in self.devices:
                    if i == idx:
                        return label
            except Exception:
                pass
            return self.devices[0][0] if self.devices else NONE_DEVICE
        return NONE_DEVICE

    def _refresh_list(self):
        sel = self._selected_index()
        self.tree.delete(*self.tree.get_children())
        for i, s in enumerate(self.cfg["sounds"]):
            self.tree.insert("", "end", iid=str(i), text=s["name"], values=(s.get("hotkey") or "",))
        if sel is not None and sel < len(self.cfg["sounds"]):
            self.tree.selection_set(str(sel))
            self.tree.see(str(sel))

    def _selected_index(self):
        sel = self.tree.selection() if hasattr(self, "tree") else ()
        return int(sel[0]) if sel else None

    def _update_stop_label(self):
        hk = self.cfg.get("stop_hotkey") or "none"
        self.stop_btn.configure(text=f"Stop-all hotkey: {hk}")

    def _status(self, text):
        self.messages.put(text)  # thread-safe; shown by _poll_messages

    def _poll_messages(self):
        try:
            while True:
                self.status_var.set(self.messages.get_nowait())
        except queue.Empty:
            pass
        self.root.after(100, self._poll_messages)

    # --- persistence --------------------------------------------------------
    def _save(self):
        self.cfg["device"] = self.dev_var.get()
        self.cfg["device2"] = self.dev2_var.get()
        self.cfg["volume"] = int(self.vol_var.get())
        self.cfg["overlap"] = bool(self.overlap_var.get())
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, indent=2)
        except Exception as e:
            self._status(f"Could not save settings: {e}")

    # --- devices ------------------------------------------------------------
    def _device_index(self, label):
        for lbl, i in self.devices:
            if lbl == label:
                return i
        return None

    def _open_devices(self):
        for bus, var in zip(self.buses, (self.dev_var, self.dev2_var)):
            try:
                bus.open(self._device_index(var.get()))
            except Exception as e:
                bus.close()
                self._status(f"Could not open '{var.get()}': {e}")
        self._save()

    # --- sounds -------------------------------------------------------------
    def _add_paths(self, paths):
        existing = {s["path"] for s in self.cfg["sounds"]}
        added = 0
        for p in paths:
            p = os.path.abspath(p)
            if p in existing or os.path.splitext(p)[1].lower() not in AUDIO_EXTS:
                continue
            self.cfg["sounds"].append({"path": p, "name": os.path.splitext(os.path.basename(p))[0], "hotkey": ""})
            existing.add(p)
            added += 1
            threading.Thread(target=self._preload, args=(p,), daemon=True).start()
        self._refresh_list()
        self._save()
        self._status(f"Added {added} sound(s).")

    def _preload(self, path):
        try:
            self.cache.preload(path)
        except Exception as e:
            self._status(f"Can't load {os.path.basename(path)}: {e}")

    def _add_files(self):
        types = [("Audio", " ".join("*" + e for e in sorted(AUDIO_EXTS))), ("All files", "*.*")]
        paths = filedialog.askopenfilenames(title="Add sounds", filetypes=types)
        if paths:
            self._add_paths(paths)

    def _add_folder(self):
        folder = filedialog.askdirectory(title="Add all sounds in folder")
        if folder:
            paths = [os.path.join(folder, f) for f in sorted(os.listdir(folder))]
            self._add_paths(paths)

    def _remove(self):
        i = self._selected_index()
        if i is None:
            return
        del self.cfg["sounds"][i]
        self._refresh_list()
        self._register_hotkeys()
        self._save()

    def _rename(self):
        i = self._selected_index()
        if i is None:
            return
        s = self.cfg["sounds"][i]
        name = simpledialog.askstring("Rename", "Name:", initialvalue=s["name"], parent=self.root)
        if name:
            s["name"] = name.strip()
            self._refresh_list()
            self._save()

    # --- playback -----------------------------------------------------------
    def play_sound(self, sound):
        """Safe to call from the hotkey thread."""
        gain = self.vol_var.get() / 100.0
        if not self.overlap_var.get():
            self.stop_all()
        played = False
        for bus in self.buses:
            if bus.stream is None:
                continue
            try:
                data = self.cache.get(sound["path"], bus.samplerate, bus.channels)
            except Exception as e:
                self._status(f"Can't play {sound['name']}: {e}")
                return
            bus.play(data, gain, sound["path"])
            played = True
        self._status(f"Playing: {sound['name']}" if played else "No output device selected.")

    def _play_selected(self):
        i = self._selected_index()
        if i is not None:
            sound = self.cfg["sounds"][i]
            threading.Thread(target=self.play_sound, args=(sound,), daemon=True).start()

    def stop_all(self):
        for bus in self.buses:
            bus.stop_all()

    # --- hotkeys ------------------------------------------------------------
    def _register_hotkeys(self):
        if keyboard is None or self.capturing:
            return
        try:
            keyboard.unhook_all_hotkeys()
        except Exception:
            pass
        for s in self.cfg["sounds"]:
            if s.get("hotkey"):
                try:
                    keyboard.add_hotkey(s["hotkey"], self.play_sound, args=(s,))
                except Exception as e:
                    self._status(f"Bad hotkey '{s['hotkey']}': {e}")
        if self.cfg.get("stop_hotkey"):
            try:
                keyboard.add_hotkey(self.cfg["stop_hotkey"], self.stop_all)
            except Exception as e:
                self._status(f"Bad hotkey '{self.cfg['stop_hotkey']}': {e}")

    def _capture_hotkey(self, on_done):
        """Show a prompt, wait for a key combo, then call on_done(hotkey or None)."""
        if keyboard is None:
            messagebox.showerror("Hotkeys", "Install the 'keyboard' package to use hotkeys.")
            return
        if self.capturing:
            return
        self.capturing = True
        try:
            keyboard.unhook_all_hotkeys()
        except Exception:
            pass
        win = tk.Toplevel(self.root)
        win.title("Set hotkey")
        win.transient(self.root)
        win.resizable(False, False)
        ttk.Label(win, text="Press the key or key combination now...\n(Esc to cancel)",
                  padding=20, justify="center").pack()
        win.grab_set()

        def worker():
            try:
                hk = keyboard.read_hotkey(suppress=False)
            except Exception:
                hk = None
            self.root.after(0, finish, hk)

        def finish(hk):
            win.destroy()
            self.capturing = False
            on_done(None if hk in (None, "", "esc") else hk)
            self._register_hotkeys()

        threading.Thread(target=worker, daemon=True).start()

    def _take_hotkey(self, hk):
        """Remove hk from anything else that uses it."""
        for s in self.cfg["sounds"]:
            if s.get("hotkey") == hk:
                s["hotkey"] = ""
        if self.cfg.get("stop_hotkey") == hk:
            self.cfg["stop_hotkey"] = ""

    def _set_hotkey(self):
        i = self._selected_index()
        if i is None:
            messagebox.showinfo("Set hotkey", "Select a sound first.")
            return

        def done(hk):
            if hk:
                self._take_hotkey(hk)
                self.cfg["sounds"][i]["hotkey"] = hk
                self._status(f"'{self.cfg['sounds'][i]['name']}' -> {hk}")
            self._refresh_list()
            self._update_stop_label()
            self._save()

        self._capture_hotkey(done)

    def _clear_hotkey(self):
        i = self._selected_index()
        if i is None:
            return
        self.cfg["sounds"][i]["hotkey"] = ""
        self._refresh_list()
        self._register_hotkeys()
        self._save()

    def _set_stop_hotkey(self):
        def done(hk):
            if hk:
                self._take_hotkey(hk)
                self.cfg["stop_hotkey"] = hk
            self._refresh_list()
            self._update_stop_label()
            self._save()

        self._capture_hotkey(done)

    def _on_close(self):
        self._save()
        if keyboard is not None:
            try:
                keyboard.unhook_all()
            except Exception:
                pass
        for bus in self.buses:
            bus.close()
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        ttk.Style().theme_use("vista")
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
