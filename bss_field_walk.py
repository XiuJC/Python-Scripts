import threading
import time
from pynput import mouse, keyboard

# --- Settings (tweak these to match your move speed and field size) ---
PATTERN = "balanced_square"   # "balanced_square" (default, no wall push), "square", "snake", "diamond", or "corner_box"
HOLD_M1 = True                # Also hold left click while walking
STEP_TIME = 0.35              # Shorter steps stay tighter on the field during Haste bursts
SWEEP_TIME = 1.0              # Long row sweep time for "snake" (seconds)
LANE_SHIFT_TIME = 0.35        # Short step between rows for "snake" (seconds)
PAUSE_BETWEEN_STEPS = 0.0     # Optional tiny pause (seconds) between direction changes
ANTI_AFK_SECONDS = 300        # Refresh M1 every 5 minutes (WASD already resets AFK too)

# Rhythm mode: alternates between normal steps and a shorter "cooldown" phase
# so Haste tokens can wear off instead of chaining continuously.
# Set USE_RHYTHM = False to always use normal step lengths.
USE_RHYTHM = True
NORMAL_PHASE_SECONDS = 120    # Normal step length duration (seconds, e.g. 2 min)
SHORT_PHASE_SECONDS = 30      # Shorter step length duration (seconds, lets Haste fade)
SHORT_PHASE_SCALE = 0.45      # Step multiplier during short phase (0 = stand still)

# Optional drift reset (ONLY use if you stand against TWO solid walls/fences at that corner!):
# Options: None (disabled), "wa" (top-left), "wd" (top-right), "sa" (bottom-left), "sd" (bottom-right).
# WARNING: if that corner is open, the character will walk straight off the field!
ANCHOR_CORNER = None
CORNER_ANCHOR_TIME = 0.8      # Seconds to push into the corner (only when ANCHOR_CORNER is set)
ANCHOR_EVERY_LOOPS = 1        # For non-"corner_box" patterns: re-align every N loops

CORNER_ROUTES = {
    "wa": [("d",), ("s",), ("a",), ("w",)],
    "wd": [("a",), ("s",), ("d",), ("w",)],
    "sa": [("d",), ("w",), ("a",), ("s",)],
    "sd": [("a",), ("w",), ("d",), ("s",)],
}

