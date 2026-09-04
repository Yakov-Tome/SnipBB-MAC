#!/usr/bin/env python3
"""
snipbb — auto-upload macOS screenshots to imgbb.com, copy the direct URL to
the clipboard, and show a notification.

Runs as a background LaunchAgent. Zero third-party dependencies — uses only
the Python 3 standard library that ships with macOS.
"""

import base64
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib import parse, request, error

APP_NAME = "snipbb"
CONFIG_DIR = Path.home() / ".config" / APP_NAME
CONFIG_FILE = CONFIG_DIR / "config.json"
LOG_FILE = CONFIG_DIR / "snipbb.log"
STATE_FILE = CONFIG_DIR / "last_url.txt"

IMGBB_ENDPOINT = "https://api.imgbb.com/1/upload"

DEFAULT_CONFIG = {
    # Set your imgbb API key via `snipbb set-key <KEY>` or by editing
    # ~/.config/snipbb/config.json. Get a free key at https://api.imgbb.com/
    "api_key": "",
    "screenshot_dir": None,          # null = auto-detect from macOS setting
    "delete_after_upload": False,    # true = remove the local .png after upload
    "notifications": True,
    "url_field": "url",              # "url" = direct link, "display_url" = viewer page image
    "expiration_seconds": 0,         # 0 = never expire; 60..15552000 otherwise
    "poll_interval": 0.5,
}


# ---------- config ---------------------------------------------------------

def load_config():
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_FILE.exists():
        save_config(DEFAULT_CONFIG)
        return dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception as e:
        log(f"Config parse failed ({e}); using defaults.")
        return dict(DEFAULT_CONFIG)
    for k, v in DEFAULT_CONFIG.items():
        cfg.setdefault(k, v)
    return cfg


def save_config(cfg):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


# ---------- logging --------------------------------------------------------

def log(msg):
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


# ---------- macOS integration ---------------------------------------------

def macos_screenshot_dir():
    """Read the user's configured screenshot location, fallback to ~/Desktop."""
    try:
        r = subprocess.run(
            ["defaults", "read", "com.apple.screencapture", "location"],
            capture_output=True, text=True, timeout=5,
        )
        if r.returncode == 0:
            p = os.path.expanduser(r.stdout.strip())
            if p and os.path.isdir(p):
                return p
    except Exception:
        pass
    return str(Path.home() / "Desktop")


def is_screenshot_xattr(path):
    """True if the file carries the macOS screenshot metadata attribute."""
    try:
        r = subprocess.run(
            ["xattr", "-p", "com.apple.metadata:kMDItemIsScreenCapture", path],
            capture_output=True, text=True, timeout=2,
        )
        return r.returncode == 0
    except Exception:
        return False


# Multi-locale screenshot filename prefixes (fallback if xattr missing).
_SCREENSHOT_NAME_RE = re.compile(
    r"^("
    r"Screen Shot |"
    r"Screenshot |"
    r"צילום מסך |"   # Hebrew
    r"Captura de pantalla |"
    r"Capture d.{1,2}cran |"
    r"Bildschirmfoto |"
    r"Schermafbeelding |"
    r"Cattura Schermata |"
    r"スクリーンショット|"  # Japanese
    r"屏幕快照 |"                              # Chinese (simp)
    r"스크린샷"                                 # Korean
    r")",
    re.IGNORECASE,
)


def looks_like_screenshot(path):
    if is_screenshot_xattr(path):
        return True
    return bool(_SCREENSHOT_NAME_RE.match(os.path.basename(path)))


def copy_to_clipboard(text):
    p = subprocess.Popen(["pbcopy"], stdin=subprocess.PIPE)
    p.communicate(text.encode("utf-8"))
    return p.returncode == 0


def notify(title, message, subtitle=None):
    """Best-effort user notification via osascript. Silent if permission denied."""
    def esc(s):
        return str(s).replace("\\", "\\\\").replace('"', '\\"')
    parts = [f'display notification "{esc(message)}"',
             f'with title "{esc(title)}"']
    if subtitle:
        parts.append(f'subtitle "{esc(subtitle)}"')
    script = " ".join(parts)
    try:
        subprocess.run(["osascript", "-e", script], timeout=5,
                       capture_output=True)
    except Exception as e:
        log(f"notify failed: {e}")


