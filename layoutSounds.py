#!/usr/bin/env python3
import argparse
import array
import ctypes
import os
import selectors
import struct
import subprocess
import threading
import time
import wave
import evdev
from evdev import ecodes

os.environ.setdefault("DISPLAY", ":0")

parser = argparse.ArgumentParser(description="Layout-aware keyboard click daemon.")

# Audio & Volume parameters
parser.add_argument("--sound-dir", default=os.path.expanduser("~/Music/kb_sounds"), help="Directory with WAV files")
parser.add_argument("--vol", type=float, default=None, help="Unified volume scale for all sounds")
parser.add_argument("--vol-en", type=float, default=0.10, help="Volume for English/base layout (default: 0.10)")
parser.add_argument("--vol-2", type=float, default=0.13, help="Volume for 2nd layout (default: 0.13)")
parser.add_argument("--vol-3", type=float, default=0.15, help="Volume for 3rd Emacs layout (default: 0.15)")

# Customizable 2nd & 3rd language sound names (without .wav)
parser.add_argument("--lang-2", default="ru", help="2nd language sound name (default: ru)")
parser.add_argument("--lang-3", default="eo", help="3rd Emacs language sound name (default: eo)")

# Emacs Quail substring matchers (comma-separated)
parser.add_argument(
    "--im-2",
    default="russian,cyrillic",
    help="Comma-separated Quail substrings for 2nd language (default: russian,cyrillic)",
)
parser.add_argument(
    "--im-3",
    default="esperanto",
    help="Comma-separated Quail substrings for 3rd language (default: esperanto)",
)

args = parser.parse_args()

EMACS_IM_DIR = "/dev/shm"
EMACS_IM_NAME = "emacs_im"
EMACS_IM_FILE = os.path.join(EMACS_IM_DIR, EMACS_IM_NAME)
SHM_SOUND_DIR = "/dev/shm/kb_sounds"
os.makedirs(SHM_SOUND_DIR, exist_ok=True)

IGNORED_KEYS = {
    ecodes.KEY_LEFTSHIFT,
    ecodes.KEY_RIGHTSHIFT,
    ecodes.KEY_LEFTCTRL,
    ecodes.KEY_RIGHTCTRL,
    ecodes.KEY_LEFTALT,
    ecodes.KEY_RIGHTALT,
    ecodes.KEY_LEFTMETA,
    ecodes.KEY_RIGHTMETA,
    ecodes.KEY_COMPOSE,
    ecodes.KEY_SYSRQ,
    ecodes.KEY_CAPSLOCK,
    ecodes.KEY_UP,
    ecodes.KEY_DOWN,
    ecodes.KEY_LEFT,
    ecodes.KEY_RIGHT,
}

# 1. Define prepare_shm_wav BEFORE calling it
def prepare_shm_wav(src_path, dst_name, scale):
    dst_path = os.path.join(SHM_SOUND_DIR, dst_name)
    with wave.open(src_path, "rb") as wf:
        params = wf.getparams()
        frames = wf.readframes(wf.getnframes())

    if params.sampwidth != 2:
        raise ValueError(f"Expected 16-bit WAV, got {params.sampwidth * 8}-bit")

    samples = array.array("h")
    samples.frombytes(frames)
    scaled = array.array("h", (int(s * scale) for s in samples))

    with wave.open(dst_path, "wb") as out_wf:
        out_wf.setparams(params)
        out_wf.writeframes(scaled.tobytes())

    return dst_path

LANGS = ("en", args.lang_2, args.lang_3)
VOLUMES = {
    "en": args.vol if args.vol is not None else args.vol_en,
    args.lang_2: args.vol if args.vol is not None else args.vol_2,
    args.lang_3: args.vol if args.vol is not None else args.vol_3,
}

SOUNDS = {
    lang: prepare_shm_wav(os.path.join(args.sound_dir, f"{lang}.wav"), f"{lang}.wav", VOLUMES[lang])
    for lang in LANGS
}

IM_2_KEYWORDS = tuple(k.strip().lower() for k in args.im_2.split(",") if k.strip())
IM_3_KEYWORDS = tuple(k.strip().lower() for k in args.im_3.split(",") if k.strip())