# Movement patterns (each step is (keys_tuple, duration_seconds))
PATTERNS = {
    # Sweeps a figure-8 around your starting spot: W->D->S->A then exact reverse A->S->D->W
    # (cancels linear speed drift like Haste fading in/out, without pushing into walls)
    "balanced_square": [
        (("w",), STEP_TIME),
        (("d",), STEP_TIME),
        (("s",), STEP_TIME),
        (("a",), STEP_TIME * 2),
        (("s",), STEP_TIME),
        (("d",), STEP_TIME),
        (("w",), STEP_TIME),
    ],
    # Haste-safe loop ONLY for walled corners: re-pins to ANCHOR_CORNER every loop
    "corner_box": (
        [(tuple(ANCHOR_CORNER), CORNER_ANCHOR_TIME)]
        + [(keys, STEP_TIME) for keys in CORNER_ROUTES[ANCHOR_CORNER]]
        if ANCHOR_CORNER in CORNER_ROUTES
        else []
    ),
    # Walks around the field in a closed square loop
    "square": [
        (("w",), STEP_TIME),
        (("d",), STEP_TIME),
        (("s",), STEP_TIME),
        (("a",), STEP_TIME),
    ],
    # Sweeps back and forth in rows (simplified e_lol-style), returning to start
    "snake": [
        (("d",), SWEEP_TIME),
        (("w",), LANE_SHIFT_TIME),
        (("a",), SWEEP_TIME),
        (("w",), LANE_SHIFT_TIME),
        (("d",), SWEEP_TIME),
        (("s",), LANE_SHIFT_TIME),
        (("a",), SWEEP_TIME),
        (("s",), LANE_SHIFT_TIME),
    ],
    # Walks diagonally around a sprinkler/center
    "diamond": [
        (("w", "d"), STEP_TIME),
        (("s", "d"), STEP_TIME),
        (("s", "a"), STEP_TIME),
        (("w", "a"), STEP_TIME),
    ],
}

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
        if HOLD_M1:
            mouse_ctrl.press(mouse.Button.left)
            m1_held = True
        run_event.set()
    print(f"[+] Field walk ON (pattern: {PATTERN}, hold M1: {HOLD_M1})")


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
        if is_running and session_id == my_session and HOLD_M1:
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

        steps = PATTERNS[PATTERN]
        loops_done = 0
        last_m1_refresh = time.monotonic()
        phase_is_short = False
        phase_started = time.monotonic()

        while True:
            with state_lock:
                if not is_running or session_id != my_session:
                    break

            # Switch rhythm phase only BETWEEN complete loops so each loop stays closed/symmetric
            if USE_RHYTHM:
                now = time.monotonic()
                elapsed = now - phase_started
                if not phase_is_short and elapsed >= NORMAL_PHASE_SECONDS:
                    phase_is_short = True
                    phase_started = now
                    if SHORT_PHASE_SCALE == 0:
                        print(f"[*] Rhythm: standing still for {SHORT_PHASE_SECONDS}s (letting Haste fade)...")
                    else:
                        print(f"[*] Rhythm: short steps ({SHORT_PHASE_SCALE:g}x) for {SHORT_PHASE_SECONDS}s (letting Haste fade)...")
                elif phase_is_short and elapsed >= SHORT_PHASE_SECONDS:
                    phase_is_short = False
                    phase_started = now
                    print(f"[*] Rhythm: back to normal steps for {NORMAL_PHASE_SECONDS}s...")

            step_scale = SHORT_PHASE_SCALE if (USE_RHYTHM and phase_is_short) else 1.0

            if step_scale == 0:
                if HOLD_M1 and (time.monotonic() - last_m1_refresh) >= ANTI_AFK_SECONDS:
                    print("[*] Refreshing M1 hold...")
                    refresh_m1(my_session)
                    last_m1_refresh = time.monotonic()
                remaining = max(0.0, SHORT_PHASE_SECONDS - (time.monotonic() - phase_started))
                wait_for = min(remaining, ANTI_AFK_SECONDS) if HOLD_M1 else remaining
                if wait_for > 0 and stop_event.wait(wait_for):
                    break
                continue

            for idx, (keys, duration) in enumerate(steps):
                if HOLD_M1 and (time.monotonic() - last_m1_refresh) >= ANTI_AFK_SECONDS:
                    print("[*] Refreshing M1 hold...")
                    refresh_m1(my_session)
                    last_m1_refresh = time.monotonic()

                # Keep corner anchor at full duration when scaling "corner_box"
                scaled_duration = duration if (idx == 0 and PATTERN == "corner_box") else duration * step_scale
                if not hold_step(my_session, keys, scaled_duration):
                    break

                if PAUSE_BETWEEN_STEPS > 0 and stop_event.wait(PAUSE_BETWEEN_STEPS):
                    break
            else:
                loops_done += 1
                if (
                    PATTERN != "corner_box"
                    and ANCHOR_CORNER
                    and ANCHOR_EVERY_LOOPS > 0
                    and loops_done % ANCHOR_EVERY_LOOPS == 0
                ):
                    print("[*] Drift reset: nudging into corner anchor...")
                    hold_step(my_session, tuple(ANCHOR_CORNER), CORNER_ANCHOR_TIME)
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


if PATTERN not in PATTERNS:
    raise ValueError(f"Unknown PATTERN {PATTERN!r}. Choose from: {', '.join(PATTERNS)}")
if ANCHOR_CORNER is not None and ANCHOR_CORNER not in CORNER_ROUTES:
    raise ValueError(f"Unknown ANCHOR_CORNER {ANCHOR_CORNER!r}. Choose from: {', '.join(CORNER_ROUTES)} or None")
if PATTERN == "corner_box" and ANCHOR_CORNER is None:
    raise ValueError('PATTERN="corner_box" requires ANCHOR_CORNER (e.g. "wa", "wd", "sa", or "sd").')
if USE_RHYTHM:
    if NORMAL_PHASE_SECONDS <= 0 or SHORT_PHASE_SECONDS <= 0:
        raise ValueError("NORMAL_PHASE_SECONDS and SHORT_PHASE_SECONDS must be > 0.")
    if SHORT_PHASE_SCALE < 0:
        raise ValueError("SHORT_PHASE_SCALE must be >= 0.")

threading.Thread(target=walk_worker, daemon=True).start()

print("Bee Swarm Field Walk & Anti-AFK active.")
print(f"Pattern: {PATTERN} | Anchor corner: {ANCHOR_CORNER} | Hold M1: {HOLD_M1}")
if USE_RHYTHM:
    print(f"Rhythm: normal {NORMAL_PHASE_SECONDS}s -> short ({SHORT_PHASE_SCALE:g}x) {SHORT_PHASE_SECONDS}s -> repeat")
print("Press F6 to toggle ON/OFF. Press Esc to emergency stop. Press Ctrl+C in console to quit.")
if ANCHOR_CORNER:
    print(f"Tip: Align your camera straight with the field walls and start near the '{ANCHOR_CORNER.upper()}' corner.")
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
