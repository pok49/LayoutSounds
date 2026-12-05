
Layout Sounds (layout_sounds)

A zero-latency, event-driven Linux daemon that plays distinct keyboard click sounds depending on your active keyboard layout—seamlessly bridging X11 (setxkbmap / xxkb), i3wm, and Emacs Quail input methods.

Features

• Layout-Specific Audio Feedback: Plays different pre-loaded .wav sounds for English/Esperanto (en.wav), Russian (ru.wav), and Emacs Esperanto Quail (eo.wav).
• Zero-Subprocess Audio Playback: Pre-loads .wav waveforms into RAM via pygame.mixer and numpy with individualized per-language volume scaling—no external processes spawned per keystroke.
• Event-Driven & Zero Disk Wear: Uses Linux evdev + selectors for hardware key capture, libX11 (ctypes) for instant XKB group reads, and kernel inotify watching /dev/shm (RAM disk) for Emacs input method changes.
• Smart Emacs + i3wm Integration:
	• Automatically disables Shift+CapsLock X11 layout switching while Emacs is focused so it never clashes with Quail.
	• Resets X11 back to the base Latin group (Group 0) when entering Emacs while letting xxkb preserve per-window Russian states across all other windows.
• Silent Navigation & Modifiers: Filters out modifier keys (Shift, Ctrl, Alt, Super, Compose, CapsLock) and arrow keys so only typing keys produce sound.
