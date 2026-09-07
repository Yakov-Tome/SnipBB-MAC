"""
SnipBB core — config, imgbb upload, and the screenshot watcher.

Pure standard library. Shared by the menu-bar app (main.py). Config lives at
~/.config/snipbb/config.json so it's compatible with the older CLI version.
"""

import base64
import json
import os
import re
import subprocess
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
IMGBB_KEY_PAGE = "https://api.imgbb.com/"

DEFAULT_CONFIG = {
    "api_key": "",
    "screenshot_dir": None,          # null = auto-detect from macOS setting
    "delete_after_upload": False,
    "notifications": True,
    "url_field": "url",              # "url" or "display_url"
    "expiration_seconds": 0,         # 0 = never; 60..15552000 otherwise
    "poll_interval": 0.5,
    "paused": False,
    "start_at_login": True,
}


# ---------- config -----------------------------------------------------

_config_lock = threading.Lock()


def load_config():
    with _config_lock:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        if not CONFIG_FILE.exists():
            _save_config_locked(DEFAULT_CONFIG)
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


def _save_config_locked(cfg):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def save_config(cfg):
    with _config_lock:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        _save_config_locked(cfg)


def update_config(**kwargs):
    cfg = load_config()
    cfg.update(kwargs)
    save_config(cfg)
    return cfg


# ---------- logging ------------------------------------------------------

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


# ---------- macOS integration --------------------------------------------

def macos_screenshot_dir():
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


def redirect_screenshots_to_safe_folder():
    """Point macOS screenshots at ~/Pictures/Screenshots, which is not
    TCC-protected, so the background app can watch it without a Privacy
    prompt. Called once on first launch."""
    target = Path.home() / "Pictures" / "Screenshots"
    target.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(
            ["defaults", "write", "com.apple.screencapture", "location", str(target)],
            capture_output=True, timeout=5,
        )
        subprocess.run(["killall", "SystemUIServer"], capture_output=True, timeout=5)
    except Exception as e:
        log(f"Could not redirect screenshot folder: {e}")
    return str(target)


def is_screenshot_xattr(path):
    try:
        r = subprocess.run(
            ["xattr", "-p", "com.apple.metadata:kMDItemIsScreenCapture", path],
            capture_output=True, text=True, timeout=2,
        )
        return r.returncode == 0
    except Exception:
        return False


_SCREENSHOT_NAME_RE = re.compile(
    r"^("
    r"Screen Shot |"
    r"Screenshot |"
    r"צילום מסך |"
    r"Captura de pantalla |"
    r"Capture d.{1,2}cran |"
    r"Bildschirmfoto |"
    r"Schermafbeelding |"
    r"Cattura Schermata |"
    r"スクリーンショット|"
    r"屏幕快照 |"
    r"스크린샷"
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


def set_start_at_login(app_path, enabled):
    """Register/unregister this .app as a macOS login item via System
    Events — no Terminal, no extra permission prompt beyond the normal
    Automation consent macOS shows the first time."""
    verb_script = (
        f'tell application "System Events" to make login item at end '
        f'with properties {{path:"{app_path}", hidden:false, name:"SnipBB"}}'
        if enabled else
        f'tell application "System Events" to delete login item "SnipBB"'
    )
    try:
        subprocess.run(["osascript", "-e", verb_script], timeout=5,
                        capture_output=True)
    except Exception as e:
        log(f"start_at_login toggle failed: {e}")


# ---------- upload --------------------------------------------------------

def wait_until_stable(path, timeout=15.0, interval=0.15):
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
                  "User-Agent": "snipbb/2.0 (macOS)"},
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

# Callback hook the app registers to react to state changes (upload started/
# succeeded/failed) e.g. to update the menu bar icon.
on_event = None  # set by main.py: on_event(kind, **kwargs)


