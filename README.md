# Layout Sounds (`layout_sounds`)

A zero-latency, zero-bloat, event-driven Linux daemon that plays distinct keyboard click sounds depending on your active keyboard layout—seamlessly bridging **X11 (`setxkbmap` / `xxkb`)**, **i3wm / Openbox / Cinnamon**, and **Emacs Quail** input methods.

## Features

* **Layout-Specific Audio Feedback:** Plays distinct pre-loaded `.wav` sounds for English/Esperanto (`en.wav`), Russian (`ru.wav`), and Emacs Esperanto Quail (`eo.wav`).
* **Zero-Bloat, Zero-Subprocess Audio:** Pre-loads and volume-scales `.wav` waveforms directly in RAM using Python's standard library (`wave`, `audioop`) and `libpulse-simple` via `ctypes`—no heavy multimedia dependencies (`pygame`, `numpy`) and no external processes spawned per keystroke.
* **Event-Driven & Zero Disk Wear:** Uses Linux `evdev` + `selectors` for hardware key capture, `libX11` (`ctypes`) for instant XKB group reads, and kernel `inotify` watching `/dev/shm` (RAM disk) for Emacs input method changes.
* **Universal EWMH + Emacs Quail Integration:**
  * Uses `xprop -spy` on `_NET_ACTIVE_WINDOW` so it works identically across **i3wm**, **Openbox**, **Linux Mint Cinnamon**, **XFCE**, and **MATE**.
  * Automatically disables `Shift+CapsLock` X11 layout switching and resets X11 back to the base Latin group (`Group 0`) while Emacs is focused so it never clashes with Quail, while letting `xxkb` preserve per-window Russian states across all other windows.
* **Silent Navigation & Modifiers:** Filters out modifier keys (`Shift`, `Ctrl`, `Alt`, `Super`, `Compose`, `CapsLock`) and arrow keys so only typing keys produce sound.

---

## Architecture Overview

```text
┌───────────────────┐     evdev (/dev/input)     ┌──────────────────────────────┐
│  Physical/USB KB  │ ─────────────────────────► │                              │
└───────────────────┘                            │                              │
                                                 │       layout_sounds.py       │
┌───────────────────┐     EWMH (_NET_ACTIVE)     │                              │    libpulse-simple (RAM)
│ i3/Openbox/Mint   │ ─────────────────────────► │  • Toggles XKB switch opts   │ ─────────────────────────► PulseAudio / PipeWire
└───────────────────┘                            │  • Reads XKB group (libX11)  │
                                                 │  • Watches /dev/shm/emacs_im │
┌───────────────────┐     writes to /dev/shm     │                              │
│   Emacs (Quail)   │ ─────────────────────────► │                              │
└───────────────────┘                            └──────────────────────────────┘
```

---

## Requirements

* **OS / WM:** Linux under X11 (tested on Linux Mint with i3wm, Openbox)
* **System Utilities:** `x11-xkb-utils` (`setxkbmap`), `x11-utils` (`xprop`), `libpulse0` (`libpulse-simple.so.0`), and `xxkb` (optional, for per-window X11 layout memory)
* **Python 3 Dependency (`~200 KB`):**
  ```bash
  sudo apt update
  sudo apt install -y python3-evdev
  ```

---

## Installation & Setup

### 1. Grant Input Device Permissions
Add your user to the `input` group so that `evdev` can read
`/dev/input/event*` without `sudo`:

```bash
sudo usermod -aG input $USER
```
*(Log out and log back in—or reboot—for the group membership to take effect).*

### 2. Prepare Sound Files
Place three short 16-bit PCM `.wav` files (ideally 15–30 ms) in `~/Music/kb_sounds/`:

* `~/Music/kb_sounds/en.wav`
* `~/Music/kb_sounds/ru.wav`
* `~/Music/kb_sounds/eo.wav`

### Option A: Generate Minimal Synthesized Clicks (`sox`)
If you do not have custom `.wav` samples yet, you can generate clean 16-bit PCM clicks using `sox` (`sudo apt install -y sox`):

```bash
mkdir -p ~/Music/kb_sounds
sox -n -r 44100 -b 16 -e signed-integer -c 1 ~/Music/kb_sounds/en.wav synth 0.015 sine 1200 fade 0 0.015 0.010
sox -n -r 44100 -b 16 -e signed-integer -c 1 ~/Music/kb_sounds/ru.wav synth 0.020 sine 550 fade 0 0.020 0.015
sox -n -r 44100 -b 16 -e signed-integer -c 1 ~/Music/kb_sounds/eo.wav synth 0.018 sine 850 fade 0 0.018 0.012
```