# ---------- upload ---------------------------------------------------------

def wait_until_stable(path, timeout=15.0, interval=0.15):
    """Wait until the file size stops changing (screenshots write fast, but
    let's not race the OS)."""
    prev = -1
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            size = os.path.getsize(path)
        except OSError:
            time.sleep(interval)
            continue
        if size > 0 and size == prev:
            return True
        prev = size
        time.sleep(interval)
    return False


def upload_to_imgbb(image_path, api_key, expiration_seconds=0, timeout=120):
    with open(image_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")

    form = {
        "key": api_key,
        "image": b64,
        "name": Path(image_path).stem,
    }
    if expiration_seconds and 60 <= int(expiration_seconds) <= 15552000:
        form["expiration"] = str(int(expiration_seconds))

    data = parse.urlencode(form).encode("utf-8")
    req = request.Request(
        IMGBB_ENDPOINT,
        data=data,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded",
                 "User-Agent": "snipbb/1.0 (macOS)"},
    )
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
    except error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace") if e.fp else str(e)
        raise RuntimeError(f"HTTP {e.code}: {body[:300]}")
    except error.URLError as e:
        raise RuntimeError(f"Network error: {e.reason}")

    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        raise RuntimeError(f"Non-JSON response: {body[:300]}")

    if not payload.get("success"):
        msg = payload.get("error", {}).get("message") or str(payload)[:300]
        raise RuntimeError(f"imgbb error: {msg}")

    return payload["data"]


# ---------- pipeline -------------------------------------------------------

_processing_lock = threading.Lock()
_in_flight = set()


def handle_new_file(path):
    with _processing_lock:
        if path in _in_flight:
            return
        _in_flight.add(path)
    try:
        _handle_new_file_inner(path)
    finally:
        with _processing_lock:
            _in_flight.discard(path)


def _handle_new_file_inner(path):
    if not path.lower().endswith(".png"):
        return
    if not os.path.exists(path):
        return

    wait_until_stable(path)

    if not looks_like_screenshot(path):
        log(f"Ignoring non-screenshot png: {path}")
        return

    cfg = load_config()
    api_key = (cfg.get("api_key") or "").strip()
    if not api_key:
        log("No API key configured; skipping upload.")
        if cfg.get("notifications"):
            notify("SnipBB", "No imgbb API key configured",
                   "Run: snipbb set-key <YOUR_KEY>")
        return

    log(f"Uploading: {path}")
    if cfg.get("notifications"):
        notify("SnipBB", "Uploading screenshot…", os.path.basename(path))

    try:
        data = upload_to_imgbb(
            path, api_key,
            expiration_seconds=int(cfg.get("expiration_seconds") or 0),
        )
    except Exception as e:
        log(f"Upload failed: {e}")
        if cfg.get("notifications"):
            notify("SnipBB", "Upload failed", str(e)[:120])
        return

    url_field = cfg.get("url_field") or "url"
    url = data.get(url_field) or data.get("url")
    if not url:
        log(f"Upload succeeded but no URL in response: {data}")
        return

    copy_to_clipboard(url)
    try:
        STATE_FILE.write_text(url, encoding="utf-8")
    except Exception:
        pass

    log(f"Done. URL on clipboard: {url}")
    if cfg.get("notifications"):
        notify("SnipBB", "Link copied to clipboard", url)

    if cfg.get("delete_after_upload"):
        try:
            os.remove(path)
            log(f"Deleted local file: {path}")
        except Exception as e:
            log(f"Could not delete {path}: {e}")


# ---------- watcher --------------------------------------------------------

def _safe_listdir(path):
    """os.listdir with TCC-friendly handling. Returns (set, error_or_None)."""
    try:
        return set(os.listdir(path)), None
    except PermissionError as e:
        return None, e
    except FileNotFoundError as e:
        return None, e


