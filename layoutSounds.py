#!/usr/bin/env python3
import array
import ctypes
import os
import selectors
import struct
import subprocess
import threading
import wave
import evdev
from evdev import ecodes

os.environ.setdefault("DISPLAY", ":0")

# --- CUSTOMIZABLE PARAMETERS ---
EN_SOUND = os.path.expanduser("~/Music/kb_sounds/en.wav")
RU_SOUND = os.path.expanduser("~/Music/kb_sounds/ru.wav")
EO_SOUND = os.path.expanduser("~/Music/kb_sounds/eo.wav")

EMACS_IM_DIR = "/dev/shm"
EMACS_IM_NAME = "emacs_im"
EMACS_IM_FILE = os.path.join(EMACS_IM_DIR, EMACS_IM_NAME)

# Individualized linear amplitude scaling (0.02 = subtle, 0.05 = soft, 0.15 = prominent)
VOLUMES = {
    "en": 0.10,  # Adjust English volume
    "ru": 0.13,  # Adjust Russian volume
    "eo": 0.15,  # Adjust Esperanto volume
}

BASE_OPTS = "grp_led:scroll,lv3:ralt_switch,altgr:latch,compose:sclk"
NORMAL_OPTS = f"grp:shift_caps_switch,{BASE_OPTS}"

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

# --- 1. Zero-bloat PulseAudio Simple API playback (pre-loaded & scaled in RAM) ---
pa = ctypes.cdll.LoadLibrary("libpulse-simple.so.0")

class PASampleSpec(ctypes.Structure):
    _fields_ = [
        ("format", ctypes.c_int),
        ("rate", ctypes.c_uint32),
        ("channels", ctypes.c_uint8),
    ]

PA_SAMPLE_S16LE = 3
PA_STREAM_PLAYBACK = 1
pa.pa_simple_new.restype = ctypes.c_void_p

def load_scaled_wav(path, scale):
    with wave.open(path, "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        rate = wf.getframerate()
        frames = wf.readframes(wf.getnframes())

    if sampwidth != 2:
        raise ValueError(f"Expected 16-bit WAV (sampwidth=2), got {sampwidth}")

    samples = array.array("h")  # 'h' = signed 16-bit integer
    samples.frombytes(frames)
    scaled = array.array("h", (int(s * scale) for s in samples))
    return (rate, channels, scaled.tobytes())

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SOUNDS = {
    "en": load_scaled_wav(EN_SOUND, VOLUMES["en"]),
    "ru": load_scaled_wav(RU_SOUND, VOLUMES["ru"]),
    "eo": load_scaled_wav(EO_SOUND, VOLUMES["eo"]),
}

_stream_lock = threading.Lock()
_streams = {}

def _get_stream(rate, channels):
    key = (rate, channels)
    if key not in _streams:
        spec = PASampleSpec(PA_SAMPLE_S16LE, rate, channels)
        err = ctypes.c_int()
        st = pa.pa_simple_new(
            None, b"layout_sounds", PA_STREAM_PLAYBACK, None,
            b"keypress", ctypes.byref(spec), None, None, ctypes.byref(err)
        )
        _streams[key] = ctypes.c_void_p(st) if st else None
    return _streams[key]

def _play_worker(rate, channels, frames):
    with _stream_lock:
        st = _get_stream(rate, channels)
        if st:
            err = ctypes.c_int()
            pa.pa_simple_write(st, frames, len(frames), ctypes.byref(err))

def play_sound(key):
    rate, channels, frames = SOUNDS[key]
    threading.Thread(target=_play_worker, args=(rate, channels, frames), daemon=True).start()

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
        if "russian" in im or "cyrillic" in im:
            return "ru"
        if "e8" in im or "esperanto" in im:
            return "eo"
    except FileNotFoundError:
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

def set_xkb_options(options):
    subprocess.run(
        [
            "setxkbmap",
            "-layout", "epo,ru",
#            "-variant", ",phonetic",
            "-option", "",
            "-option", options,
        ],
        check=False,
    )

def get_window_class(win_id):
    if not win_id or win_id == "0x0":
        return ""
    try:
        out = subprocess.check_output(
            ["xprop", "-id", win_id, "WM_CLASS"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return out.lower()
    except Exception:
        return ""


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
        # Clean format with -notype: "_NET_ACTIVE_WINDOW = 0x1a00003"
        if "=" not in line:
            continue
        win_id = line.split("=", 1)[1].strip()
        if not win_id.startswith("0x") or win_id == "0x0":
            continue

        emacs_focused = "emacs" in get_window_class(win_id)

        if emacs_focused != was_emacs:
            set_xkb_options(BASE_OPTS if emacs_focused else NORMAL_OPTS)
            if emacs_focused:
                x11.XkbLockGroup(display, 0x0100, 0)
                x11.XFlush(display)
            was_emacs = emacs_focused # [Endnote]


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
                    if event.code in IGNORED_KEYS: continue

                    if emacs_focused: sound_key = emacs_key
                    else:
                        sound_key = "ru" if check_x11_is_russian() else "en"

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
