# SnipBB

A real macOS menu-bar app. No Terminal, no commands — download, drag to
Applications, paste your imgbb API key once, done. Every screenshot you take
(`⌘⇧4`) is auto-uploaded to [imgbb.com](https://imgbb.com) and its direct link
is already on your clipboard by the time you release the mouse.

---

## עברית

אפליקציית מק אמיתית שיושבת בשורת התפריטים. בלי טרמינל, בלי פקודות —
מורידים, גוררים ל-Applications, מדביקים מפתח API פעם אחת, וזהו.
כל צילום מסך (`⌘⇧4`) מועלה אוטומטית ל-imgbb והקישור הישיר כבר בלוח ההעתקה
עד שמרימים את העכבר.

---

## Install

1. Open `SnipBB.dmg`
2. Drag **SnipBB** into **Applications**
3. Open SnipBB from Applications / Launchpad
4. First launch asks for a free imgbb API key (one click opens the sign-up
   page) — paste it in and you're done

SnipBB shows up as a small camera icon (📸) in the menu bar. That's the whole
UI — click it for settings, pause, logs, etc. There is no Dock icon and no
menu bar at the top of the screen (it's a background app by design).

> macOS may warn that SnipBB is from an unidentified developer the first
> time you open it (it isn't notarized with a paid Apple Developer account).
> Right-click the app → **Open** → **Open** once to bypass this; every launch
> after that is normal.

## Menu

| Item | What it does |
|---|---|
| השהה / המשך העלאות | Pause/resume watching for new screenshots |
| שירות העלאה | Pick the upload host (imgbb / freeimage.host / Imgur / catbox.moe), toggle automatic fallback, set the Imgur Client ID |
| מפתח API… | Paste/replace your imgbb API key |
| קבל מפתח API בחינם | Opens the imgbb sign-up page in your browser |
| מחק צילום מקומי לאחר העלאה | Delete the local PNG once it's uploaded |
| הצג התראות | Toggle the macOS notification banner |
| סוג קישור | Direct image link vs. the imgbb viewer page |
| תוקף הקישור (imgbb) | Never / 1 day / 1 week / 1 month auto-expiry on imgbb |
| פתח תיקיית צילומי מסך | Opens the watched folder in Finder |
| העתק שוב את הקישור האחרון | Re-copies the last uploaded link |
| יומן פעילות | Opens the log file in Console |
| פתיחה אוטומטית בהתחברות למק | Launch SnipBB automatically at login |
| צא מ-SnipBB | Quits the app |

## Features

- 🖼 Watches your macOS screenshot folder for new PNGs
- ⬆ Uploads to imgbb.com via their public API — or to freeimage.host
  (no key needed), Imgur (free Client ID) or catbox.moe (no key needed)
- 🔁 Automatic fallback: if the selected host fails, the next configured host
  is tried, so you still get a link when one service is down
- 📋 Auto-copies the direct image URL to the clipboard
- 🔔 Native macOS notification when done
- 🖥 Real menu-bar app — pause, settings, and logs are a click away, no
  Terminal ever required
- 🔁 Auto-starts at login (toggle in the menu)
- 🌍 Recognises screenshots in 10+ languages
- 🔒 **Zero Privacy prompts** — redirects screenshots to
  `~/Pictures/Screenshots`, a folder macOS doesn't guard behind TCC

## Uninstall

Quit SnipBB from its menu, then drag `/Applications/SnipBB.app` to the Trash.
To also remove it from your login items: SnipBB's menu → uncheck
"פתיחה אוטומטית בהתחברות למק" before deleting it.

Your config/log stay at `~/.config/snipbb/` if you want to remove those too.

## Troubleshooting

- **Nothing happens after a screenshot.** Click the SnipBB menu → יומן פעילות
  to see the log. Common causes: no API key configured (מפתח API…), or the
  screenshot saved somewhere other than the watched folder — check with
  `defaults read com.apple.screencapture location` (should be
  `~/Pictures/Screenshots`).
- **Icon shows ❗️** No API key configured yet — click the menu → מפתח API…
- **Icon shows ⚠️** The last upload failed (check יומן פעילות for the error,
  usually a network issue or an invalid key).
- **Notifications don't appear.** The clipboard still updates even if macOS
  notification permission isn't granted.

## How it works (short version)

1. macOS writes new screenshots to `~/Pictures/Screenshots` as `.png` files.
2. SnipBB polls that folder every 0.5s in the background (negligible CPU).
3. When a new `.png` appears, it:
   - Waits for the file size to stabilise
   - Confirms it's actually a screenshot (via the `kMDItemIsScreenCapture`
     xattr or a multi-locale filename pattern)
   - Base64-encodes and POSTs it to `https://api.imgbb.com/1/upload`
   - Copies `data.url` from the response to the clipboard
   - Fires a native notification

---

## For developers: building the .app/.dmg yourself

The shipped `SnipBB.dmg` is built from `app/main.py` (a
[rumps](https://github.com/jaredks/rumps) menu-bar app) and `app/core.py`
(the upload/watcher logic, plain stdlib) via
[py2app](https://py2app.readthedocs.io/).

```bash
cd app
python3 -m venv ../.build-venv && source ../.build-venv/bin/activate
pip install rumps py2app pyobjc-framework-Cocoa pyobjc-framework-ServiceManagement Pillow python-bidi
python3 make_icon.py            # regenerates Resources/icon.icns
python3 make_dmg_background.py  # regenerates Resources/dmg_background.png
./build_dmg.sh                  # builds SnipBB.app then wraps it into dist/SnipBB.dmg
```

Config lives at `~/.config/snipbb/config.json` (shared format with the
legacy CLI below), so upgrading in place keeps your API key and settings.

### Legacy CLI install (advanced / headless use)

An older, Terminal-based install (`install.sh` / `snipbb.py`) is still in
this repo for anyone who prefers a LaunchAgent + CLI over a menu-bar app —
see the script headers for usage. It is superseded by the app above and not
the recommended path anymore.

## License

MIT
