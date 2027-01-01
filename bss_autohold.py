import threading
import time
from pynput import mouse, keyboard

mouse_ctrl = mouse.Controller()
is_holding = False

def anti_idle_worker():
    """
    Every 5 minutes, if M1 is held, releases and re-presses M1.
    This registers a fresh input with Roblox to reset the 20-minute idle disconnect timer.
    """
    idle_seconds = 0
    while True:
        time.sleep(1)
        if is_holding:
            idle_seconds += 1
            # 300 seconds = 5 minutes (well under Roblox's 20-minute limit)
            if idle_seconds >= 300:
                idle_seconds = 0
                print("[*] Anti-idle: Refreshing M1 click to reset 20m AFK timer...")
                mouse_ctrl.release(mouse.Button.left)
                time.sleep(0.1)
                if is_holding:
                    mouse_ctrl.press(mouse.Button.left)
        else:
            idle_seconds = 0

def on_press(key):
    global is_holding
    if key == keyboard.Key.f6:
        is_holding = not is_holding
        if is_holding:
            mouse_ctrl.press(mouse.Button.left)
            print("[+] M1 Held Down (Collecting)")
        else:
            mouse_ctrl.release(mouse.Button.left)
            print("[-] M1 Released (Paused)")
    elif key == keyboard.Key.esc and is_holding:
        is_holding = False
        mouse_ctrl.release(mouse.Button.left)
        print("[-] Emergency Release")

# Start anti-idle in a background daemon thread (0% CPU impact)
threading.Thread(target=anti_idle_worker, daemon=True).start()

print("Bee Swarm Auto-Hold & Anti-AFK active.")
print("Press F6 to toggle ON/OFF. Press Esc to release. Press Ctrl+C in console to quit.")
print("Anti-idle will refresh M1 every 5 minutes while active so Roblox won't disconnect you.")

# Event listener runs asynchronously with near-zero CPU usage
with keyboard.Listener(on_press=on_press) as listener:
    listener.join()
