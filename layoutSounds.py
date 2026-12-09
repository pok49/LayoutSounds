#!/usr/bin/env python3
import argparse
import array
import ctypes
import os
import signal
import struct
import subprocess
import threading
import time
import wave

os.environ.setdefault("DISPLAY", ":0")
signal.signal(signal.SIGINT, signal.SIG_DFL)

parser = argparse.ArgumentParser(description="Layout-aware keyboard click daemon (X11 XRecord).")
parser.add_argument("--soundDir", default=os.path.expanduser("~/Music/kb_sounds"), help="Directory with WAV files")

parser.add_argument("--vol", type=int, default=None, help="Unified volume percentage 0-100 for all sounds")
parser.add_argument("--volEN", type=int, default=16, help="Volume percentage for English layout (default: 16)")
parser.add_argument("--vol2", type=int, default=12, help="Volume percentage for 2nd layout (default: 12)")
parser.add_argument("--vol3", type=int, default=20, help="Volume percentage for 3rd Emacs layout (default: 20)")

# Customizable 2nd & 3rd language sound names (without .wav)
parser.add_argument("--lang2", default="ru", help="2nd language sound name (default: ru)")
parser.add_argument("--lang3", default="eo", help="3rd Emacs language sound name (default: eo)")

# Emacs Quail substring matchers (comma-separated)
parser.add_argument(
    "--im2",
    default="russian,cyrillic",
    help="Comma-separated Quail substrings for 2nd language (default: russian,cyrillic)",
)
parser.add_argument(
    "--im3",
    default="esperanto",
    help="Comma-separated Quail substrings for 3rd language (default: esperanto)",
)

args = parser.parse_args()

# Sanitize language filenames against path traversal
args.lang2 = os.path.basename(args.lang2)
args.lang3 = os.path.basename(args.lang3)

# Private per-user runtime directory in RAM (mode 0700)
RUNTIME_DIR = os.environ.get("XDG_RUNTIME_DIR") or f"/dev/shm/layoutSounds-{os.getuid()}"
os.makedirs(RUNTIME_DIR, mode=0o700, exist_ok=True)

EMACS_IM_DIR = RUNTIME_DIR
EMACS_IM_NAME = "emacs_im"
EMACS_IM_FILE = os.path.join(EMACS_IM_DIR, EMACS_IM_NAME)
SHM_SOUND_DIR = os.path.join(RUNTIME_DIR, "kb_sounds")
os.makedirs(SHM_SOUND_DIR, mode=0o700, exist_ok=True)

# 1. Pre-scale 16-bit PCM WAV files into private RAM directory
def prepare_shm_wav(src_path, dst_name, scale):
    dst_path = os.path.join(SHM_SOUND_DIR, dst_name)
    tmp_path = dst_path + ".tmp"
    with wave.open(src_path, "rb") as wf:
        params = wf.getparams()
        frames = wf.readframes(wf.getnframes())

    if params.sampwidth != 2:
        raise ValueError(f"Expected 16-bit WAV, got {params.sampwidth * 8}-bit")

    samples = array.array("h")
    samples.frombytes(frames)
    scaled = array.array("h", (int(s * scale) for s in samples))

    with wave.open(tmp_path, "wb") as out_wf:
        out_wf.setparams(params)
        out_wf.writeframes(scaled.tobytes())

    os.replace(tmp_path, dst_path)
    return dst_path

#XX LANGS = ("en", args.lang2, args.lang3)


LANGS = ("en", args.lang2, args.lang3)
VOLUMES = {
    "en": args.vol if args.vol is not None else args.volEN,
    args.lang2: args.vol if args.vol is not None else args.vol2,
    args.lang3: args.vol if args.vol is not None else args.vol3,
}

SOUNDS = {
    lang: prepare_shm_wav(os.path.join(args.soundDir, f"{lang}.wav"), f"{lang}.wav", VOLUMES[lang] / 100.0)
    for lang in LANGS
}

VOL_CONF_FILE = os.path.join(RUNTIME_DIR, "volumes.conf")

def save_volumes_conf():
    with open(VOL_CONF_FILE, "w") as f:
        for lang in LANGS:
            f.write(f"{lang}={VOLUMES[lang]}\n")

def reload_volumes(signum=None, frame=None):
    global SOUNDS
    try:
        with open(VOL_CONF_FILE, "r") as f:
            for line in f:
                if "=" in line:
                    k, v = line.strip().split("=", 1)
                    if k in VOLUMES:
                        VOLUMES[k] = max(0, min(200, int(float(v))))
        SOUNDS = {
            lang: prepare_shm_wav(os.path.join(args.soundDir, f"{lang}.wav"), f"{lang}.wav", VOLUMES[lang] / 100.0)
            for lang in LANGS
        }
    except Exception:
        pass