def _emit(kind, **kwargs):
    if on_event is not None:
        try:
            on_event(kind, **kwargs)
        except Exception:
            pass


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
            notify("SnipBB", "לא הוגדר מפתח API", "לחצו על סמל SnipBB ← מפתח API")
        _emit("no_key")
        return

    log(f"Uploading: {path}")
    _emit("uploading", path=path)
    if cfg.get("notifications"):
        notify("SnipBB", "מעלה צילום מסך…", os.path.basename(path))

    try:
        data = upload_to_imgbb(
            path, api_key,
            expiration_seconds=int(cfg.get("expiration_seconds") or 0),
        )
    except Exception as e:
        log(f"Upload failed: {e}")
        if cfg.get("notifications"):
            notify("SnipBB", "ההעלאה נכשלה", str(e)[:120])
        _emit("error", error=str(e))
        return

    url_field = cfg.get("url_field") or "url"
    url = data.get(url_field) or data.get("url")
    if not url:
        log(f"Upload succeeded but no URL in response: {data}")
        _emit("error", error="no url in response")
        return

    copy_to_clipboard(url)
    try:
        STATE_FILE.write_text(url, encoding="utf-8")
    except Exception:
        pass

    log(f"Done. URL on clipboard: {url}")
    if cfg.get("notifications"):
        notify("SnipBB", "הקישור הועתק ללוח", url)
    _emit("done", url=url)

    if cfg.get("delete_after_upload"):
        try:
            os.remove(path)
            log(f"Deleted local file: {path}")
        except Exception as e:
            log(f"Could not delete {path}: {e}")


def get_last_url():
    if STATE_FILE.exists():
        try:
            return STATE_FILE.read_text(encoding="utf-8").strip()
        except Exception:
            return None
    return None


# ---------- watcher --------------------------------------------------------

def _safe_listdir(path):
    try:
        return set(os.listdir(path)), None
    except (PermissionError, FileNotFoundError) as e:
        return None, e


_permission_warning_shown = False


def _warn_tcc_once(path):
    global _permission_warning_shown
    if _permission_warning_shown:
        return
    _permission_warning_shown = True
    msg = f"macOS blocked access to {path}."
    log("TCC PERMISSION DENIED: " + msg)
    notify("SnipBB זקוקה להרשאה",
           "אשרו גישה לתיקיית הצילומים בהעדפות המערכת",
           "פרטיות ואבטחה ← קבצים ותיקיות")
    _emit("permission_denied", path=path)


class Watcher:
    """Runs the polling loop on a background thread. `pause()`/`resume()`
    can be toggled live from the menu bar without restarting the app."""

    def __init__(self):
        self._stop = threading.Event()
        self._paused = threading.Event()
        cfg = load_config()
        if cfg.get("paused"):
            self._paused.set()
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def pause(self):
        self._paused.set()
        update_config(paused=True)

    def resume(self):
        self._paused.clear()
        update_config(paused=False)

    @property
    def paused(self):
        return self._paused.is_set()

    def _loop(self):
        cfg = load_config()
        watch_dir = cfg.get("screenshot_dir") or macos_screenshot_dir()
        interval = float(cfg.get("poll_interval") or 0.5)

        log(f"snipbb watching: {watch_dir} (every {interval}s)")
        _emit("watching", path=watch_dir)

        seen, err = _safe_listdir(watch_dir)
        if err is not None:
            if isinstance(err, PermissionError):
                _warn_tcc_once(watch_dir)
            seen = set()

        last_dir_check = time.time()

        while not self._stop.is_set():
            try:
                if self._paused.is_set():
                    time.sleep(interval)
                    continue

                if time.time() - last_dir_check > 10:
                    last_dir_check = time.time()
                    cfg = load_config()
                    new_dir = cfg.get("screenshot_dir") or macos_screenshot_dir()
                    if new_dir != watch_dir:
                        log(f"Screenshot directory changed: {watch_dir} -> {new_dir}")
                        watch_dir = new_dir
                        _emit("watching", path=watch_dir)
                        seen, err = _safe_listdir(watch_dir)
                        if err is not None:
                            seen = set()
                        continue

                current, err = _safe_listdir(watch_dir)
                if err is not None:
                    if isinstance(err, PermissionError):
                        _warn_tcc_once(watch_dir)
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

            except Exception as e:
                log(f"Watcher error: {e}")
                time.sleep(2)

            time.sleep(interval)
