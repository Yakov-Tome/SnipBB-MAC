"""
SnipBB core — config, image-host uploads (imgbb + fallbacks), and the screenshot watcher.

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
import uuid
from pathlib import Path
from urllib import parse, request, error

APP_NAME = "snipbb"
CONFIG_DIR = Path.home() / ".config" / APP_NAME
CONFIG_FILE = CONFIG_DIR / "config.json"
LOG_FILE = CONFIG_DIR / "snipbb.log"
STATE_FILE = CONFIG_DIR / "last_url.txt"

IMGBB_ENDPOINT = "https://api.imgbb.com/1/upload"
IMGBB_KEY_PAGE = "https://api.imgbb.com/"

# freeimage.host runs Chevereto; this is the public API key it publishes for
# anonymous uploads (https://freeimage.host/page/api).
FREEIMAGE_ENDPOINT = "https://freeimage.host/api/1/upload"
FREEIMAGE_PUBLIC_KEY = "6d207e02198a847aa98d0a2a901485a5"

IMGUR_ENDPOINT = "https://api.imgur.com/3/image"
IMGUR_REGISTER_PAGE = "https://api.imgur.com/oauth2/addclient"

CATBOX_ENDPOINT = "https://catbox.moe/user/api.php"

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
    "provider": "imgbb",             # key of PROVIDERS
    "fallback": True,                # try other providers if the main one fails
    "imgur_client_id": "",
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


USER_AGENT = "snipbb/2.1 (macOS)"


def _http_post(url, data, content_type, extra_headers=None, timeout=120):
    headers = {"Content-Type": content_type, "User-Agent": USER_AGENT}
    headers.update(extra_headers or {})
    req = request.Request(url, data=data, method="POST", headers=headers)
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace") if e.fp else str(e)
        raise RuntimeError(f"HTTP {e.code}: {body[:300]}")
    except error.URLError as e:
        raise RuntimeError(f"Network error: {e.reason}")


def _post_form(url, form, **kwargs):
    data = parse.urlencode(form).encode("utf-8")
    return _http_post(url, data, "application/x-www-form-urlencoded", **kwargs)


def _post_multipart(url, fields, file_field, file_path, **kwargs):
    boundary = "----snipbb" + uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; "
            f"name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8"))
    filename = Path(file_path).name.encode("ascii", "ignore").decode() or "screenshot.png"
    with open(file_path, "rb") as f:
        file_bytes = f.read()
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"{file_field}\"; "
        f"filename=\"{filename}\"\r\nContent-Type: image/png\r\n\r\n".encode("utf-8")
        + file_bytes + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return _http_post(url, b"".join(parts),
                      f"multipart/form-data; boundary={boundary}", **kwargs)


def _parse_json(body, provider):
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        raise RuntimeError(f"{provider}: non-JSON response: {body[:300]}")


def _read_b64(image_path):
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("ascii")


def upload_to_imgbb(image_path, api_key, expiration_seconds=0, timeout=120):
    form = {
        "key": api_key,
        "image": _read_b64(image_path),
        "name": Path(image_path).stem,
    }
    if expiration_seconds and 60 <= int(expiration_seconds) <= 15552000:
        form["expiration"] = str(int(expiration_seconds))

    payload = _parse_json(_post_form(IMGBB_ENDPOINT, form, timeout=timeout), "imgbb")
    if not payload.get("success"):
        msg = payload.get("error", {}).get("message") or str(payload)[:300]
        raise RuntimeError(f"imgbb error: {msg}")

    return payload["data"]


# Each provider: upload(path, cfg) -> URL string. `is_configured(cfg)` tells
# whether the provider can be used at all (e.g. has its key). Providers with
# no key requirement are always available, so they make good fallbacks.

def _upload_imgbb(path, cfg):
    data = upload_to_imgbb(
        path, (cfg.get("api_key") or "").strip(),
        expiration_seconds=int(cfg.get("expiration_seconds") or 0),
    )
    url_field = cfg.get("url_field") or "url"
    return data.get(url_field) or data.get("url")


def _upload_freeimage(path, cfg):
    form = {
        "key": FREEIMAGE_PUBLIC_KEY,
        "action": "upload",
        "format": "json",
        "source": _read_b64(path),
    }
    payload = _parse_json(_post_form(FREEIMAGE_ENDPOINT, form), "freeimage.host")
    if payload.get("status_code") != 200 or "image" not in payload:
        msg = (payload.get("error") or {}).get("message") or str(payload)[:300]
        raise RuntimeError(f"freeimage.host error: {msg}")
    image = payload["image"]
    if cfg.get("url_field") == "display_url":
        return image.get("url_viewer") or image.get("url")
    return image.get("url")


def _upload_imgur(path, cfg):
    client_id = (cfg.get("imgur_client_id") or "").strip()
    body = _post_form(
        IMGUR_ENDPOINT,
        {"image": _read_b64(path), "type": "base64", "name": Path(path).name},
        extra_headers={"Authorization": f"Client-ID {client_id}"},
    )
    payload = _parse_json(body, "Imgur")
    if not payload.get("success"):
        raise RuntimeError(f"Imgur error: {str(payload.get('data'))[:300]}")
    link = payload["data"].get("link")
    if cfg.get("url_field") == "display_url" and payload["data"].get("id"):
        return f"https://imgur.com/{payload['data']['id']}"
    return link


def _upload_catbox(path, cfg):
    body = _post_multipart(CATBOX_ENDPOINT, {"reqtype": "fileupload"},
                           "fileToUpload", path, timeout=60).strip()
    if not body.startswith("https://"):
        raise RuntimeError(f"catbox.moe error: {body[:300]}")
    return body


PROVIDERS = {
    "imgbb": {
        "label": "imgbb.com",
        "upload": _upload_imgbb,
        "is_configured": lambda cfg: bool((cfg.get("api_key") or "").strip()),
    },
    "freeimage": {
        "label": "freeimage.host (ללא מפתח)",
        "upload": _upload_freeimage,
        "is_configured": lambda cfg: True,
    },
    "imgur": {
        "label": "Imgur",
        "upload": _upload_imgur,
        "is_configured": lambda cfg: bool((cfg.get("imgur_client_id") or "").strip()),
    },
    "catbox": {
        "label": "catbox.moe (ללא מפתח)",
        "upload": _upload_catbox,
        "is_configured": lambda cfg: True,
    },
}


def provider_order(cfg):
    """Selected provider first, then (if fallback is on) every other
    configured provider in PROVIDERS order."""
    primary = cfg.get("provider") or "imgbb"
    if primary not in PROVIDERS:
        primary = "imgbb"
    order = [primary]
    if cfg.get("fallback", True):
        order += [p for p in PROVIDERS if p != primary]
    return [p for p in order if PROVIDERS[p]["is_configured"](cfg)]


def upload_with_fallback(path, cfg):
    """Try each provider in turn. Returns (url, provider_id); raises
    RuntimeError with every provider's error if all of them fail."""
    errors = []
    for pid in provider_order(cfg):
        try:
            url = PROVIDERS[pid]["upload"](path, cfg)
            if not url:
                raise RuntimeError("no url in response")
            return url, pid
        except Exception as e:
            log(f"Upload via {pid} failed: {e}")
            errors.append(f"{pid}: {e}")
    raise RuntimeError(" | ".join(errors) or "no upload provider configured")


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
    if not provider_order(cfg):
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
        url, provider = upload_with_fallback(path, cfg)
    except Exception as e:
        log(f"Upload failed: {e}")
        if cfg.get("notifications"):
            notify("SnipBB", "ההעלאה נכשלה", str(e)[:120])
        _emit("error", error=str(e))
        return

    copy_to_clipboard(url)
    try:
        STATE_FILE.write_text(url, encoding="utf-8")
    except Exception:
        pass

    log(f"Done ({provider}). URL on clipboard: {url}")
    if cfg.get("notifications"):
        title = "הקישור הועתק ללוח"
        if provider != (cfg.get("provider") or "imgbb"):
            title += f" (הועלה ל-{PROVIDERS[provider]['label']})"
        notify("SnipBB", title, url)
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