#### Option B: Convert Existing `.wav` Files to Standard 16-Bit PCM
Python's built-in `wave` module only supports standard PCM WAV headers (`format 1`). If your `.wav` files use `WAVE_FORMAT_EXTENSIBLE` (in order to avoid `wave.Error: unknown format: 65534`) or 24-bit/32-bit float audio, convert them with `sox` or `ffmpeg`:

```bash
cd ~/Music/kb_sounds
for f in en ru eo; do
    sox "\${f}.wav" -b 16 -e signed-integer "\${f}_pcm.wav" && mv "\({f}_pcm.wav" "\){f}.wav"
done
```

### 3. Install the Daemon Script
Save the daemon script to `~/.local/bin/layout_sounds.py` and make it executable:

```bash
mkdir -p ~/.local/bin
chmod +x ~/.local/bin/layout_sounds.py
```
## Configuration
### 1. xxkb (`~/.xxkbrc`)
This should be done for those using Emacs.

Emacs has its own i18n system (the Quail input methods), which relies
on the ASCII interpretation of the ASCII keys by OS (it is unusable
under an XSysten Russian layout). Thus we use **xxkb** in order to
prevent overriding Emacs's Latin base state. Add this to its
configuration file `~/.xxkbrc`:
```xresources
XXkb.app_list.wm_class_class.start_alt: Emacs
XXkb.app_list.wm_class_class.alt_group1: Emacs
XXkb.app_list.wm_class_class.ignore: Emacs
```

### 2. Initial Window Manager/Desktop Environment Configuration

Configure initial XKB options (CapsLock for Latin/Esperanto,
Shift+CapsLock for Russian, Scroll Lock LED as Russian indicator, and
Scroll Lock key as Compose), start xxkb, and bind $mod+F12 to toggle
typing sounds on/off.

