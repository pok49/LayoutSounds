#!/usr/bin/env python3
import os
import subprocess
import tkinter as tk

runtime_dir = os.environ.get("XDG_RUNTIME_DIR") or f"/dev/shm/layoutSounds-{os.getuid()}"
os.makedirs(runtime_dir, mode=0o700, exist_ok=True)
conf = os.path.join(runtime_dir, "volumes.conf")

if not os.path.exists(conf):
    with open(conf, "w") as f:
        f.write("en=20\nru=20\neo=20\n")

items = [line.strip().split("=", 1) for line in open(conf) if "=" in line]

root = tk.Tk()
root.title("Volume %")
root.resizable(False, False)
root.attributes("-topmost", True)

entries = {}
tk.Label(root, text="All (0=mute):").grid(row=0, column=0, padx=6, pady=2, sticky="e")
all_e = tk.Entry(root, width=5)
all_e.grid(row=0, column=1, padx=6, pady=2)

for idx, (k, v) in enumerate(items, start=1):
    tk.Label(root, text=f"{k}:").grid(row=idx, column=0, padx=6, pady=2, sticky="e")
    e = tk.Entry(root, width=5)
    e.insert(0, str(int(float(v))))
    e.grid(row=idx, column=1, padx=6, pady=2)
    entries[k] = e

def apply(_=None):
    all_v = all_e.get().strip()
    with open(conf, "w") as f:
        for k, e in entries.items():
            val = all_v if all_v else e.get().strip()
            f.write(f"{k}={int(float(val or 0))}\n")
    subprocess.run(["pkill", "-USR1", "-f", "[l]ayoutSounds.py"], stderr=subprocess.DEVNULL)
    root.destroy()

tk.Button(root, text="OK", width=6, command=apply).grid(row=len(items) + 1, columnspan=2, pady=4)
root.bind("<Return>", apply)
root.bind("<Escape>", lambda _: root.destroy())

# Center compact window on screen
root.update_idletasks()
w, h = root.winfo_width(), root.winfo_height()
x = (root.winfo_screenwidth() - w) // 2
y = (root.winfo_screenheight() - h) // 2
root.geometry(f"{w}x{h}+{x}+{y}")

all_e.focus_set()
root.mainloop()
