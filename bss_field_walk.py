import json
import os
import sys
import threading
import time
from pynput import mouse, keyboard

# Default settings (saved to config.json on first run so you can edit them even with an .exe)
DEFAULT_CONFIG = {
    "pattern": "balanced_square",   # "balanced_square", "square", "snake", "diamond", or "corner_box"
    "hold_m1": True,                # Also hold left click while walking
    "step_time": 0.35,              # Shorter steps stay tighter on the field during Haste bursts
    "sweep_time": 1.0,              # Long row sweep time for "snake" (seconds)
    "lane_shift_time": 0.35,        # Short step between rows for "snake" (seconds)
    "pause_between_steps": 0.0,     # Optional tiny pause (seconds) between direction changes
    "anti_afk_seconds": 300,        # Refresh M1 every 5 minutes (WASD already resets AFK too)
    # Rhythm mode: alternates between normal steps and a shorter "cooldown" phase so Haste can fade
    "use_rhythm": True,
    "normal_phase_seconds": 120,    # Normal step length duration (seconds, e.g. 2 min)
    "short_phase_seconds": 30,      # Shorter step length duration (seconds, lets Haste fade)
    "short_phase_scale": 0.45,      # Step multiplier during short phase (0 = stand still)
    # Optional drift reset (ONLY use if you stand against TWO solid walls/fences at that corner!):
    # Options: null (disabled), "wa" (top-left), "wd" (top-right), "sa" (bottom-left), "sd" (bottom-right)
    "anchor_corner": None,
    "corner_anchor_time": 0.8,      # Seconds to push into the corner (only when anchor_corner is set)
    "anchor_every_loops": 1,        # For non-"corner_box" patterns: re-align every N loops
}

CORNER_ROUTES = {
    "wa": [("d",), ("s",), ("a",), ("w",)],
    "wd": [("a",), ("s",), ("d",), ("w",)],
    "sa": [("d",), ("w",), ("a",), ("s",)],
    "sd": [("a",), ("w",), ("d",), ("s",)],
}

VALID_PATTERNS = ("balanced_square", "corner_box", "square", "snake", "diamond")


