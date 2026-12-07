# Layout Sounds (`layoutSounds.py`)

A zero-latency, lightweight, event-driven Linux daemon that plays distinct keyboard click sounds depending on your active keyboard layout—seamlessly bridging **X11 (`setxkbmap` / `xxkb`)**, **i3wm / Openbox / Cinnamon**, and **Emacs Quail** input methods.

## Features

* **Layout-Specific Audio Feedback:** Plays distinct pre-scaled `.wav` sounds for English (`en.wav`) and two customizable secondary languages (defaults: `ru.wav` and Emacs `eo.wav`).
* **Zero-Bloat Audio Pipeline:** Pre-scales 16-bit PCM `.wav` waveforms into `/dev/shm` (RAM disk) at startup using Python's built-in `wave` and `array` modules and triggers playback via `paplay`—no heavy multimedia dependencies (`pygame`, `numpy`) and zero SSD wear.
* **Machine-Independent CLI Configuration:** Adjust per-language volume levels, custom sound names, and Emacs Quail keyword matchers directly via command-line flags in your window manager config without modifying the script.
* **Event-Driven Architecture:** Uses Linux `evdev` + `selectors` for hardware key capture, `libX11` (`ctypes`) for instant XKB group reads, and kernel `inotify` watching `/dev/shm` for Emacs input method changes.
* **Universal EWMH + Emacs Quail Integration:**
  * Tracks window focus via `xprop -spy` on `_NET_ACTIVE_WINDOW`, working identically across **i3wm**, **Openbox**, **Linux Mint Cinnamon**, **XFCE**, and **MATE**.
  * Resets X11 back to the base English/Latin group (`Group 0`) when entering Emacs while letting `xxkb` preserve per-window secondary layout states across all other windows.
  * Intercepts physical `CapsLock` presses inside Emacs to toggle an Emacs-only software uppercase minor mode (`quail-sound-capslock-mode`) via `emacsclient` without switching X11 to the secondary layout or affecting terminals.
* **Silent Navigation & Modifiers:** Filters out modifier keys (`Shift`, `Ctrl`, `Alt`, `Super`, `Compose`, `CapsLock`) and arrow keys so only typing keys produce sound.

---

## Repository Contents

