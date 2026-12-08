;;; quail-sound.el --- Broadcast Quail input method and toggle software CapsLock -*- lexical-binding: t; -*-

;; Author: Sergio Pokrovskij
;; Version: 1.0
;; Package-Requires: ((emacs "26.1"))
;; Keywords: convenience, multimedia, i18n

;;; Commentary:
;; Helper package for layoutSounds.py.  Writes the active Quail input method
;; to /dev/shm/emacs_im in RAM and provides an Emacs-only software CapsLock
;; minor mode triggered via emacsclient.

;;; Code:

(require 'server)

(defgroup quail-sound nil
  "Integration between Emacs Quail input methods and layoutSounds.py."
  :group 'i18n)

(defcustom quail-sound-im-file
  (expand-file-name
   "emacs_im"
   (or (getenv "XDG_RUNTIME_DIR")
       (format "/dev/shm/layoutSounds-%d" (user-uid))))
  "RAM-backed file path where the active Quail input method name is written."
  :type 'file
  :group 'quail-sound)

(defvar quail-sound--last-im nil
  "Cached name of the last written Quail input method.")

(defun quail-sound-update-im-file (&rest _)
  "Write the active Quail input method to `quail-sound-im-file' when it changes."
  (let ((im (or current-input-method "default")))
    (unless (equal im quail-sound--last-im)
      (setq quail-sound--last-im im)
      (with-temp-file quail-sound-im-file
        (insert im)))))

;;;###autoload
(define-minor-mode quail-sound-capslock-mode
  "Software CapsLock inside Emacs without affecting X11 terminals."
  :lighter " CAPS"
  :global t
  :group 'quail-sound
  (if quail-sound-capslock-mode
      (add-hook 'post-self-insert-hook #'quail-sound--upcase-last-char)
    (remove-hook 'post-self-insert-hook #'quail-sound--upcase-last-char)))

(defun quail-sound--upcase-last-char ()
  "Upcase the just-inserted character when `quail-sound-capslock-mode' is active."
  (when (and quail-sound-capslock-mode
             (characterp last-command-event)
             (not (eq last-command-event ?\n)))
    (save-excursion
      (backward-char 1)
      (upcase-region (point) (1+ (point))))))

;;;###autoload
(define-minor-mode quail-sound-mode
  "Global minor mode to broadcast Quail input methods to layoutSounds.py."
  :global t
  :group 'quail-sound
  (if quail-sound-mode
      (progn
        (unless (server-running-p)
          (server-start))
        (add-hook 'post-command-hook #'quail-sound-update-im-file)
        (add-hook 'window-selection-change-functions #'quail-sound-update-im-file)
        (quail-sound-update-im-file))
    (remove-hook 'post-command-hook #'quail-sound-update-im-file)
    (remove-hook 'window-selection-change-functions #'quail-sound-update-im-file)))

(provide 'quail-sound)
;;; quail-sound.el ends here