def get_app_dir():
    """Return folder containing the script or PyInstaller .exe."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _is_number(val):
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def load_config(path):
    """Load config.json next to the script/.exe, creating it with defaults if missing."""
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(DEFAULT_CONFIG, f, indent=2)
            f.write("\n")
        print(f"[*] Created default config file: {path}")
        return dict(DEFAULT_CONFIG)

    with open(path, "r", encoding="utf-8") as f:
        user_cfg = json.load(f)

    if not isinstance(user_cfg, dict):
        raise ValueError("config.json must contain a JSON object ({ ... }).")

    unknown = [k for k in user_cfg if k not in DEFAULT_CONFIG]
    if unknown:
        print(f"[!] Warning: ignoring unknown config key(s): {', '.join(unknown)}")

    cfg = dict(DEFAULT_CONFIG)
    for k in DEFAULT_CONFIG:
        if k in user_cfg:
            cfg[k] = user_cfg[k]

    validate_config(cfg)
    return cfg


def validate_config(cfg):
    if cfg["pattern"] not in VALID_PATTERNS:
        raise ValueError(f"Unknown pattern {cfg['pattern']!r}. Choose from: {', '.join(VALID_PATTERNS)}")

    anchor = cfg["anchor_corner"]
    if anchor is not None and anchor not in CORNER_ROUTES:
        raise ValueError(f"Unknown anchor_corner {anchor!r}. Choose from: {', '.join(CORNER_ROUTES)} or null")
    if cfg["pattern"] == "corner_box" and anchor is None:
        raise ValueError('pattern="corner_box" requires anchor_corner ("wa", "wd", "sa", or "sd").')

    for bool_key in ("hold_m1", "use_rhythm"):
        if not isinstance(cfg[bool_key], bool):
            raise ValueError(f"{bool_key} must be true or false.")

    for pos_key in ("step_time", "sweep_time", "lane_shift_time", "anti_afk_seconds", "corner_anchor_time"):
        if not _is_number(cfg[pos_key]) or cfg[pos_key] <= 0:
            raise ValueError(f"{pos_key} must be a number > 0.")

    if not _is_number(cfg["pause_between_steps"]) or cfg["pause_between_steps"] < 0:
        raise ValueError("pause_between_steps must be a number >= 0.")

    if not isinstance(cfg["anchor_every_loops"], int) or isinstance(cfg["anchor_every_loops"], bool) or cfg["anchor_every_loops"] < 0:
        raise ValueError("anchor_every_loops must be an integer >= 0.")

    if cfg["use_rhythm"]:
        for pos_key in ("normal_phase_seconds", "short_phase_seconds"):
            if not _is_number(cfg[pos_key]) or cfg[pos_key] <= 0:
                raise ValueError(f"{pos_key} must be a number > 0.")
        if not _is_number(cfg["short_phase_scale"]) or cfg["short_phase_scale"] < 0:
            raise ValueError("short_phase_scale must be a number >= 0.")


def build_patterns(cfg):
    step_time = cfg["step_time"]
    sweep_time = cfg["sweep_time"]
    lane_shift_time = cfg["lane_shift_time"]
    anchor = cfg["anchor_corner"]
    anchor_time = cfg["corner_anchor_time"]

    return {
        # Sweeps a figure-8 around your starting spot: W->D->S->A then exact reverse A->S->D->W
        # (cancels linear speed drift like Haste fading in/out, without pushing into walls)
        "balanced_square": [
            (("w",), step_time),
            (("d",), step_time),
            (("s",), step_time),
            (("a",), step_time * 2),
            (("s",), step_time),
            (("d",), step_time),
            (("w",), step_time),
        ],
        # Haste-safe loop ONLY for walled corners: re-pins to anchor_corner every loop
        "corner_box": (
            [(tuple(anchor), anchor_time)]
            + [(keys, step_time) for keys in CORNER_ROUTES[anchor]]
            if anchor in CORNER_ROUTES
            else []
        ),
        # Walks around the field in a closed square loop
        "square": [
            (("w",), step_time),
            (("d",), step_time),
            (("s",), step_time),
            (("a",), step_time),
        ],
        # Sweeps back and forth in rows (simplified e_lol-style), returning to start
        "snake": [
            (("d",), sweep_time),
            (("w",), lane_shift_time),
            (("a",), sweep_time),
            (("w",), lane_shift_time),
            (("d",), sweep_time),
            (("s",), lane_shift_time),
            (("a",), sweep_time),
            (("s",), lane_shift_time),
        ],
        # Walks diagonally around a sprinkler/center
        "diamond": [
            (("w", "d"), step_time),
            (("s", "d"), step_time),
            (("s", "a"), step_time),
            (("w", "a"), step_time),
        ],
    }


CONFIG = dict(DEFAULT_CONFIG)
PATTERNS = build_patterns(CONFIG)

mouse_ctrl = mouse.Controller()
key_ctrl = keyboard.Controller()

state_lock = threading.Lock()
run_event = threading.Event()
stop_event = threading.Event()

is_running = False
session_id = 0
active_keys = set()
m1_held = False
last_f6_time = 0.0


def _release_all_locked():
    """Release every held movement key and M1. Must be called with state_lock held."""
    global m1_held
    for k in list(active_keys):
        key_ctrl.release(k)
    active_keys.clear()
    if m1_held:
        mouse_ctrl.release(mouse.Button.left)
        m1_held = False


def start_session():
    global is_running, session_id, m1_held
    with state_lock:
        if is_running:
            return
        session_id += 1
        is_running = True
        stop_event.clear()
        if CONFIG["hold_m1"]:
            mouse_ctrl.press(mouse.Button.left)
            m1_held = True
        run_event.set()
    print(f"[+] Field walk ON (pattern: {CONFIG['pattern']}, hold M1: {CONFIG['hold_m1']})")


def stop_session(reason="Paused"):
    global is_running, session_id
    with state_lock:
        if not is_running and not active_keys and not m1_held:
            return
        session_id += 1
        is_running = False
        stop_event.set()
        run_event.clear()
        _release_all_locked()
    print(f"[-] Field walk OFF ({reason})")


def hold_step(my_session, keys, duration):
    """Hold a set of keys for `duration` seconds, aborting immediately on stop."""
    with state_lock:
        if not is_running or session_id != my_session:
            return False
        for k in keys:
            key_ctrl.press(k)
            active_keys.add(k)

    # Event.wait uses OS wait (0% CPU) and wakes instantly if stopped
    stopped = stop_event.wait(duration)

    with state_lock:
        for k in keys:
            if k in active_keys:
                key_ctrl.release(k)
                active_keys.discard(k)

    return not stopped


def refresh_m1(my_session):
    """Briefly release and re-press M1 to keep the hold fresh."""
    global m1_held
    with state_lock:
        if not is_running or session_id != my_session or not m1_held:
            return
        mouse_ctrl.release(mouse.Button.left)
        m1_held = False

    if stop_event.wait(0.1):
        return

    with state_lock:
        if is_running and session_id == my_session and CONFIG["hold_m1"]:
            mouse_ctrl.press(mouse.Button.left)
            m1_held = True


def walk_worker():
    while True:
        # Sleeps completely (0% CPU) while paused
        run_event.wait()

        with state_lock:
            if not is_running:
                continue
            my_session = session_id

        pattern = CONFIG["pattern"]
        hold_m1 = CONFIG["hold_m1"]
        pause_between = CONFIG["pause_between_steps"]
        anti_afk = CONFIG["anti_afk_seconds"]
        use_rhythm = CONFIG["use_rhythm"]
        normal_secs = CONFIG["normal_phase_seconds"]
        short_secs = CONFIG["short_phase_seconds"]
        short_scale = CONFIG["short_phase_scale"]
        anchor_corner = CONFIG["anchor_corner"]
        anchor_time = CONFIG["corner_anchor_time"]
        anchor_every = CONFIG["anchor_every_loops"]

        steps = PATTERNS[pattern]
        loops_done = 0
        last_m1_refresh = time.monotonic()
        phase_is_short = False
        phase_started = time.monotonic()

        while True:
            with state_lock:
                if not is_running or session_id != my_session:
                    break

            # Switch rhythm phase only BETWEEN complete loops so each loop stays closed/symmetric
            if use_rhythm:
                now = time.monotonic()
                elapsed = now - phase_started
                if not phase_is_short and elapsed >= normal_secs:
                    phase_is_short = True
                    phase_started = now
                    if short_scale == 0:
                        print(f"[*] Rhythm: standing still for {short_secs:g}s (letting Haste fade)...")
                    else:
                        print(f"[*] Rhythm: short steps ({short_scale:g}x) for {short_secs:g}s (letting Haste fade)...")
                elif phase_is_short and elapsed >= short_secs:
                    phase_is_short = False
                    phase_started = now
                    print(f"[*] Rhythm: back to normal steps for {normal_secs:g}s...")

            step_scale = short_scale if (use_rhythm and phase_is_short) else 1.0

            if step_scale == 0:
                if hold_m1 and (time.monotonic() - last_m1_refresh) >= anti_afk:
                    print("[*] Refreshing M1 hold...")
                    refresh_m1(my_session)
                    last_m1_refresh = time.monotonic()
                remaining = max(0.0, short_secs - (time.monotonic() - phase_started))
                wait_for = min(remaining, anti_afk) if hold_m1 else remaining
                if wait_for > 0 and stop_event.wait(wait_for):
                    break
                continue

            for idx, (keys, duration) in enumerate(steps):
                if hold_m1 and (time.monotonic() - last_m1_refresh) >= anti_afk:
                    print("[*] Refreshing M1 hold...")
                    refresh_m1(my_session)
                    last_m1_refresh = time.monotonic()

                # Keep corner anchor at full duration when scaling "corner_box"
                scaled_duration = duration if (idx == 0 and pattern == "corner_box") else duration * step_scale
                if not hold_step(my_session, keys, scaled_duration):
                    break

                if pause_between > 0 and stop_event.wait(pause_between):
                    break
            else:
                loops_done += 1
                if (
                    pattern != "corner_box"
                    and anchor_corner
                    and anchor_every > 0
                    and loops_done % anchor_every == 0
                ):
                    print("[*] Drift reset: nudging into corner anchor...")
                    hold_step(my_session, tuple(anchor_corner), anchor_time)
                continue

            # Inner loop broke because we paused/stopped
            break


def on_press(key):
    global last_f6_time
    if key == keyboard.Key.f6:
        # Debounce key-repeat while F6 is held down
        now = time.monotonic()
        if now - last_f6_time < 0.3:
            return
        last_f6_time = now

        if is_running:
            stop_session("Paused")
        else:
            start_session()
    elif key == keyboard.Key.esc and is_running:
        stop_session("Emergency Release")


def main():
    global CONFIG, PATTERNS
    config_path = os.path.join(get_app_dir(), "config.json")
    try:
        CONFIG = load_config(config_path)
        PATTERNS = build_patterns(CONFIG)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"[!] Config error in {config_path}: {exc}")
        if getattr(sys, "frozen", False):
            input("Press Enter to exit...")
        raise SystemExit(1)

    threading.Thread(target=walk_worker, daemon=True).start()

    print("Bee Swarm Field Walk & Anti-AFK active.")
    print(f"Config: {config_path}")
    print(f"Pattern: {CONFIG['pattern']} | Anchor corner: {CONFIG['anchor_corner']} | Hold M1: {CONFIG['hold_m1']}")
    if CONFIG["use_rhythm"]:
        print(
            f"Rhythm: normal {CONFIG['normal_phase_seconds']:g}s -> "
            f"short ({CONFIG['short_phase_scale']:g}x) {CONFIG['short_phase_seconds']:g}s -> repeat"
        )
    print("Press F6 to toggle ON/OFF. Press Esc to emergency stop. Press Ctrl+C in console to quit.")
    if CONFIG["anchor_corner"]:
        print(
            f"Tip: Align your camera straight with the field walls and start near "
            f"the '{CONFIG['anchor_corner'].upper()}' corner."
        )
    else:
        print("Tip: Lock your camera looking straight/aligned with the field before pressing F6.")

    try:
        # Event listener runs asynchronously with near-zero CPU usage
        with keyboard.Listener(on_press=on_press) as listener:
            listener.join()
    except KeyboardInterrupt:
        pass
    finally:
        stop_session("Exiting")


if __name__ == "__main__":
    main()