save_volumes_conf()
signal.signal(signal.SIGUSR1, reload_volumes)

IM_2_KEYWORDS = tuple(k.strip().lower() for k in args.im2.split(",") if k.strip())
IM_3_KEYWORDS = tuple(k.strip().lower() for k in args.im3.split(",") if k.strip())

def play_sound(key):
    if VOLUMES.get(key, VOLUMES["en"]) <= 0.0:
        return
    sound_file = SOUNDS.get(key, SOUNDS["en"])
    subprocess.Popen(
        ["paplay", sound_file],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

# 2. Direct libX11 + libXtst (XRecord) bindings with explicit C signatures
x11 = ctypes.cdll.LoadLibrary("libX11.so.6")
xtst = ctypes.cdll.LoadLibrary("libXtst.so.6")

x11.XInitThreads()
x11.XOpenDisplay.restype = ctypes.c_void_p
x11.XKeycodeToKeysym.restype = ctypes.c_ulong
x11.XKeycodeToKeysym.argtypes = [ctypes.c_void_p, ctypes.c_ubyte, ctypes.c_int]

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

x11.XkbLockGroup.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint]
x11.XkbLockGroup.restype = ctypes.c_int
x11.XkbGetState.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(XkbStateRec)]
x11.XkbGetState.restype = ctypes.c_int
x11.XFlush.argtypes = [ctypes.c_void_p]
x11.XFlush.restype = ctypes.c_int

ctrl_ptr = x11.XOpenDisplay(None)
data_ptr = x11.XOpenDisplay(None)
if not ctrl_ptr or not data_ptr:
    raise RuntimeError("Could not open X11 displays")

ctrl_dpy = ctypes.c_void_p(ctrl_ptr)
data_dpy = ctypes.c_void_p(data_ptr)

# X11 KeySyms for modifier, navigation, and CapsLock keys
CAPSLOCK_KEYSYM = 0xFFE5
IGNORED_KEYSYMS = {
    0xFFE1, 0xFFE2,  # Shift_L, Shift_R
    0xFFE3, 0xFFE4,  # Control_L, Control_R
    0xFFE7, 0xFFE8,  # Meta_L, Meta_R
    0xFFE9, 0xFFEA,  # Alt_L, Alt_R
    0xFFEB, 0xFFEC,  # Super_L, Super_R
    0xFE03,          # ISO_Level3_Shift (AltGr)
    0xFF20,          # Multi_key (Compose)
    0xFF61,          # Print / SysRq
    0xFF14,          # Scroll_Lock
    0xFF7F,          # Num_Lock
    0xFF51, 0xFF52, 0xFF53, 0xFF54,  # Left, Up, Right, Down
}

emacs_focused = False
emacs_key = "en"

def resolve_emacs_key():
    try:
        with open(EMACS_IM_FILE, "r") as f:
            im = f.read().strip().lower()
        if any(k in im for k in IM_2_KEYWORDS):
            return args.lang2
        if any(k in im for k in IM_3_KEYWORDS):
            return args.lang3
    except Exception:
        pass
    return "en"

def watch_emacs_im():
    global emacs_key
    emacs_key = resolve_emacs_key()

    libc = ctypes.cdll.LoadLibrary("libc.so.6")
    libc.inotify_init.restype = ctypes.c_int
    libc.inotify_add_watch.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
    libc.inotify_add_watch.restype = ctypes.c_int

    fd = libc.inotify_init()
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
    for sep in ("#", "="):
        if sep in line:
            wid = line.split(sep, 1)[1].strip()
            if wid.startswith("0x"):
                return wid
    return ""