_permission_warning_shown = False


def _warn_tcc_once(path):
    global _permission_warning_shown
    if _permission_warning_shown:
        return
    _permission_warning_shown = True
    msg = (f"macOS blocked access to {path}. "
           f"Open System Settings → Privacy & Security → "
           f"Files and Folders (or Full Disk Access) and enable access "
           f"for 'python3' / 'Python', then run: snipbb restart")
    log("TCC PERMISSION DENIED: " + msg)
    notify("SnipBB needs permission",
           "Grant Desktop / Full Disk access to Python, then run: snipbb restart",
           "Privacy & Security → Files and Folders")


def watch_loop():
    cfg = load_config()
    watch_dir = cfg.get("screenshot_dir") or macos_screenshot_dir()
    interval = float(cfg.get("poll_interval") or 0.5)

    log(f"snipbb watching: {watch_dir} (every {interval}s)")

    seen, err = _safe_listdir(watch_dir)
    if err is not None:
        if isinstance(err, PermissionError):
            _warn_tcc_once(watch_dir)
        seen = set()

    last_dir_check = time.time()

    while True:
        try:
            # Re-detect the screenshot directory every 10s in case the user
            # changed the macOS setting or the config file.
            if time.time() - last_dir_check > 10:
                last_dir_check = time.time()
                cfg = load_config()
                new_dir = cfg.get("screenshot_dir") or macos_screenshot_dir()
                if new_dir != watch_dir:
                    log(f"Screenshot directory changed: {watch_dir} → {new_dir}")
                    watch_dir = new_dir
                    seen, err = _safe_listdir(watch_dir)
                    if err is not None:
                        seen = set()
                    continue

            current, err = _safe_listdir(watch_dir)
            if err is not None:
                if isinstance(err, PermissionError):
                    _warn_tcc_once(watch_dir)
                # keep the daemon alive; the user may grant permission later
                time.sleep(5)
                continue

            new_files = current - seen
            seen = current

            for name in new_files:
                if not name.lower().endswith(".png"):
                    continue
                full = os.path.join(watch_dir, name)
                t = threading.Thread(target=handle_new_file,
                                     args=(full,), daemon=True)
                t.start()

        except KeyboardInterrupt:
            log("Interrupted, exiting.")
            return
        except Exception as e:
            log(f"Watcher error: {e}")
            time.sleep(2)

        time.sleep(interval)


# ---------- CLI subcommands ------------------------------------------------

def cmd_show_config(_args):
    cfg = load_config()
    print(f"# {CONFIG_FILE}")
    print(json.dumps(cfg, indent=2, ensure_ascii=False))


def cmd_set_key(args):
    if not args:
        print("Usage: snipbb set-key <API_KEY>", file=sys.stderr)
        sys.exit(2)
    cfg = load_config()
    cfg["api_key"] = args[0].strip()
    save_config(cfg)
    print(f"API key updated in {CONFIG_FILE}")
    print("Tip: run `snipbb restart` for the change to take effect immediately.")


def cmd_set(args):
    """Generic setter: snipbb set <key> <value>."""
    if len(args) < 2:
        print("Usage: snipbb set <key> <value>", file=sys.stderr)
        sys.exit(2)
    key, raw = args[0], args[1]
    if raw.lower() in ("true", "false"):
        val = raw.lower() == "true"
    elif raw.lstrip("-").isdigit():
        val = int(raw)
    elif raw.lower() in ("null", "none", ""):
        val = None
    else:
        val = raw
    cfg = load_config()
    cfg[key] = val
    save_config(cfg)
    print(f"{key} = {val!r}")


def cmd_edit(_args):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_FILE.exists():
        save_config(DEFAULT_CONFIG)
    subprocess.run(["open", "-e", str(CONFIG_FILE)])


def cmd_logs(_args):
    if not LOG_FILE.exists():
        print("(no log yet)")
        return
    subprocess.run(["tail", "-n", "80", "-f", str(LOG_FILE)])


