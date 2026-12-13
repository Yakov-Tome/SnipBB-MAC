"""
SnipBB — menu bar app entry point.

Takes a screenshot -> uploads to imgbb.com (or another host, with automatic
fallback) -> copies the link to the
clipboard -> shows a notification. No Terminal, no commands.
"""

import os
import subprocess
import sys

import rumps
from AppKit import NSBundle

import core

ICON_IDLE = "📸"
ICON_PAUSED = "⏸"
ICON_UPLOADING = "⬆️"
ICON_NO_KEY = "❗️"
ICON_ERROR = "⚠️"

EXPIRATION_OPTIONS = [
    ("לעולם לא", 0),
    ("יום אחד", 86400),
    ("שבוע", 604800),
    ("חודש", 2592000),
]

URL_FIELD_OPTIONS = [
    ("קישור ישיר לתמונה", "url"),
    ("עמוד צפייה (ולא קובץ התמונה)", "display_url"),
]

PROVIDER_MENU = "שירות העלאה"


def app_bundle_path():
    bundle = NSBundle.mainBundle()
    path = bundle.bundlePath() if bundle else None
    if path and path.endswith(".app"):
        return path
    return None


class SnipBBApp(rumps.App):
    def __init__(self):
        super().__init__(ICON_IDLE, quit_button=None)
        self.watcher = core.Watcher()
        core.on_event = self.on_event

        self._build_menu()
        self._refresh_icon()

        cfg = core.load_config()
        if not (cfg.get("api_key") or "").strip():
            rumps.Timer(self._first_run_onboarding_tick, 0.4).start()

    # ---------------------------------------------------------------
    # menu construction
    # ---------------------------------------------------------------

    def _build_menu(self):
        cfg = core.load_config()

        self.pause_item = rumps.MenuItem("השהה העלאות", callback=self.toggle_pause)
        self.key_item = rumps.MenuItem("מפתח API…", callback=self.set_api_key)
        self.get_key_item = rumps.MenuItem(
            "קבל מפתח API בחינם מ-imgbb", callback=self.open_key_page)

        self.delete_item = rumps.MenuItem(
            "מחק צילום מקומי לאחר העלאה", callback=self.toggle_delete)
        self.delete_item.state = bool(cfg.get("delete_after_upload"))

        self.notif_item = rumps.MenuItem(
            "הצג התראות", callback=self.toggle_notifications)
        self.notif_item.state = bool(cfg.get("notifications"))

        url_submenu = []
        for label, value in URL_FIELD_OPTIONS:
            item = rumps.MenuItem(label, callback=self.set_url_field)
            item.state = (cfg.get("url_field", "url") == value)
            url_submenu.append(item)

        provider_submenu = []
        for pid, info in core.PROVIDERS.items():
            item = rumps.MenuItem(info["label"], callback=self.set_provider)
            item.state = (cfg.get("provider", "imgbb") == pid)
            provider_submenu.append(item)
        provider_submenu.append(None)
        self.fallback_item = rumps.MenuItem(
            "אם נכשל — נסה שירותים אחרים", callback=self.toggle_fallback)
        self.fallback_item.state = bool(cfg.get("fallback", True))
        provider_submenu.append(self.fallback_item)
        provider_submenu.append(rumps.MenuItem(
            "Client ID של Imgur…", callback=self.set_imgur_client_id))

        exp_submenu = []
        for label, value in EXPIRATION_OPTIONS:
            item = rumps.MenuItem(label, callback=self.set_expiration)
            item.state = (int(cfg.get("expiration_seconds") or 0) == value)
            exp_submenu.append(item)

        self.login_item = rumps.MenuItem(
            "פתיחה אוטומטית בהתחברות למק", callback=self.toggle_start_at_login)
        self.login_item.state = bool(cfg.get("start_at_login", True))

        self.menu = [
            self.pause_item,
            None,
            (PROVIDER_MENU, provider_submenu),
            self.key_item,
            self.get_key_item,
            self.delete_item,
            self.notif_item,
            ("סוג קישור", url_submenu),
            ("תוקף הקישור (imgbb)", exp_submenu),
            None,
            rumps.MenuItem("פתח תיקיית צילומי מסך", callback=self.open_folder),
            rumps.MenuItem("העתק שוב את הקישור האחרון", callback=self.copy_last_url),
            rumps.MenuItem("יומן פעילות", callback=self.open_log),
            None,
            self.login_item,
            rumps.MenuItem("על אודות SnipBB", callback=self.show_about),
            None,
            rumps.MenuItem("צא מ-SnipBB", callback=self.quit_app),
        ]

        self._update_pause_label()

    def _update_pause_label(self):
        self.pause_item.title = "המשך העלאות" if self.watcher.paused else "השהה העלאות"

    # ---------------------------------------------------------------
    # onboarding
    # ---------------------------------------------------------------

    def _first_run_onboarding_tick(self, timer):
        timer.stop()
        self.redirect_screenshots_if_needed()
        choice = rumps.alert(
            title="ברוכים הבאים ל-SnipBB! 👋",
            message=(
                "SnipBB מעלה אוטומטית כל צילום מסך שתעשו (⌘⇧4) ל-imgbb.com "
                "ומעתיק את הקישור ללוח ההעתקה — בלי שום פעולה נוספת.\n\n"
                "כדי להתחיל צריך מפתח API חינמי מ-imgbb.\n"
                "יש לכם כבר מפתח? אפשר להזין אותו עכשיו."
            ),
            ok="קבל מפתח API בחינם",
            cancel="יש לי כבר מפתח",
        )
        if choice == 1:
            subprocess.run(["open", core.IMGBB_KEY_PAGE])
        self.set_api_key(None)

    def redirect_screenshots_if_needed(self):
        cfg = core.load_config()
        if cfg.get("screenshot_dir"):
            return
        safe_dir = core.redirect_screenshots_to_safe_folder()
        core.update_config(screenshot_dir=safe_dir)

    # ---------------------------------------------------------------
    # actions
    # ---------------------------------------------------------------

    def toggle_pause(self, sender):
        if self.watcher.paused:
            self.watcher.resume()
        else:
            self.watcher.pause()
        self._update_pause_label()
        self._refresh_icon()

    def open_key_page(self, sender):
        subprocess.run(["open", core.IMGBB_KEY_PAGE])

    def set_api_key(self, sender):
        cfg = core.load_config()
        window = rumps.Window(
            title="מפתח API של imgbb",
            message=(
                "הדביקו כאן את מפתח ה-API שלכם מ-imgbb.com.\n"
                "אין לכם מפתח? השתמשו באפשרות \"קבל מפתח API בחינם\" בתפריט."
            ),
            default_text=cfg.get("api_key", "") or "",
            ok="שמור",
            cancel="ביטול",
            dimensions=(300, 24),
        )
        response = window.run()

        if response.clicked == 1:  # שמור
            key = response.text.strip()
            core.update_config(api_key=key)
            if key:
                core.notify("SnipBB", "מפתח ה-API נשמר בהצלחה ✓")
            self._refresh_icon()

    def toggle_delete(self, sender):
        new_state = not sender.state
        sender.state = new_state
        core.update_config(delete_after_upload=new_state)

    def toggle_notifications(self, sender):
        new_state = not sender.state
        sender.state = new_state
        core.update_config(notifications=new_state)

    def set_url_field(self, sender):
        for label, value in URL_FIELD_OPTIONS:
            item = self.menu["סוג קישור"][label]
            item.state = (item is sender)
            if item is sender:
                core.update_config(url_field=value)

    def set_expiration(self, sender):
        for label, value in EXPIRATION_OPTIONS:
            item = self.menu["תוקף הקישור (imgbb)"][label]
            item.state = (item is sender)
            if item is sender:
                core.update_config(expiration_seconds=value)

    def set_provider(self, sender):
        for pid, info in core.PROVIDERS.items():
            item = self.menu[PROVIDER_MENU][info["label"]]
            item.state = (item is sender)
            if item is sender:
                core.update_config(provider=pid)
                cfg = core.load_config()
                if pid == "imgbb" and not (cfg.get("api_key") or "").strip():
                    self.set_api_key(None)
                elif pid == "imgur" and not (cfg.get("imgur_client_id") or "").strip():
                    self.set_imgur_client_id(None)
        self._refresh_icon()

    def toggle_fallback(self, sender):
        new_state = not sender.state
        sender.state = new_state
        core.update_config(fallback=new_state)
        self._refresh_icon()

    def set_imgur_client_id(self, sender):
        cfg = core.load_config()
        window = rumps.Window(
            title="Client ID של Imgur",
            message=(
                "כדי להעלות ל-Imgur צריך Client ID חינמי.\n"
                "רשמו אפליקציה ב-api.imgur.com (בחרו \"Anonymous usage\") "
                "והדביקו כאן את ה-Client ID."
            ),
            default_text=cfg.get("imgur_client_id", "") or "",
            ok="שמור",
            cancel="ביטול",
            dimensions=(300, 24),
        )
        if not cfg.get("imgur_client_id"):
            subprocess.run(["open", core.IMGUR_REGISTER_PAGE])
        response = window.run()
        if response.clicked == 1:
            core.update_config(imgur_client_id=response.text.strip())
            self._refresh_icon()

    def toggle_start_at_login(self, sender):
        new_state = not sender.state
        sender.state = new_state
        core.update_config(start_at_login=new_state)
        bundle_path = app_bundle_path()
        if bundle_path:
            core.set_start_at_login(bundle_path, new_state)

    def open_folder(self, sender):
        cfg = core.load_config()
        d = cfg.get("screenshot_dir") or core.macos_screenshot_dir()
        subprocess.run(["open", d])

    def copy_last_url(self, sender):
        url = core.get_last_url()
        if url:
            core.copy_to_clipboard(url)
            core.notify("SnipBB", f"הקישור הועתק שוב: {url}")
        else:
            rumps.alert("עדיין אין קישור", "עוד לא הועלה אף צילום מסך.")

    def open_log(self, sender):
        core.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        if not core.LOG_FILE.exists():
            core.LOG_FILE.write_text("", encoding="utf-8")
        subprocess.run(["open", "-a", "Console", str(core.LOG_FILE)])

    def show_about(self, sender):
        rumps.alert(
            title="SnipBB",
            message=(
                "מעלה אוטומטית צילומי מסך ל-imgbb (או לשירות אחר שבחרתם, "
                "עם מעבר אוטומטי לשירות גיבוי אם יש תקלה) ומעתיק את הקישור ללוח.\n\n"
                "צלמו מסך (⌘⇧4) — הקישור כבר מחכה לכם בלוח ההעתקה.\n\n"
                "גרסה 2.1"
            ),
            ok="סגור",
        )

    def quit_app(self, sender):
        rumps.quit_application()

    # ---------------------------------------------------------------
    # state -> icon
    # ---------------------------------------------------------------

    def on_event(self, kind, **kwargs):
        if kind == "uploading":
            self.title = ICON_UPLOADING
        elif kind == "done":
            self._refresh_icon()
        elif kind == "no_key":
            self.title = ICON_NO_KEY
        elif kind == "error":
            self.title = ICON_ERROR
            rumps.Timer(lambda t: (t.stop(), self._refresh_icon()), 4).start()
        elif kind == "permission_denied":
            self.title = ICON_ERROR

    def _refresh_icon(self):
        if self.watcher.paused:
            self.title = ICON_PAUSED
            return
        cfg = core.load_config()
        if not core.provider_order(cfg):
            self.title = ICON_NO_KEY
            return
        self.title = ICON_IDLE


def main():
    rumps.debug_mode(False)
    app = SnipBBApp()
    app.watcher.start()

    cfg = core.load_config()
    if cfg.get("start_at_login", True):
        bundle_path = app_bundle_path()
        if bundle_path:
            core.set_start_at_login(bundle_path, True)

    app.run()


if __name__ == "__main__":
    main()
