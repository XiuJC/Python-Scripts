import json
import os
import queue
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
from pynput import keyboard, mouse

import bss_field_walk as fw

MODE_AUTOHOLD = "autohold"
MODE_FIELD_WALK = "field_walk"


class AutomationEngine:
    """Runs either Auto-Hold or Field Walk on a background thread at ~0% CPU."""

    def __init__(self, on_event):
        self.on_event = on_event  # Thread-safe callback(kind, payload)
        self.mouse_ctrl = mouse.Controller()
        self.key_ctrl = keyboard.Controller()

        self.state_lock = threading.Lock()
        self.run_event = threading.Event()
        self.stop_event = threading.Event()

        self.is_running = False
        self.session_id = 0
        self.active_keys = set()
        self.m1_held = False
        self.last_f6_time = 0.0

        self.mode = MODE_AUTOHOLD
        self.config = dict(fw.DEFAULT_CONFIG)
        self.patterns = fw.build_patterns(self.config)

        self._worker = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker.start()

    def set_config(self, cfg):
        with self.state_lock:
            self.config = dict(cfg)
            self.patterns = fw.build_patterns(self.config)

    def set_mode(self, mode):
        if mode not in (MODE_AUTOHOLD, MODE_FIELD_WALK):
            return
        with self.state_lock:
            if self.mode == mode:
                return
            was_running = self.is_running
            self.mode = mode
        if was_running:
            self.stop("Mode changed")

    def _release_all_locked(self):
        for k in list(self.active_keys):
            self.key_ctrl.release(k)
        self.active_keys.clear()
        if self.m1_held:
            self.mouse_ctrl.release(mouse.Button.left)
            self.m1_held = False

    def start(self):
        with self.state_lock:
            if self.is_running:
                return
            self.session_id += 1
            self.is_running = True
            self.stop_event.clear()
            mode = self.mode
            cfg = self.config
            if mode == MODE_AUTOHOLD or cfg["hold_m1"]:
                self.mouse_ctrl.press(mouse.Button.left)
                self.m1_held = True
            self.run_event.set()

        if mode == MODE_AUTOHOLD:
            self.on_event("status", (True, MODE_AUTOHOLD))
            self.on_event("log", f"[+] Auto-Hold ON (refresh every {cfg['anti_afk_seconds']:g}s)")
        else:
            self.on_event("status", (True, MODE_FIELD_WALK))
            self.on_event("log", f"[+] Field Walk ON (pattern: {cfg['pattern']}, hold M1: {cfg['hold_m1']})")

    def stop(self, reason="Paused"):
        with self.state_lock:
            if not self.is_running and not self.active_keys and not self.m1_held:
                return
            self.session_id += 1
            self.is_running = False
            self.stop_event.set()
            self.run_event.clear()
            self._release_all_locked()

        self.on_event("status", (False, self.mode))
        self.on_event("log", f"[-] Stopped ({reason})")

    def toggle(self):
        with self.state_lock:
            running = self.is_running
        if running:
            self.stop("Paused")
        else:
            self.start()

    def handle_hotkey(self, key):
        if key == keyboard.Key.f6:
            now = time.monotonic()
            if now - self.last_f6_time < 0.3:
                return
            self.last_f6_time = now
            self.toggle()
        elif key == keyboard.Key.esc:
            with self.state_lock:
                running = self.is_running
            if running:
                self.stop("Emergency Release")

    def _hold_step(self, my_session, keys, duration):
        with self.state_lock:
            if not self.is_running or self.session_id != my_session:
                return False
            for k in keys:
                self.key_ctrl.press(k)
                self.active_keys.add(k)

        stopped = self.stop_event.wait(duration)

        with self.state_lock:
            for k in keys:
                if k in self.active_keys:
                    self.key_ctrl.release(k)
                    self.active_keys.discard(k)

        return not stopped

    def _refresh_m1(self, my_session, should_press):
        with self.state_lock:
            if not self.is_running or self.session_id != my_session or not self.m1_held:
                return
            self.mouse_ctrl.release(mouse.Button.left)
            self.m1_held = False

        if self.stop_event.wait(0.1):
            return

        with self.state_lock:
            if self.is_running and self.session_id == my_session and should_press:
                self.mouse_ctrl.press(mouse.Button.left)
                self.m1_held = True

    def _run_autohold(self, my_session, cfg):
        anti_afk = cfg["anti_afk_seconds"]
        while not self.stop_event.wait(anti_afk):
            with self.state_lock:
                if not self.is_running or self.session_id != my_session:
                    break
            self.on_event("log", "[*] Anti-idle: refreshing M1 hold...")
            self._refresh_m1(my_session, True)

    def _run_field_walk(self, my_session, cfg, patterns):
        pattern = cfg["pattern"]
        hold_m1 = cfg["hold_m1"]
        pause_between = cfg["pause_between_steps"]
        anti_afk = cfg["anti_afk_seconds"]
        use_rhythm = cfg["use_rhythm"]
        normal_secs = cfg["normal_phase_seconds"]
        short_secs = cfg["short_phase_seconds"]
        short_scale = cfg["short_phase_scale"]
        anchor_corner = cfg["anchor_corner"]
        anchor_time = cfg["corner_anchor_time"]
        anchor_every = cfg["anchor_every_loops"]

        steps = patterns[pattern]
        loops_done = 0
        last_m1_refresh = time.monotonic()
        phase_is_short = False
        phase_started = time.monotonic()

        while True:
            with self.state_lock:
                if not self.is_running or self.session_id != my_session:
                    break

            if use_rhythm:
                now = time.monotonic()
                elapsed = now - phase_started
                if not phase_is_short and elapsed >= normal_secs:
                    phase_is_short = True
                    phase_started = now
                    if short_scale == 0:
                        self.on_event("log", f"[*] Rhythm: standing still for {short_secs:g}s...")
                    else:
                        self.on_event("log", f"[*] Rhythm: short steps ({short_scale:g}x) for {short_secs:g}s...")
                elif phase_is_short and elapsed >= short_secs:
                    phase_is_short = False
                    phase_started = now
                    self.on_event("log", f"[*] Rhythm: back to normal steps for {normal_secs:g}s...")

            step_scale = short_scale if (use_rhythm and phase_is_short) else 1.0

            if step_scale == 0:
                if hold_m1 and (time.monotonic() - last_m1_refresh) >= anti_afk:
                    self.on_event("log", "[*] Anti-idle: refreshing M1 hold...")
                    self._refresh_m1(my_session, hold_m1)
                    last_m1_refresh = time.monotonic()
                remaining = max(0.0, short_secs - (time.monotonic() - phase_started))
                wait_for = min(remaining, anti_afk) if hold_m1 else remaining
                if wait_for > 0 and self.stop_event.wait(wait_for):
                    break
                continue

            for idx, (keys, duration) in enumerate(steps):
                if hold_m1 and (time.monotonic() - last_m1_refresh) >= anti_afk:
                    self.on_event("log", "[*] Anti-idle: refreshing M1 hold...")
                    self._refresh_m1(my_session, hold_m1)
                    last_m1_refresh = time.monotonic()

                scaled_duration = duration if (idx == 0 and pattern == "corner_box") else duration * step_scale
                if not self._hold_step(my_session, keys, scaled_duration):
                    break

                if pause_between > 0 and self.stop_event.wait(pause_between):
                    break
            else:
                loops_done += 1
                if (
                    pattern != "corner_box"
                    and anchor_corner
                    and anchor_every > 0
                    and loops_done % anchor_every == 0
                ):
                    self.on_event("log", "[*] Drift reset: nudging into corner anchor...")
                    self._hold_step(my_session, tuple(anchor_corner), anchor_time)
                continue

            break

    def _worker_loop(self):
        while True:
            self.run_event.wait()
            with self.state_lock:
                if not self.is_running:
                    continue
                my_session = self.session_id
                mode = self.mode
                cfg = self.config
                patterns = self.patterns

            if mode == MODE_AUTOHOLD:
                self._run_autohold(my_session, cfg)
            else:
                self._run_field_walk(my_session, cfg, patterns)


class BSSApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Bee Swarm Helper")
        self.root.resizable(False, False)

        self.config_path = os.path.join(fw.get_app_dir(), "config.json")
        self.ui_queue = queue.Queue()
        self.engine = AutomationEngine(self._enqueue_event)

        self._load_initial_config()
        self._build_ui()
        self._sync_mode_state()

        self.listener = keyboard.Listener(on_press=self.engine.handle_hotkey)
        self.listener.start()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(150, self._poll_queue)
        self._append_log("Ready. Press F6 in Roblox to toggle, or Esc to emergency stop.")

    def _load_initial_config(self):
        try:
            self.initial_cfg = fw.load_config(self.config_path)
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            self.initial_cfg = dict(fw.DEFAULT_CONFIG)
            messagebox.showwarning(
                "Config Warning",
                f"Could not read {self.config_path}:\n{exc}\n\nUsing default settings.",
            )
        self.engine.set_config(self.initial_cfg)

    def _build_ui(self):
        style = ttk.Style(self.root)
        if "vista" in style.theme_names():
            style.theme_use("vista")

        outer = ttk.Frame(self.root, padding=12)
        outer.grid(row=0, column=0, sticky="nsew")

        # Status header
        status_frame = ttk.Frame(outer)
        status_frame.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        status_frame.columnconfigure(0, weight=1)

        self.status_label = tk.Label(
            status_frame,
            text="STOPPED",
            font=("Segoe UI", 12, "bold"),
            fg="#444444",
            bg="#E9ECEF",
            pady=6,
        )
        self.status_label.grid(row=0, column=0, sticky="ew")

        ttk.Label(
            status_frame,
            text="F6: Start / Stop   |   Esc: Emergency Stop",
            foreground="#666666",
            anchor="center",
        ).grid(row=1, column=0, sticky="ew", pady=(4, 0))

        # Mode selector
        mode_box = ttk.LabelFrame(outer, text="Mode", padding=8)
        mode_box.grid(row=1, column=0, sticky="ew", pady=(0, 8))

        self.mode_var = tk.StringVar(value=MODE_AUTOHOLD)
        ttk.Radiobutton(
            mode_box,
            text="Auto-Hold Only (stand still + M1 + anti-AFK)",
            value=MODE_AUTOHOLD,
            variable=self.mode_var,
            command=self._on_mode_change,
        ).grid(row=0, column=0, sticky="w", pady=(0, 2))
        ttk.Radiobutton(
            mode_box,
            text="Field Walk (move in pattern + M1 + rhythm cooldown)",
            value=MODE_FIELD_WALK,
            variable=self.mode_var,
            command=self._on_mode_change,
        ).grid(row=1, column=0, sticky="w")

        # Shared anti-AFK
        shared_box = ttk.LabelFrame(outer, text="Anti-AFK", padding=8)
        shared_box.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(shared_box, text="Refresh M1 every (s):").grid(row=0, column=0, sticky="w")
        self.anti_afk_var = tk.StringVar(value=str(self.initial_cfg["anti_afk_seconds"]))
        ttk.Entry(shared_box, textvariable=self.anti_afk_var, width=10).grid(row=0, column=1, padx=(8, 0), sticky="w")

        # Field walk settings
        self.walk_box = ttk.LabelFrame(outer, text="Field Walk Settings", padding=8)
        self.walk_box.grid(row=3, column=0, sticky="ew", pady=(0, 8))
        self.walk_widgets = []

        def track(widget):
            self.walk_widgets.append(widget)
            return widget

        cfg = self.initial_cfg
        self.pattern_var = tk.StringVar(value=cfg["pattern"])
        self.hold_m1_var = tk.BooleanVar(value=cfg["hold_m1"])
        self.step_time_var = tk.StringVar(value=str(cfg["step_time"]))
        self.sweep_time_var = tk.StringVar(value=str(cfg["sweep_time"]))
        self.lane_shift_var = tk.StringVar(value=str(cfg["lane_shift_time"]))
        self.pause_var = tk.StringVar(value=str(cfg["pause_between_steps"]))

        self.use_rhythm_var = tk.BooleanVar(value=cfg["use_rhythm"])
        self.normal_phase_var = tk.StringVar(value=str(cfg["normal_phase_seconds"]))
        self.short_phase_var = tk.StringVar(value=str(cfg["short_phase_seconds"]))
        self.short_scale_var = tk.StringVar(value=str(cfg["short_phase_scale"]))

        self.anchor_corner_var = tk.StringVar(value=cfg["anchor_corner"] or "None")
        self.anchor_time_var = tk.StringVar(value=str(cfg["corner_anchor_time"]))
        self.anchor_every_var = tk.StringVar(value=str(cfg["anchor_every_loops"]))

        track(ttk.Label(self.walk_box, text="Pattern:")).grid(row=0, column=0, sticky="w", pady=2)
        pat_cb = track(ttk.Combobox(self.walk_box, textvariable=self.pattern_var, values=list(fw.VALID_PATTERNS), state="readonly", width=16))
        pat_cb.grid(row=0, column=1, sticky="w", padx=(6, 12), pady=2)
        self.pattern_cb = pat_cb

        hold_chk = track(ttk.Checkbutton(self.walk_box, text="Hold M1", variable=self.hold_m1_var))
        hold_chk.grid(row=0, column=2, columnspan=2, sticky="w", pady=2)

        track(ttk.Label(self.walk_box, text="Step time (s):")).grid(row=1, column=0, sticky="w", pady=2)
        track(ttk.Entry(self.walk_box, textvariable=self.step_time_var, width=9)).grid(row=1, column=1, sticky="w", padx=(6, 12), pady=2)
        track(ttk.Label(self.walk_box, text="Pause (s):")).grid(row=1, column=2, sticky="w", pady=2)
        track(ttk.Entry(self.walk_box, textvariable=self.pause_var, width=9)).grid(row=1, column=3, sticky="w", padx=(6, 0), pady=2)

        track(ttk.Label(self.walk_box, text="Snake sweep (s):")).grid(row=2, column=0, sticky="w", pady=2)
        track(ttk.Entry(self.walk_box, textvariable=self.sweep_time_var, width=9)).grid(row=2, column=1, sticky="w", padx=(6, 12), pady=2)
        track(ttk.Label(self.walk_box, text="Lane shift (s):")).grid(row=2, column=2, sticky="w", pady=2)
        track(ttk.Entry(self.walk_box, textvariable=self.lane_shift_var, width=9)).grid(row=2, column=3, sticky="w", padx=(6, 0), pady=2)

        track(ttk.Separator(self.walk_box, orient="horizontal")).grid(row=3, column=0, columnspan=4, sticky="ew", pady=6)

        rhythm_chk = track(ttk.Checkbutton(self.walk_box, text="Enable rhythm cooldown (for Haste tokens)", variable=self.use_rhythm_var))
        rhythm_chk.grid(row=4, column=0, columnspan=4, sticky="w", pady=(0, 2))

        track(ttk.Label(self.walk_box, text="Normal (s):")).grid(row=5, column=0, sticky="w", pady=2)
        track(ttk.Entry(self.walk_box, textvariable=self.normal_phase_var, width=9)).grid(row=5, column=1, sticky="w", padx=(6, 12), pady=2)
        track(ttk.Label(self.walk_box, text="Short (s):")).grid(row=5, column=2, sticky="w", pady=2)
        track(ttk.Entry(self.walk_box, textvariable=self.short_phase_var, width=9)).grid(row=5, column=3, sticky="w", padx=(6, 0), pady=2)

        track(ttk.Label(self.walk_box, text="Short scale:")).grid(row=6, column=0, sticky="w", pady=2)
        track(ttk.Entry(self.walk_box, textvariable=self.short_scale_var, width=9)).grid(row=6, column=1, sticky="w", padx=(6, 12), pady=2)
        track(ttk.Label(self.walk_box, text="(0 = stand still)", foreground="#666666")).grid(row=6, column=2, columnspan=2, sticky="w", pady=2)

        track(ttk.Separator(self.walk_box, orient="horizontal")).grid(row=7, column=0, columnspan=4, sticky="ew", pady=6)

        track(ttk.Label(self.walk_box, text="Anchor corner:")).grid(row=8, column=0, sticky="w", pady=2)
        anchor_cb = track(ttk.Combobox(self.walk_box, textvariable=self.anchor_corner_var, values=["None", *fw.CORNER_ROUTES.keys()], state="readonly", width=9))
        anchor_cb.grid(row=8, column=1, sticky="w", padx=(6, 12), pady=2)
        self.anchor_cb = anchor_cb
        track(ttk.Label(self.walk_box, text="Anchor time (s):")).grid(row=8, column=2, sticky="w", pady=2)
        track(ttk.Entry(self.walk_box, textvariable=self.anchor_time_var, width=9)).grid(row=8, column=3, sticky="w", padx=(6, 0), pady=2)

        track(ttk.Label(self.walk_box, text="Every N loops:")).grid(row=9, column=0, sticky="w", pady=2)
        track(ttk.Entry(self.walk_box, textvariable=self.anchor_every_var, width=9)).grid(row=9, column=1, sticky="w", padx=(6, 12), pady=2)
        track(ttk.Label(self.walk_box, text="(walled corners only)", foreground="#666666")).grid(row=9, column=2, columnspan=2, sticky="w", pady=2)

        # Action buttons
        btn_frame = ttk.Frame(outer)
        btn_frame.grid(row=4, column=0, sticky="ew", pady=(0, 8))
        btn_frame.columnconfigure(0, weight=1)
        btn_frame.columnconfigure(1, weight=1)

        self.toggle_btn = ttk.Button(btn_frame, text="Start (F6)", command=self._on_toggle_btn)
        self.toggle_btn.grid(row=0, column=0, sticky="ew", padx=(0, 4))

        ttk.Button(btn_frame, text="Save config.json", command=self._on_save_btn).grid(row=0, column=1, sticky="ew", padx=(4, 0))

        # Compact activity log
        log_box = ttk.LabelFrame(outer, text="Log", padding=6)
        log_box.grid(row=5, column=0, sticky="ew")
        self.log_text = tk.Text(log_box, height=5, width=52, state="disabled", wrap="word", font=("Consolas", 9))
        self.log_text.grid(row=0, column=0, sticky="ew")

    def _sync_mode_state(self):
        is_walk = self.mode_var.get() == MODE_FIELD_WALK
        for w in self.walk_widgets:
            if w in (self.pattern_cb, self.anchor_cb):
                w.configure(state="readonly" if is_walk else "disabled")
            else:
                try:
                    w.configure(state="normal" if is_walk else "disabled")
                except tk.TclError:
                    pass

    def _on_mode_change(self):
        self.engine.set_mode(self.mode_var.get())
        self._sync_mode_state()

    def _parse_float(self, name, raw):
        try:
            return float(raw.strip())
        except ValueError:
            raise ValueError(f"{name} must be a number.")

    def _parse_int(self, name, raw):
        try:
            return int(raw.strip())
        except ValueError:
            raise ValueError(f"{name} must be a whole number.")

    def _read_and_validate_config(self):
        anchor_raw = self.anchor_corner_var.get().strip()
        cfg = {
            "pattern": self.pattern_var.get().strip(),
            "hold_m1": bool(self.hold_m1_var.get()),
            "step_time": self._parse_float("step_time", self.step_time_var.get()),
            "sweep_time": self._parse_float("sweep_time", self.sweep_time_var.get()),
            "lane_shift_time": self._parse_float("lane_shift_time", self.lane_shift_var.get()),
            "pause_between_steps": self._parse_float("pause_between_steps", self.pause_var.get()),
            "anti_afk_seconds": self._parse_float("anti_afk_seconds", self.anti_afk_var.get()),
            "use_rhythm": bool(self.use_rhythm_var.get()),
            "normal_phase_seconds": self._parse_float("normal_phase_seconds", self.normal_phase_var.get()),
            "short_phase_seconds": self._parse_float("short_phase_seconds", self.short_phase_var.get()),
            "short_phase_scale": self._parse_float("short_phase_scale", self.short_scale_var.get()),
            "anchor_corner": None if anchor_raw == "None" else anchor_raw,
            "corner_anchor_time": self._parse_float("corner_anchor_time", self.anchor_time_var.get()),
            "anchor_every_loops": self._parse_int("anchor_every_loops", self.anchor_every_var.get()),
        }
        fw.validate_config(cfg)
        return cfg

    def _apply_settings(self, save_to_disk=False):
        try:
            cfg = self._read_and_validate_config()
        except ValueError as exc:
            messagebox.showerror("Invalid Setting", str(exc))
            return False

        self.engine.set_config(cfg)
        if save_to_disk:
            try:
                with open(self.config_path, "w", encoding="utf-8") as f:
                    json.dump(cfg, f, indent=2)
                    f.write("\n")
                self._append_log(f"[*] Saved settings to {os.path.basename(self.config_path)}")
            except OSError as exc:
                messagebox.showerror("Save Error", f"Failed to save {self.config_path}:\n{exc}")
                return False
        return True

    def _on_save_btn(self):
        self._apply_settings(save_to_disk=True)

    def _on_toggle_btn(self):
        if self.engine.is_running:
            self.engine.stop("Paused")
            return
        if not self._apply_settings(save_to_disk=False):
            return
        self.engine.start()

    def _enqueue_event(self, kind, payload):
        self.ui_queue.put((kind, payload))

    def _update_status_ui(self, running, mode):
        if running:
            label = "RUNNING — Auto-Hold" if mode == MODE_AUTOHOLD else "RUNNING — Field Walk"
            self.status_label.configure(text=label, fg="#145A32", bg="#D4EFDF")
            self.toggle_btn.configure(text="Stop (F6)")
        else:
            self.status_label.configure(text="STOPPED", fg="#444444", bg="#E9ECEF")
            self.toggle_btn.configure(text="Start (F6)")

    def _append_log(self, msg):
        timestamp = time.strftime("%H:%M:%S")
        self.log_text.configure(state="normal")
        self.log_text.insert("end", f"[{timestamp}] {msg}\n")
        self.log_text.see("end")
        # Keep log buffer compact
        lines = int(self.log_text.index("end-1c").split(".")[0])
        if lines > 80:
            self.log_text.delete("1.0", f"{lines - 80}.0")
        self.log_text.configure(state="disabled")

    def _poll_queue(self):
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "status":
                    self._update_status_ui(*payload)
                elif kind == "log":
                    self._append_log(payload)
        except queue.Empty:
            pass
        self.root.after(150, self._poll_queue)

    def _on_close(self):
        self.engine.stop("Closing")
        self.listener.stop()
        self.root.destroy()


def main():
    root = tk.Tk()
    BSSApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