#### 2.1. i3wm (`~/.config/i3/config`)
**Note/** In some settings below the `epo` layout is my layout from
<https://github.com/pok49/xkb-epo>. You’d probably rather use
`us` or e.g. `za` — these will work just as well.
```bash
# CUSTOMIZE: Adjust layouts, variants, and options (e.g., compose:prsc or compose:sclk)
exec --no-startup-id setxkbmap \
    -layout "epo,ru" \         # you may prefer "us,ru" or "za,ru"
    -variant ",phonetic" \     # remove it if you prefer russian-computer
    -option "" \
    -option "grp:shift_caps_switch,grp_led:scroll,lv3:ralt_switch,altgr:latch,compose:sclk"

# Per-window layout manager
exec --no-startup-id sh -c "sleep 1 && xxkb"

# Start Layout Sounds daemon (restarts cleanly on $mod+Shift+r)
exec_always --no-startup-id sh -c "pkill -x layout_sounds.py; ~/.local/bin/layout_sounds.py"

# CUSTOMIZE: Change $mod+F12 to your preferred mute/unmute hotkey
bindsym $mod+F12 exec --no-startup-id sh -c "pkill -x layout_sounds.py || ~/.local/bin/layout_sounds.py"
```

#### 2.2. Openbox
##### 2.2.1. Openbox Autostart (`~/.config/openbox/autostart`)

Openbox runs `~/.config/openbox/autostart` as a standard shell script
on login, so trailing `&` symbols are required for background daemons:
```bash
# CUSTOMIZE: Adjust layouts, variants, and options (e.g., compose:prsc or compose:sclk)
setxkbmap \
    -layout "us,ru" \
    -option "" \
    -option "grp:shift_caps_switch,grp_led:scroll,lv3:ralt_switch,altgr:latch,compose:sclk"

# Per-window layout manager
(sleep 1 && xxkb) &

# Start Layout Sounds daemon
(pkill -x layout_sounds.py; ~/.local/bin/layout_sounds.py) &
```
##### 2.2.2. Toggle Hotkey in Openbox (`~/.config/openbox/rc.xml`)
Inside the <keyboard> section of `~/.config/openbox/rc.xml`, add a
<keybind> for `W-F12` (`Super + F12`) to toggle typing sounds on and off:
```xml
<!-- CUSTOMIZE: Change W-F12 to your preferred mute/unmute hotkey -->
<keybind key="W-F12">
  <action name="Execute">
    <command>sh -c "pkill -x layout_sounds.py || ~/.local/bin/layout_sounds.py"</command>
  </action>
</keybind>
```

#### 3. Linux Mint Cinnamon
You can configure Linux Mint Cinnamon using its built-in **Startup
Applications** manager (or `~/.config/autostart/*.desktop` files) and
**Keyboard Shortcuts** settings — no manual config-file hacking required.

##### 3.1. Initial XKB Layout & Autostart (`~/.config/autostart/`)

Because Cinnamon's built-in keyboard settings daemon can overwrite
`setxkbmap` if run immediately at login, add a brief `sleep 2` delay when
launching via Startup Applications (or create the .desktop autostart
files below):

3.1.1. XKB Layout & Options (`~/.config/autostart/xkb-custom.desktop`):
Create ~/.config/autostart/xkb-custom.desktop:
```ini
[Desktop Entry]
Type=Application
Name=Custom XKB Layout
Exec=sh -c "sleep 2 && setxkbmap -layout 'za,ru' -option '' -option 'grp:shift_caps_switch'"
X-GNOME-Autostart-enabled=true
```
(This is a simplified setxkbmap setting as compared to the above VM
ones. You can use those more elaborate settings as well, if you wish.)

3.1.2. Layout Sounds Daemon (`~/.config/autostart/layout-sounds.desktop`):
Create ~/.config/autostart/layout-sounds.desktop:
```ini
[Desktop Entry]
Type=Application
Name=Layout Sounds
Exec=sh -c "pkill -x layout_sounds.py; ~/.local/bin/layout_sounds.py"
X-GNOME-Autostart-enabled=true
```
(Note: Cinnamon manages multiple keyboard layouts natively in
System **Settings → Keyboard → Layouts**, so xxkb is usually unnecessary
under Cinnamon — disable Cinnamon's built-in layout indicator if you
prefer managing layouts strictly via setxkbmap).

##### 3.2. Toggle Hotkey in Cinnamon

 1. Open **System Settings → Keyboard → Shortcuts → Custom Shortcuts**.
 2. Click **Add custom shortcut**.
 3. Set **Name** to Toggle Layout Sounds and **Command** to:
    ```bash
    sh -c "pkill -x layout_sounds.py || ~/.local/bin/layout_sounds.py"
    ```
 4. Click the newly added entry under **Keyboard bindings** and press
    **Super+F12** (or your preferred key combination).

### 3. Emacs (~/.emacs or ~/.emacs.d/init.el)

Broadcast active Quail input method changes (C-\) to /dev/shm/emacs_im in RAM:
```elisp
(defvar my/last-emacs-im nil)

(defun my/update-emacs-im-file (&rest _)
  "Write the active Quail input method to /dev/shm/emacs_im only when it changes."
  (let ((im (or current-input-method "default")))
    (unless (equal im my/last-emacs-im)
      (setq my/last-emacs-im im)
      (with-temp-file "/dev/shm/emacs_im"
        (insert im)))))

(add-hook 'post-command-hook #'my/update-emacs-im-file)
(add-hook 'window-selection-change-functions #'my/update-emacs-im-file)

;; Initialize on startup
(my/update-emacs-im-file)
```

## Customization

 * **Volume Levels:** Edit the `VOLUMES` dictionary in `layout_sounds.py`
   (0.02 = subtle, 0.05 = soft, 0.15 = prominent).
 * **Ignored Keys:** Add or remove `evdev.ecodes.KEY_*` constants
   in `IGNORED_KEYS` to silence additional keys (e.g., `KEY_SPACE,
   KEY_BACKSPACE, KEY_TAB, KEY_ESC`). 
 * **Custom Quail Method Names:** Update `resolve_emacs_key()` if you use
   custom Quail input methods whose names do not contain "russian",
   "cyrillic", or "esperanto".

The user-configurable settings are marked with # CUSTOMIZE: in the code blocks above:

| Parameter	  | Location			| Default			| Common Alternatives
| :--------       | :-------        		| :------         		| :------------------
| Compose Key	  | BASE_OPTS, i3/config	| compose:sclk (Scroll Lock)	| compose:menu
| Layouts&Variants| set_xkb_options(), i3/config | "epo,ru" / ",phonetic"	| "us,ru" / "," (Standard QWERTY + ЙЦУКЕН)
| Layout Switchers| NORMAL_OPTS, i3/config	| grp:shift_caps_switch	        | grp:alt_shift_toggle, grp:caps_toggle, grp:win_space_toggle
| LED Indicator	  | BASE_OPTS, i3/config	| grp_led:scroll (ScrollLock LED) | grp_led:caps, grp_led:num
| Volume Levels	  | VOLUMES in layout_sounds.py	| 0.03 – 0.05	                | 0.01 (barely audible) to 0.20 (loud)
| Silent Keys	  | IGNORED_KEYS in layout_sound | s.py	Modifiers + Arrow keys	| Add KEY_SPACE, KEY_BACKSPACE, KEY_TAB, KEY_ESC
| Emacs Quail Names | resolve_emacs_key()	| "russian", "cyrillic", "esperanto" | Add custom method substrings (e.g., "rfc1345")
| Mute Hotkey	  | ~/.config/i3/config	        | $mod+F12	                | $mod+Shift+m, XF86AudioMute
