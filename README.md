# Bee Swarm Simulator Python Scripts

Lightweight, low-CPU Python automation scripts for Roblox **Bee Swarm Simulator** on Windows.

Instead of spamming thousands of clicks per second (which spikes CPU usage and heats up laptops), these scripts use `pynput` event listeners and OS waits (`time.sleep` / `threading.Event.wait`) to hold left click (M1) and walk around fields with near-zero CPU usage.

## Scripts Included

| Script | What it does |
| --- | --- |
| `bss_autohold.py` | Holds down M1 to continuously collect pollen and briefly refreshes M1 every 5 minutes to prevent Roblox's 20-minute idle disconnect. |
| `bss_field_walk.py` | Holds down M1 while walking field patterns, with optional rhythm cooldown (to let Haste tokens fade) and optional wall/corner drift reset. |

## Requirements

- Windows (tested on Python 3.14; Python 3.x supported)
- [`pynput`](https://pypi.org/project/pynput/)

## Setup

1. Clone or download this repository and open a terminal inside the folder.
2. *(Recommended)* Create and activate a virtual environment:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
3. Install `pynput`:
   ```powershell
   pip install pynput
   ```

## Usage

### 1. Auto-Hold + Anti-AFK (`bss_autohold.py`)

Best when you want to stand in one spot (for example, on top of your sprinkler) with zero risk of wandering off the field.

```powershell
python bss_autohold.py
```

- Press **`F6`** in Roblox to toggle holding M1 ON/OFF.
- Press **`Esc`** for an immediate emergency release.
- Press **`Ctrl+C`** in the terminal to quit.
- While active, M1 is released for 0.1s and re-pressed every **5 minutes** to reset Roblox's 20-minute idle kick timer.

### 2. Field Walk + Anti-AFK (`bss_field_walk.py`)

Walks around the field while holding M1 so you can collect nearby tokens.

```powershell
python bss_field_walk.py
```

- Stand in your field and align your camera straight with the field edges before starting.
- Press **`F6`** to toggle walking + M1 hold ON/OFF (includes a 0.3s debounce to avoid accidental double-toggles).
- Press **`Esc`** to immediately stop and release M1 and all held movement keys.
- Press **`Ctrl+C`** in the terminal to quit cleanly.

## Customizing `bss_field_walk.py`

All settings are at the top of `bss_field_walk.py`:

### Movement Patterns (`PATTERN`)

| Value | Behavior |
| --- | --- |
| `"balanced_square"` *(default)* | Walks a figure-8 centered on your starting spot (`W → D → S → A (2×) → S → D → W`). Reversing the loop helps cancel gradual speed drift without pushing into walls. |
| `"square"` | Walks a closed square loop (`W → D → S → A`) using `STEP_TIME`. |
| `"snake"` | Sweeps back and forth in rows using `SWEEP_TIME` and `LANE_SHIFT_TIME`, returning to the starting spot. |
| `"diamond"` | Walks diagonally (`W+D → S+D → S+A → W+A`) around your starting spot using `STEP_TIME`. |
| `"corner_box"` | Pushes into `ANCHOR_CORNER` at the start of every loop to reset drift, then walks out and back. **Only use this in a corner with two solid walls/fences.** |

### Key Timing & Behavior Settings

- `HOLD_M1 = True` — Hold left click while walking.
- `STEP_TIME = 0.35` — Seconds per step for `"balanced_square"`, `"square"`, `"diamond"`, and `"corner_box"`.
- `SWEEP_TIME = 1.0` / `LANE_SHIFT_TIME = 0.35` — Long and short step durations for `"snake"`.
- `PAUSE_BETWEEN_STEPS = 0.0` — Optional pause (seconds) between direction changes.
- `ANTI_AFK_SECONDS = 300` — Interval (seconds) for briefly refreshing the M1 hold.

### Rhythm Cooldown (Managing Haste Tokens)

Picking up Haste/speed tokens can make timed loops overshoot the field. Rhythm mode alternates between normal step lengths and a shorter phase so Haste stacks have time to wear off. Phase switches only happen **between completed loops** to keep each loop closed and symmetric.

- `USE_RHYTHM = True` — Enable or disable rhythm mode.
- `NORMAL_PHASE_SECONDS = 120` — Duration of normal (`1.0×`) step lengths.
- `SHORT_PHASE_SECONDS = 30` — Duration of the shorter cooldown phase.
- `SHORT_PHASE_SCALE = 0.45` — Step-length multiplier during the cooldown phase. Set to `0` to stand still (still holding M1) until the cooldown ends.

### Optional Wall/Corner Anchor (Drift Reset)

- `ANCHOR_CORNER = None` — Disabled by default. Set to `"wa"` (top-left), `"wd"` (top-right), `"sa"` (bottom-left), or `"sd"` (bottom-right) **only** if that corner relative to your camera is blocked by two solid walls/fences. If that corner is open, the character will walk straight off the field.
- `CORNER_ANCHOR_TIME = 0.8` — Seconds to push into the corner (keep roughly 1.5×–2× `STEP_TIME` when using `"corner_box"`).
- `ANCHOR_EVERY_LOOPS = 1` — For patterns other than `"corner_box"`, re-anchor every `N` completed loops.

## Troubleshooting

- **Character keeps drifting off the field:** Lower `STEP_TIME` (e.g., `0.2`–`0.25`), shorten `NORMAL_PHASE_SECONDS`, or set `SHORT_PHASE_SCALE = 0`. If your field has a walled corner, align your camera to the walls and use `PATTERN = "corner_box"` with the matching `ANCHOR_CORNER`.
- **Character walks straight toward one corner:** Make sure `ANCHOR_CORNER` is set to `None` unless that exact corner has two solid walls/fences relative to your camera angle.
- **No movement in Roblox:** Make sure the Roblox window is focused and you pressed `F6` after launching the script.
- **Running without activating `.venv`:** Call the virtual environment's Python directly:
  ```powershell
  .\.venv\Scripts\python.exe bss_field_walk.py
  ```
  *(In Command Prompt `cmd.exe`, omit PowerShell's `&` call operator if using full quoted paths.)*

## Notes

- These scripts only send external keyboard/mouse inputs via `pynput` and do not read or modify Roblox memory or files.
- Pure input-based timing (without screen/pixel checks or a walled corner anchor) cannot completely eliminate drift from random Haste spikes over very long sessions.
- Use responsibly and follow Roblox's Terms of Service.