def watch_active_window():
    global emacs_focused
    proc = subprocess.Popen(
        ["stdbuf", "-oL", "xprop", "-spy", "-root", "_NET_ACTIVE_WINDOW"],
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
            x11.XkbLockGroup(ctrl_dpy, 0x0100, 0)
            x11.XFlush(ctrl_dpy)
        was_emacs = emacs_focused

def check_x11_is_secondary():
    state = XkbStateRec()
    x11.XkbGetState(ctrl_dpy, 0x0100, ctypes.byref(state))
    return state.locked_group == 1

# 3. XRecord structures and event callback
class XRecordRange8(ctypes.Structure):
    _fields_ = [("first", ctypes.c_ubyte), ("last", ctypes.c_ubyte)]

class XRecordRange16(ctypes.Structure):
    _fields_ = [("first", ctypes.c_ushort), ("last", ctypes.c_ushort)]

class XRecordExtRange(ctypes.Structure):
    _fields_ = [
        ("ext_major", XRecordRange8),
        ("ext_minor", XRecordRange16),
    ]

class XRecordRange(ctypes.Structure):
    _fields_ = [
        ("core_requests", XRecordRange8),
        ("core_replies", XRecordRange8),
        ("ext_requests", XRecordExtRange),
        ("ext_replies", XRecordExtRange),
        ("delivered_events", XRecordRange8),
        ("device_events", XRecordRange8),
        ("errors", XRecordRange8),
        ("client_started", ctypes.c_bool),
        ("client_died", ctypes.c_bool),
    ]

class XRecordInterceptData(ctypes.Structure):
    _fields_ = [
        ("id_base", ctypes.c_ulong),
        ("server_time", ctypes.c_ulong),
        ("client_seq", ctypes.c_ulong),
        ("category", ctypes.c_int),
        ("client_swapped", ctypes.c_bool),
        ("data", ctypes.POINTER(ctypes.c_ubyte)),
        ("data_len", ctypes.c_ulong),
    ]

XRecordFromServer = 0
XRecordAllClients = 3
KeyPress = 2
KeyRelease = 3

xtst.XRecordAllocRange.restype = ctypes.POINTER(XRecordRange)
xtst.XRecordCreateContext.restype = ctypes.c_ulong
xtst.XRecordCreateContext.argtypes = [
    ctypes.c_void_p,
    ctypes.c_int,
    ctypes.POINTER(ctypes.c_ulong),
    ctypes.c_int,
    ctypes.POINTER(ctypes.POINTER(XRecordRange)),
    ctypes.c_int,
]
xtst.XRecordEnableContext.argtypes = [
    ctypes.c_void_p,
    ctypes.c_ulong,
    ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.POINTER(XRecordInterceptData)),
    ctypes.c_void_p,
]
xtst.XRecordFreeData.argtypes = [ctypes.POINTER(XRecordInterceptData)]

pressed_keycodes = set()

@ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.POINTER(XRecordInterceptData))
def handle_xrecord_event(_, hook_ptr):
    hook = hook_ptr.contents
    try:
        if hook.category != XRecordFromServer or not hook.data:
            return

        event_type = hook.data[0] & 0x7F
        keycode = hook.data[1]

        if event_type == KeyRelease:
            pressed_keycodes.discard(keycode)
            return

        if event_type == KeyPress:
            # Ignore X11 auto-repeat keystrokes while key is held down
            if keycode in pressed_keycodes:
                return
            pressed_keycodes.add(keycode)

            keysym = x11.XKeycodeToKeysym(ctrl_dpy, keycode, 0)

            # 0xFFE5 = Caps_Lock, 0xFE0C = ISO_First_Group (mapped by grp:shift_caps_switch)
            if keysym in (CAPSLOCK_KEYSYM, 0xFE0C):
                if emacs_focused:
                    time.sleep(0.01)
                    x11.XkbLockGroup(ctrl_dpy, 0x0100, 0)
                    x11.XFlush(ctrl_dpy)
                    subprocess.Popen(
                        ["emacsclient", "-e", "(quail-sound-capslock-mode 'toggle)"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                return

            if keysym in IGNORED_KEYSYMS:
                return

            if emacs_focused:
                sound_key = emacs_key
            else:
                sound_key = args.lang2 if check_x11_is_secondary() else "en"

            play_sound(sound_key)
    finally:
        xtst.XRecordFreeData(hook_ptr)

threading.Thread(target=watch_emacs_im, daemon=True).start()
threading.Thread(target=watch_active_window, daemon=True).start()

rec_range = xtst.XRecordAllocRange()
rec_range.contents.device_events.first = KeyPress
rec_range.contents.device_events.last = KeyRelease

clients = (ctypes.c_ulong * 1)(XRecordAllClients)
ctx = xtst.XRecordCreateContext(data_dpy, 0, clients, 1, ctypes.byref(rec_range), 1)
if not ctx:
    raise RuntimeError("Could not create XRecord context")

try:
    xtst.XRecordEnableContext(data_dpy, ctx, handle_xrecord_event, None)
except KeyboardInterrupt:
    pass

## You can pre-compile the script into bytecode if you want slightly faster startup:
#    python3 -m py_compile ~/.local/bin/layoutSounds.py
