# Bee Swarm Simulator Python Scripts

Lightweight, low-CPU Windows automation scripts for Roblox **Bee Swarm Simulator**.

Instead of spamming thousands of clicks per second (which spikes CPU usage and heats up laptops), these scripts use `pynput` event listeners and OS waits (`time.sleep` / `threading.Event.wait`) to hold left click (M1) and walk around fields with near-zero CPU usage.

## Scripts Included

| Script | What it does |
| --- | --- |
| `bss_app.py` | Lightweight GUI app (`tkinter`) that lets you choose between **Auto-Hold** and **Field Walk**, tweak settings, and save `config.json`. |
| `bss_autohold.py` | CLI script that holds down M1 to continuously collect pollen and briefly refreshes M1 every 5 minutes to prevent Roblox's 20-minute idle disconnect. |
| `bss_field_walk.py` | CLI script that holds down M1 while walking field patterns, with optional rhythm cooldown (to let Haste tokens fade) and optional wall/corner drift reset. Configured via `config.json`. |

## Option A: Using the `.exe` Release (No Python Needed)

If you downloaded prebuilt `.exe` files from **GitHub Releases**:

1. Put `bss_app.exe` (or the standalone `bss_autohold.exe` / `bss_field_walk.exe`) in a folder.
2. Double-click `bss_app.exe` (recommended) to pick between **Auto-Hold Only** and **Field Walk** from one window.
   - If `config.json` is missing, it is automatically created with default settings in the same folder.
3. Press **`F6`** in Roblox to toggle ON/OFF, **`Esc`** for emergency stop, or close the window to quit cleanly.

> **Note:** Unsigned PyInstaller executables that use global keyboard/mouse hooks often trigger Windows SmartScreen or antivirus warnings. You can inspect the source code here or run directly from Python below.

## Option B: Running from Source

### Requirements

- Windows (tested on Python 3.14; Python 3.x supported)
- [`pynput`](https://pypi.org/project/pynput/)

### Setup

1. Clone or download this repository and open a terminal inside the folder.
2. *(Recommended)* Create and activate a virtual environment:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
3. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```

### Usage

#### GUI App (`bss_app.py` — Recommended)

Launches a small window where you can switch between **Auto-Hold Only** and **Field Walk**, adjust settings, and save `config.json`.

```powershell
python bss_app.py
```

#### CLI Scripts

##### 1. Auto-Hold + Anti-AFK (`bss_autohold.py`)

Best when you want to stand in one spot (for example, on top of your sprinkler) with zero risk of wandering off the field.

```powershell
python bss_autohold.py
```

- Press **`F6`** in Roblox to toggle holding M1 ON/OFF.
- Press **`Esc`** for an immediate emergency release.
- Press **`Ctrl+C`** in the terminal to quit.
- While active, M1 is released for 0.1s and re-pressed every **5 minutes** to reset Roblox's 20-minute idle kick timer.

#### 2. Field Walk + Anti-AFK (`bss_field_walk.py`)

Walks around the field while holding M1 so you can collect nearby tokens.

```powershell
python bss_field_walk.py
```

- Stand in your field and align your camera straight with the field edges before starting.
- Press **`F6`** to toggle walking + M1 hold ON/OFF (includes a 0.3s debounce to avoid accidental double-toggles).
- Press **`Esc`** to immediately stop and release M1 and all held movement keys.
- Press **`Ctrl+C`** in the terminal to quit cleanly.

## Customizing `config.json` (for `bss_field_walk`)

Edit `config.json` (located next to `bss_field_walk.py` or `bss_field_walk.exe`) with any text editor, then restart the script/`.exe` to apply changes. Any omitted keys fall back to their defaults.

### Movement Patterns (`"pattern"`)

| Value | Behavior |
| --- | --- |
| `"balanced_square"` *(default)* | Walks a figure-8 centered on your starting spot (`W → D → S → A (2×) → S → D → W`). Reversing the loop helps cancel gradual speed drift without pushing into walls. |
| `"square"` | Walks a closed square loop (`W → D → S → A`) using `step_time`. |
| `"snake"` | Sweeps back and forth in rows using `sweep_time` and `lane_shift_time`, returning to the starting spot. |
| `"diamond"` | Walks diagonally (`W+D → S+D → S+A → W+A`) around your starting spot using `step_time`. |
| `"corner_box"` | Pushes into `anchor_corner` at the start of every loop to reset drift, then walks out and back. **Only use this in a corner with two solid walls/fences.** |

### Key Timing & Behavior Settings

- `"hold_m1": true` — Hold left click while walking.
- `"step_time": 0.35` — Seconds per step for `"balanced_square"`, `"square"`, `"diamond"`, and `"corner_box"`.
- `"sweep_time": 1.0` / `"lane_shift_time": 0.35` — Long and short step durations for `"snake"`.
- `"pause_between_steps": 0.0` — Optional pause (seconds) between direction changes.
- `"anti_afk_seconds": 300` — Interval (seconds) for briefly refreshing the M1 hold.

### Rhythm Cooldown (Managing Haste Tokens)

Picking up Haste/speed tokens can make timed loops overshoot the field. Rhythm mode alternates between normal step lengths and a shorter phase so Haste stacks have time to wear off. Phase switches only happen **between completed loops** to keep each loop closed and symmetric.

- `"use_rhythm": true` — Enable or disable rhythm mode.
- `"normal_phase_seconds": 120` — Duration of normal (`1.0×`) step lengths.
- `"short_phase_seconds": 30` — Duration of the shorter cooldown phase.
- `"short_phase_scale": 0.45` — Step-length multiplier during the cooldown phase. Set to `0` to stand still (still holding M1) until the cooldown ends.

### Optional Wall/Corner Anchor (Drift Reset)

- `"anchor_corner": null` — Disabled by default. Set to `"wa"` (top-left), `"wd"` (top-right), `"sa"` (bottom-left), or `"sd"` (bottom-right) **only** if that corner relative to your camera is blocked by two solid walls/fences. If that corner is open, the character will walk straight off the field.
- `"corner_anchor_time": 0.8` — Seconds to push into the corner (keep roughly 1.5×–2× `step_time` when using `"corner_box"`).
- `"anchor_every_loops": 1` — For patterns other than `"corner_box"`, re-anchor every `N` completed loops.

## Building Your Own `.exe` Files

Compiling to `.exe` keeps runtime CPU usage near **0%** (it only adds a brief ~1–2 second unpack on launch with `--onefile`).

```powershell
pip install pyinstaller
pyinstaller --onefile --windowed bss_app.py
pyinstaller --onefile bss_autohold.py
pyinstaller --onefile bss_field_walk.py
```

The built executables will be placed in `dist/`. Upload them to **GitHub Releases** alongside `config.json` (the `build/`, `dist/`, and `*.spec` artifacts are already listed in `.gitignore`).

## Troubleshooting

- **Character keeps drifting off the field:** Lower `step_time` (e.g., `0.2`–`0.25`), shorten `normal_phase_seconds`, or set `short_phase_scale` to `0`. If your field has a walled corner, align your camera to the walls and use `"pattern": "corner_box"` with the matching `"anchor_corner"`.
- **Character walks straight toward one corner:** Make sure `"anchor_corner"` is set to `null` unless that exact corner has two solid walls/fences relative to your camera angle.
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