def play_sound(key):
    sound_file = SOUNDS.get(key, SOUNDS["en"])
    subprocess.Popen(
        ["paplay", sound_file],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

# --- 2. Direct libX11 binding for instantaneous XKB group reads/writes ---
x11 = ctypes.cdll.LoadLibrary("libX11.so.6")
x11.XInitThreads()
x11.XOpenDisplay.restype = ctypes.c_void_p
display_ptr = x11.XOpenDisplay(None)
if not display_ptr:
    raise RuntimeError("Could not open X11 display")
display = ctypes.c_void_p(display_ptr)

class XkbStateRec(ctypes.Structure):
    _fields_ = [
        ("group", ctypes.c_ubyte),
        ("locked_group", ctypes.c_ubyte),
        ("base_group", ctypes.c_ushort),
        ("latched_group", ctypes.c_ushort),
        ("mods", ctypes.c_ubyte),
        ("base_mods", ctypes.c_ubyte),
        ("latched_mods", ctypes.c_ubyte),
        ("locked_mods", ctypes.c_ubyte),
        ("compat_state", ctypes.c_ubyte),
        ("grab_mods", ctypes.c_ubyte),
        ("compat_grab_mods", ctypes.c_ubyte),
        ("lookup_mods", ctypes.c_ubyte),
        ("compat_lookup_mods", ctypes.c_ubyte),
        ("ptr_buttons", ctypes.c_ushort),
    ]

emacs_focused = False
emacs_key = "en"

def resolve_emacs_key():
    try:
        with open(EMACS_IM_FILE, "r") as f:
            im = f.read().strip().lower()
        if any(k in im for k in IM_2_KEYWORDS):
            return args.lang_2
        if any(k in im for k in IM_3_KEYWORDS):
            return args.lang_3
    except Exception:
        pass
    return "en"

def watch_emacs_im():
    global emacs_key
    emacs_key = resolve_emacs_key()

    libc = ctypes.cdll.LoadLibrary("libc.so.6")
    fd = libc.inotify_init()
    # 0x00000008 = IN_CLOSE_WRITE, 0x00000080 = IN_MOVED_TO (Emacs writes atomically via rename)
    libc.inotify_add_watch(fd, EMACS_IM_DIR.encode(), 0x00000008 | 0x00000080)

    header_size = struct.calcsize("iIII")
    while True:
        data = os.read(fd, 4096)
        offset = 0
        while offset < len(data):
            _, _, _, name_len = struct.unpack_from("iIII", data, offset)
            offset += header_size
            name = data[offset : offset + name_len].rstrip(b"\x00").decode(errors="ignore")
            offset += name_len
            if name == EMACS_IM_NAME:
                emacs_key = resolve_emacs_key()

def get_window_class(win_id):
    if not win_id or not win_id.startswith("0x") or win_id == "0x0":
        return ""
    try:
        out = subprocess.check_output(
            ["xprop", "-notype", "-id", win_id, "WM_CLASS"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return out.lower()
    except Exception:
        return ""

def parse_win_id(line):
    for sep in ("=", "#"):
        if sep in line:
            wid = line.split(sep, 1)[1].strip()
            if wid.startswith("0x"):
                return wid
    return ""

def watch_active_window():
    global emacs_focused
    proc = subprocess.Popen(
        ["xprop", "-spy", "-notype", "-root", "_NET_ACTIVE_WINDOW"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    was_emacs = None
    for line in proc.stdout:
        win_id = parse_win_id(line)
        if not win_id or win_id == "0x0":
            continue

        emacs_focused = "emacs" in get_window_class(win_id)

        if emacs_focused and not was_emacs:
            x11.XkbLockGroup(display, 0x0100, 0)
            x11.XFlush(display)
        was_emacs = emacs_focused

def check_x11_is_russian():
    state = XkbStateRec()
    x11.XkbGetState(display, 0x0100, ctypes.byref(state))
    return state.locked_group == 1

def get_keyboards():
    keyboards = []
    for path in evdev.list_devices():
        dev = evdev.InputDevice(path)
        caps = dev.capabilities()
        if ecodes.EV_KEY in caps:
            keys = caps[ecodes.EV_KEY]
            if ecodes.KEY_A in keys and ecodes.KEY_CAPSLOCK in keys:
                keyboards.append(dev)
    return keyboards

threading.Thread(target=watch_emacs_im, daemon=True).start()
threading.Thread(target=watch_active_window, daemon=True).start()

selector = selectors.DefaultSelector()
for kb in get_keyboards():
    selector.register(kb, selectors.EVENT_READ)

try:
    while True:
        for key, _ in selector.select():
            for event in key.fileobj.read():
                if event.type == ecodes.EV_KEY and event.value == 1:
                    if event.code in IGNORED_KEYS:
                        if event.code == ecodes.KEY_CAPSLOCK and emacs_focused:
                            time.sleep(0.01)
                            x11.XkbLockGroup(display, 0x0100, 0)
                            x11.XFlush(display)
                            subprocess.Popen(
                                ["emacsclient", "-e", "(quail-sound-capslock-mode 'toggle)"],
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
                        continue

                    if emacs_focused:
                        sound_key = emacs_key
                    else:
                        sound_key = args.lang_2 if check_x11_is_russian() else "en"
#                        sound_key = "ru" if check_x11_is_russian() else "en"

                    play_sound(sound_key)
except KeyboardInterrupt: pass

######
## [Endnote]:
## 3. Optional: Avoid setxkbmap Resetting xxkb State on Focus Change
#
## If you notice that setxkbmap in watch_i3_focus() occasionally causes
## xxkb to forget a background window's Russian state when you switch
## into Emacs, replace set_xkb_options with xkbcomp. Compiling the XKB
## map directly preserves xxkb's internal group state untouched:
#
#def set_xkb_options(options):
#    cmd = f'setxkbmap -layout "us,ru" -option "" -option "{options}" -print | xkbcomp - $DISPLAY'
#    subprocess.run(cmd, shell=True, stderr=subprocess.DEVNULL, check=False)

## You can pre-compile the script into bytecode if you want slightly faster startup:
#    python3 -m py_compile ~/.local/bin/layoutSounds.py
