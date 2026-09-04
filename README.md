# Mac Online Snipping (snipbb)

Auto-upload macOS screenshots to [imgbb.com](https://imgbb.com) and copy the
direct link to your clipboard — with **zero user interaction** after install.

Take a snip with `⌘⇧4`, release the mouse, and the direct URL is already on
your clipboard, ready to paste anywhere.

---

## עברית

תוכנה למק שמעלה את כל צילומי המסך שלך אוטומטית ל־imgbb ומעתיקה את הקישור
הישיר ללוח־ההעתקה. **בלי לחיצה אחת נוספת אחרי ההתקנה.**

הפעולה שלך: `⌘⇧4` → סמן איזור → שחרר.
מה שקורה מאחורי הקלעים: הצילום נשמר → מועלה ל־imgbb → הקישור בלוח → התראה.
מה שנשאר לך: להדביק את הקישור איפה שאתה רוצה.

---

## Features

- 🖼 Watches your macOS screenshot folder for new PNGs
- ⬆ Uploads to imgbb.com via their public API
- 📋 Auto-copies the direct image URL to the clipboard
- 🔔 Native macOS notification when done
- 🔁 Runs as a LaunchAgent — auto-starts on login, restarts on crash
- 🌍 Recognises screenshots in 10+ languages (English, Hebrew, Spanish, French, German, Dutch, Italian, Japanese, Chinese, Korean)
- 🔒 **Zero Privacy prompts required** — the installer redirects screenshots to `~/Pictures/Screenshots`, a folder not guarded by macOS TCC
- 🐍 Pure Python 3 standard library — no `pip install`, no dependencies
- ⚙️ Editable config: change API key, expiration, URL type, or auto-delete after upload

## Requirements

- macOS (tested on 12+; should work back to 10.15)
- Python 3 (ships with the Xcode Command Line Tools, or install via Homebrew)
- A free imgbb API key — grab one at <https://api.imgbb.com/>

## Install

```bash
git clone https://github.com/Yakov-Tome/Mac-Online-Snipping.git
cd Mac-Online-Snipping
./install.sh YOUR_IMGBB_API_KEY
```

Alternatives if you don't want to pass the key on the command line:

```bash
SNIPBB_API_KEY=YOUR_IMGBB_API_KEY ./install.sh   # via env var
./install.sh                                     # interactive prompt
```

The installer will:

1. Copy `snipbb.py` to `~/.local/share/snipbb/`
2. Install a `snipbb` CLI wrapper to `~/.local/bin/`
3. Save your API key to `~/.config/snipbb/config.json`
4. Redirect macOS screenshots to `~/Pictures/Screenshots` (so the background
   daemon can read them without any Privacy grant — see [Why this folder?](#why-picturesscreenshots))
5. Register a LaunchAgent at `~/Library/LaunchAgents/com.snipbb.daemon.plist`
   that auto-starts at login

That's it. Press `⌘⇧4`, take a snip, and paste the URL.

## Usage

Just take screenshots normally:

| Shortcut | What it does |
|----------|--------------|
| `⌘⇧4`  | Drag to select an area — link on clipboard when you release |
| `⌘⇧3`  | Capture the whole screen — same auto-upload |
| `⌘⇧5`  | Screenshot toolbar — same auto-upload after you save |

## CLI

Add `~/.local/bin` to your PATH (or use the full path) to get the `snipbb`
command:

```bash
snipbb status                    # is the daemon running?
snipbb show-config               # print current config
snipbb set-key <NEW_API_KEY>     # change the imgbb API key
snipbb set <key> <value>         # change any config field (see below)
snipbb edit                      # open config.json in TextEdit
snipbb open-folder               # open the screenshot folder in Finder
snipbb logs                      # tail the daemon log
snipbb restart                   # reload the LaunchAgent
snipbb test-upload [PATH]        # force-upload a specific file (or the newest PNG)
```

## Configuration

`~/.config/snipbb/config.json`:

```json
{
  "api_key": "",
  "screenshot_dir": "/Users/you/Pictures/Screenshots",
  "delete_after_upload": false,
  "notifications": true,
  "url_field": "url",
  "expiration_seconds": 0,
  "poll_interval": 0.5
}
```

| Field | Meaning |
|-------|---------|
| `api_key` | Your imgbb API key |
| `screenshot_dir` | Folder to watch. `null` = auto-detect from macOS setting |
| `delete_after_upload` | `true` deletes the local PNG once uploaded |
| `notifications` | `false` silences the macOS toasts |
| `url_field` | `"url"` for the raw image, `"display_url"` for the imgbb viewer page image |
| `expiration_seconds` | `0` = never expires. Otherwise 60–15,552,000 (auto-delete on imgbb) |
| `poll_interval` | Seconds between folder scans |

Examples:

```bash
snipbb set delete_after_upload true       # keep your Screenshots folder empty
snipbb set expiration_seconds 604800      # auto-delete from imgbb after 1 week
snipbb set notifications false            # silent mode
```

## Why `~/Pictures/Screenshots`?

On macOS Ventura+, background processes need an explicit user grant in
**System Settings → Privacy & Security → Files and Folders** to read
`~/Desktop`, `~/Documents`, and `~/Downloads`. That's a manual click that
can't be automated.

`~/Pictures/Screenshots` is **not** in the TCC-protected list, so the
LaunchAgent can watch it freely — no prompts, no clicks, no `snipbb restart`
after granting permission.

If you'd rather keep screenshots on the Desktop, run:

```bash
defaults write com.apple.screencapture location ~/Desktop
killall SystemUIServer
```

…then grant Full Disk Access (or Files and Folders → Desktop) to your
Python 3 binary in System Settings, and finally `snipbb restart`.

## Uninstall

```bash
./uninstall.sh          # keeps ~/.config/snipbb (your API key + logs)
./uninstall.sh --purge  # deletes the config too
```

The screenshot save location stays at `~/Pictures/Screenshots` (uninstall
doesn't touch macOS settings). Restore it manually if you want:

```bash
defaults write com.apple.screencapture location ~/Desktop
killall SystemUIServer screencaptureui
```

## Troubleshooting

- **Nothing happens after a screenshot.** Check `snipbb logs`. Common causes:
  - Screenshot saved somewhere other than the watched folder — verify with
    `defaults read com.apple.screencapture location`. If needed:
    `defaults write com.apple.screencapture location ~/Pictures/Screenshots && killall screencaptureui SystemUIServer`.
  - No API key configured — `snipbb set-key <KEY>`.
  - Network offline — the log will show the HTTP error.
- **Daemon not running.** `snipbb status`. If dead, `snipbb restart`.
- **Notifications don't appear.** macOS may need permission for Script Editor
  notifications. The clipboard still works even if notifications are silent.
- **API key rotated / different key.** `snipbb set-key <NEW_KEY>` then
  `snipbb restart`.

## How it works (short version)

1. macOS writes new screenshots to `~/Pictures/Screenshots` as `.png` files.
2. The `snipbb` LaunchAgent polls that folder every 0.5s (negligible CPU).
3. When a new `.png` appears, the daemon:
   - Waits for the file size to stabilise (writes are fast, but let's be safe)
   - Confirms it's actually a screenshot (via `xattr com.apple.metadata:kMDItemIsScreenCapture` or a multi-locale filename pattern)
   - Base64-encodes and POSTs to `https://api.imgbb.com/1/upload`
   - Copies `data.url` from the response to the clipboard via `pbcopy`
   - Fires a `display notification` via `osascript`

## License

MIT