* **`layoutSounds.py`** — Background daemon capturing `evdev` keystrokes, monitoring XKB layout state and active window focus, and playing cached `.wav` clicks from `/dev/shm`.
* **`quail-sound.el`** — Standalone Emacs minor mode that broadcasts active Quail input methods (`C-\`) to `/dev/shm/emacs_im` and provides Emacs-only software `CapsLock`.
* **`kb_sounds/`** — Ready-to-use 16-bit PCM `.wav` click samples (`en.wav`, `ru.wav`, `eo.wav`).

---

## Architecture Overview

```text
┌───────────────────┐     evdev (/dev/input)     ┌──────────────────────────────┐
│  Physical/USB KB  │ ─────────────────────────► │                              │
└───────────────────┘                            │                              │
                                                 │       layoutSounds.py        │
┌───────────────────┐     EWMH (_NET_ACTIVE)     │                              │     paplay (/dev/shm)
│ i3/Openbox/Mint   │ ─────────────────────────► │  • Guards Emacs XKB group    │ ───────────────────────► PulseAudio / PipeWire
└───────────────────┘                            │  • Reads XKB group (libX11)  │
                                                 │  • Watches /dev/shm/emacs_im │
┌───────────────────┐   writes /dev/shm/emacs_im │  • Toggles Emacs CAPS mode   │
│ Emacs (quail-sound)│ ◄────────────────────────► │                              │
└───────────────────┘      via emacsclient       └──────────────────────────────┘
```

---

## Requirements

* **OS / WM:** Linux under X11 (tested on Linux Mint with i3wm, Openbox)
* **System Utilities:** `x11-xkb-utils` (`setxkbmap`), `x11-utils` (`xprop`), `pulseaudio-utils` (`paplay`), and `xxkb` (optional, for per-window X11 layout memory)
* **Python 3 Dependency (`~200 KB`):**
  ```bash
  sudo apt update
  sudo apt install -y python3-evdev
  ```

---

## Installation & Setup

### 1. Grant Input Device Permissions
Add your user to the `input` group so `evdev` can read `/dev/input/event*` without `sudo`:

```bash
sudo usermod -aG input $USER
```
*(Log out and log back in—or reboot—for the group membership to take effect).*

### 2. Prepare Sound Files
Place three short 16-bit PCM `.wav` files (ideally 15–30 ms) in `~/Music/kb_sounds/`:

* `~/Music/kb_sounds/en.wav` (Base English / default layout)
* `~/Music/kb_sounds/ru.wav` (2nd layout, customizable via `--lang-2`)
* `~/Music/kb_sounds/eo.wav` (3rd Emacs Quail layout, customizable via `--lang-3`)

#### Option A: Generate Minimal Synthesized Clicks (`sox`)
If you do not have custom `.wav` samples yet, you can generate clean 16-bit PCM clicks using `sox` (`sudo apt install -y sox`):

```bash
mkdir -p ~/Music/kb_sounds
sox -n -r 44100 -b 16 -e signed-integer -c 1 ~/Music/kb_sounds/en.wav synth 0.015 sine 1200 fade 0 0.015 0.010
sox -n -r 44100 -b 16 -e signed-integer -c 1 ~/Music/kb_sounds/ru.wav synth 0.020 sine 550 fade 0 0.020 0.015
sox -n -r 44100 -b 16 -e signed-integer -c 1 ~/Music/kb_sounds/eo.wav synth 0.018 sine 850 fade 0 0.018 0.012
```

#### Option B: Convert Existing `.wav` Files to Standard 16-Bit PCM
Python's built-in `wave` module only supports standard PCM WAV headers (`format 1`). If your `.wav` files use `WAVE_FORMAT_EXTENSIBLE` (in order to avoid `wave.Error: unknown format: 65534`) or 24-bit/32-bit float audio, convert them with `sox`:

```bash
cd ~/Music/kb_sounds
for f in en ru eo; do
    sox "${f}.wav" -b 16 -e signed-integer "${f}_pcm.wav" && mv "${f}_pcm.wav" "${f}.wav"
done
```

### 3. Install the Daemon Script
Save the daemon script to `~/.local/bin/layoutSounds.py` and make it executable:

```bash
mkdir -p ~/.local/bin
cp layoutSounds.py ~/.local/bin/
chmod +x ~/.local/bin/layoutSounds.py
```

---

### 4. Applications Configuration
#### 4.1. xxkb (`~/.xxkbrc`)
This should be done for those using Emacs.

Emacs has its own i18n system (the Quail input methods), which relies
on the ASCII interpretation of the ASCII keys by OS (it is unusable
under an XSysten Russian layout). Thus we use **xxkb** in order to
prevent overriding Emacs's Latin base state. Add this to its
configuration file `~/.xxkbrc`:
```properties
XXkb.app_list.wm_class_class.start_alt: Emacs
XXkb.app_list.wm_class_class.alt_group1: Emacs
XXkb.app_list.wm_class_class.ignore: Emacs
```

#### 4.2. Emacs (`quail-sound.el`)
Copy `quail-sound.el` from this repository into your Emacs load path
(e.g., `~/.emacs.d/lisp/`) and enable `quail-sound-mode` in your
`~/.emacs` or `~/.emacs.d/init.el`:

```elisp
(add-to-list 'load-path "~/.emacs.d/lisp/") ; if you put it to ~/.emacs.d/lisp/
(require 'quail-sound)
(quail-sound-mode 1)
```

---

### 5. Window Manager/Desktop Environment Configuration

Configure initial XKB options:
 * CapsLock for Latin/Esperanto,
 * Shift+CapsLock for Russian, Scroll Lock LED as Russian indicator, and
 * Scroll Lock key as Compose);
start xxkb, and bind $mod+F12 to toggle typing sounds on/off.

#### 5.1. i3wm (`~/.config/i3/config`)
**Note** In some settings below the `epo` layout is my layout from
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

# Start LayoutSounds daemon (restarts cleanly on $mod+Shift+r)
exec_always --no-startup-id sh -c "pkill -x layoutSounds.py; ~/.local/bin/layoutSounds.py"

# CUSTOMIZE: Change $mod+F12 to your preferred mute/unmute hotkey
bindsym $mod+F12 exec --no-startup-id sh -c "pkill -x layoutSounds.py || ~/.local/bin/layoutSounds.py"
```

#### 5.2. Openbox
##### 5.2.1. Openbox Autostart (`~/.config/openbox/autostart`)

Openbox runs `~/.config/openbox/autostart` as a standard shell script
on login, so trailing `&` symbols are required for background daemons.
Add to **`~/.config/openbox/autostart`** (here the arguments of
`setxkbmap` are different from those above; you may choose either
version, but one same for both cases):
```bash
# CUSTOMIZE: Adjust layouts, variants, and options (e.g., compose:prsc or compose:menu)
setxkbmap \ # Here other arguments  than above; you may choose either, but same in both cases
    -layout "us,ru" \
    -option "" \
    -option "grp:shift_caps_switch,grp_led:scroll,lv3:ralt_switch,altgr:latch,compose:sclk"

# Per-window layout manager
(sleep 1 && xxkb) &

# Start LayoutSounds daemon
(sleep 2 && pkill -x layoutSounds.py; ~/.local/bin/layoutSounds.py) &
```
##### 5.2.2. Toggle Hotkey in Openbox (`~/.config/openbox/rc.xml`)
Inside the <keyboard> section of `~/.config/openbox/rc.xml`, add a
<keybind> for `W-F12` (`Super+F12`) to toggle typing sounds on and off:
```xml
<!-- CUSTOMIZE: Change W-F12 to your preferred mute/unmute hotkey -->
<keybind key="W-F12">
  <action name="Execute">
    <command>sh -c "pkill -x layoutSounds.py || ~/.local/bin/layoutSounds.py"</command>
  </action>
</keybind>
```

#### 5.3. Linux Mint Cinnamon (Untested)
You can configure Linux Mint Cinnamon using its built-in **Startup
Applications** manager (or `~/.config/autostart/*.desktop` files) and
**Keyboard Shortcuts** settings — no manual config-file hacking required.

##### 5.3.1. Initial XKB Layout & Autostart (`~/.config/autostart/`)

##### 5.3.1.1. XKB Layout & Options (`~/.config/autostart/xkb-custom.desktop`):
Create **`~/.config/autostart/xkb-custom.desktop`**:
```ini
[Desktop Entry]
Type=Application
Name=Custom XKB Layout
Exec=sh -c "sleep 2 && setxkbmap -layout 'za,ru' -option '' -option 'grp:shift_caps_switch'"
X-GNOME-Autostart-enabled=true
```
(This is a simplified setxkbmap setting as compared to the above VM
ones. You can use those more elaborate settings instead, if you wish.)

##### 5.3.1.2. LayoutSounds Daemon (`~/.config/autostart/layoutSounds.desktop`):
Create ~/.config/autostart/layoutSounds.desktop:
```ini
[Desktop Entry]
Type=Application
Name=LayoutSounds
Exec=sh -c "pkill -x layoutSounds.py; ~/.local/bin/layoutSounds.py"
X-GNOME-Autostart-enabled=true
```
(Note: Cinnamon manages multiple keyboard layouts natively in
System **Settings → Keyboard → Layouts**, so xxkb is usually unnecessary
under Cinnamon — disable Cinnamon's built-in layout indicator if you
prefer managing layouts strictly via setxkbmap).

##### 5.3.2. Toggle Hotkey in Cinnamon

 1. Open **System Settings → Keyboard → Shortcuts → Custom Shortcuts**.
 2. Click **Add custom shortcut**.
 3. Set **Name** to Toggle LayoutSounds and **Command** to:
    ```bash
    sh -c "pkill -x layoutSounds.py || ~/.local/bin/layoutSounds.py"
    ```
 4. Click the newly added entry under **Keyboard bindings** and press
    **Super+F12** (or your preferred key combination).

### 6. Customization

#### 6.1. `layoutSounds.py` Command-Line Options

`layoutSounds.py` accepts optional flags so you can keep the script unchanged across different machines and keyboards:

| Flag | Default | Description |
| :--- | :--- | :--- |
| `--sound-dir PATH` | `~/Music/kb_sounds` | Directory containing `en.wav` and your secondary `.wav` files. |
| `--vol FLOAT` | `None` | Unified linear volume scale for all layouts (overrides individual `--vol-*` flags). |
| `--vol-en FLOAT` | `0.16` | Volume scale for the base English layout (`en.wav`). |
| `--vol-2 FLOAT` | `0.12` | Volume scale for the 2nd layout (`<lang-2>.wav`). |
| `--vol-3 FLOAT` | `0.20` | Volume scale for the 3rd Emacs layout (`<lang-3>.wav`). |
| `--lang-2 NAME` | `ru` | Sound filename stem (without `.wav`) for the 2nd X11/Emacs layout. |
| `--lang-3 NAME` | `eo` | Sound filename stem (without `.wav`) for the 3rd Emacs Quail layout. |
| `--im-2 KEYWORDS` | `russian,cyrillic` | Comma-separated Emacs Quail substrings that trigger `<lang-2>.wav`. |
| `--im-3 KEYWORDS` | `esperanto` | Comma-separated Emacs Quail substrings that trigger `<lang-3>.wav`. |


#### 6.2. Example of Customization via Arguments

* **Using different languages (e.g., English + German + French):**
  ```bash
~/.local/bin/layoutSounds.py --lang-2 de --lang-3 fr --im-2 "german" --im-3 "french" --vol 0.18
  ```
* **Using Print Screen as Compose on laptops without a Scroll Lock key:**
Replace `compose:sclk` with `compose:prsc` in your WM's `setxkbmap` autostart command.

#### 6.3. Other Customizations

Edit some constants in `layoutSounds.py` (`# CUSTOMIZE` comments) and your WM autostart rules to tailor the setup:

 * **Silencing additional keys:** Add or remove `evdev.ecodes.KEY_*` constants
   in `IGNORED_KEYS` to silence additional keys (e.g., `KEY_SPACE,
   KEY_BACKSPACE, KEY_TAB, KEY_ESC`). 
 * **Custom Quail Method Names:** Update `resolve_emacs_key()` if you use
   custom Quail input methods whose names do not contain "russian",
   "cyrillic", or "esperanto".

The user-configurable settings are marked with # CUSTOMIZE: in the code blocks above:

| Parameter	  | Location			| Default			| Common Alternatives
| :--------       | :-------        		| :------         		| :------------------
| Compose Key	  | BASE_OPTS, i3/config	| compose:sclk (Scroll Lock)	| compose:menu
| Layouts&Variants| set_xkb_options(), i3/config | "epo,ru" / ",phonetic"	| "us,ru" / "," (Standard QWERTY+ЙЦУКЕН)
| Layout Switchers| NORMAL_OPTS, i3/config	| grp:shift_caps_switch	        | grp:alt_shift_toggle, grp:caps_toggle, grp:win_space_toggle
| LED Indicator	  | BASE_OPTS, i3/config	| grp_led:scroll (ScrollLock LED) | grp_led:caps, grp_led:num
| Volume Levels	  | VOLUMES in layoutSounds.py	| 0.03 – 0.05	                | 0.01 (barely audible) to 0.20 (loud)
| Silent Keys	  | IGNORED_KEYS in layout_sound | s.py	Modifiers + Arrow keys	| Add KEY_SPACE, KEY_BACKSPACE, KEY_TAB, KEY_ESC
| Emacs Quail Names | resolve_emacs_key()	| "russian", "cyrillic", "esperanto" | Add custom method substrings (e.g., "rfc1345")
| Mute Hotkey	  | ~/.config/i3/config	        | $mod+F12	                | $mod+Shift+m, XF86AudioMute


| Parameter | Location | Default | Common Alternatives |
| :--- | :--- | :--- | :--- |
| **Sound Paths** | `EN_SOUND`, `RU_SOUND`, `EO_SOUND` | `~/Music/kb_sounds/*.wav` | Any 16-bit PCM `.wav` file paths |
| **Volume Levels** | `VOLUMES` in `layoutSounds.py` | `0.15` – `0.30` | `0.05` (subtle) to `0.50` (loud) |
| **Compose Key** | WM `setxkbmap` autostart | `compose:sclk` (Scroll Lock) | `compose:prsc` (Print Screen), `compose:ralt` (Right Alt) |
| **Layouts & Variants** | WM `setxkbmap` autostart | `"epo,ru"` / `",phonetic"` | `"us,ru"` / `","` (Standard QWERTY + ЯВЕРТЫ/ЙЦУКЕН) |
| **Layout Switcher** | WM `setxkbmap` autostart | `grp:shift_caps_switch` | `grp:alt_shift_toggle`, `grp:caps_toggle`, `grp:win_space_toggle` |
| LED Indicator | WM setxkbmap autostart | grp_led:scroll (Scroll Lock LED) | grp_led:caps, grp_led:num |
| Silent Keys | IGNORED_KEYS in layoutSounds.py | Modifiers + Arrow keys | Add KEY_SPACE, KEY_BACKSPACE, KEY_TAB, KEY_ESC |
| Emacs Quail Names | resolve_emacs_key() | "russian", "cyrillic", "esperanto" | Add custom method substrings (e.g., "rfc1345") |
| Mute Hotkey | WM keybindings | $mod+F12 / W-F12 | $mod+Shift+m, XF86AudioMute |