def cmd_open_folder(_args):
    cfg = load_config()
    d = cfg.get("screenshot_dir") or macos_screenshot_dir()
    subprocess.run(["open", d])


def cmd_status(_args):
    label = "com.snipbb.daemon"
    r = subprocess.run(["launchctl", "list"], capture_output=True, text=True)
    running = any(label in line for line in r.stdout.splitlines())
    print(f"LaunchAgent {label}: {'RUNNING' if running else 'NOT RUNNING'}")
    print(f"Config file:   {CONFIG_FILE}")
    print(f"Log file:      {LOG_FILE}")
    print(f"Watch folder:  {load_config().get('screenshot_dir') or macos_screenshot_dir()}")
    if STATE_FILE.exists():
        print(f"Last URL:      {STATE_FILE.read_text().strip()}")


def cmd_restart(_args):
    plist = Path.home() / "Library/LaunchAgents/com.snipbb.daemon.plist"
    if not plist.exists():
        print("LaunchAgent plist not found. Run ./install.sh first.",
              file=sys.stderr)
        sys.exit(1)
    subprocess.run(["launchctl", "unload", str(plist)])
    time.sleep(0.5)
    subprocess.run(["launchctl", "load", str(plist)])
    print("snipbb restarted.")


def cmd_test_upload(args):
    """Upload the given file (or the newest PNG in the screenshot folder)
    right now, bypassing the watcher."""
    cfg = load_config()
    if args:
        path = os.path.abspath(os.path.expanduser(args[0]))
    else:
        d = cfg.get("screenshot_dir") or macos_screenshot_dir()
        pngs = sorted(
            (os.path.join(d, f) for f in os.listdir(d) if f.lower().endswith(".png")),
            key=lambda p: os.path.getmtime(p), reverse=True,
        )
        if not pngs:
            print(f"No .png in {d}", file=sys.stderr)
            sys.exit(1)
        path = pngs[0]

    print(f"Uploading {path} …")
    api_key = (cfg.get("api_key") or "").strip()
    if not api_key:
        print("No API key configured. Use: snipbb set-key <KEY>", file=sys.stderr)
        sys.exit(1)
    data = upload_to_imgbb(path, api_key,
                           expiration_seconds=int(cfg.get("expiration_seconds") or 0))
    url = data.get(cfg.get("url_field") or "url") or data["url"]
    copy_to_clipboard(url)
    print(f"OK — {url}")
    print("(URL copied to clipboard)")


def cmd_help(_args):
    print(__doc__.strip())
    print()
    print("Usage:")
    print("  snipbb                    Run the watcher in the foreground (LaunchAgent uses this)")
    print("  snipbb status             Show whether the daemon is running")
    print("  snipbb show-config        Print the current config")
    print("  snipbb set-key <KEY>      Change the imgbb API key")
    print("  snipbb set <key> <value>  Set any config field (delete_after_upload, url_field, …)")
    print("  snipbb edit               Open the config file in TextEdit")
    print("  snipbb open-folder        Open the screenshot folder in Finder")
    print("  snipbb logs               Tail the log file")
    print("  snipbb restart            Reload the background LaunchAgent")
    print("  snipbb test-upload [PATH] Force-upload a file (or the newest PNG)")


COMMANDS = {
    "status": cmd_status,
    "show-config": cmd_show_config,
    "set-key": cmd_set_key,
    "set": cmd_set,
    "edit": cmd_edit,
    "logs": cmd_logs,
    "open-folder": cmd_open_folder,
    "restart": cmd_restart,
    "test-upload": cmd_test_upload,
    "help": cmd_help,
    "--help": cmd_help,
    "-h": cmd_help,
}


def main(argv):
    if len(argv) > 1:
        cmd = argv[1]
        handler = COMMANDS.get(cmd)
        if handler:
            handler(argv[2:])
            return
        print(f"Unknown command: {cmd}\n", file=sys.stderr)
        cmd_help([])
        sys.exit(2)

    load_config()  # materialize default config on first run
    watch_loop()


if __name__ == "__main__":
    main(sys.argv)
