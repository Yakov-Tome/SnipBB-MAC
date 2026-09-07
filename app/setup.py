"""
py2app build script.

Usage (from the app/ directory, inside the build venv):
    python3 setup.py py2app
"""

from setuptools import setup

APP = ["main.py"]
DATA_FILES = []
OPTIONS = {
    "argv_emulation": False,
    "iconfile": "Resources/icon.icns",
    "plist": {
        "CFBundleName": "SnipBB",
        "CFBundleDisplayName": "SnipBB",
        "CFBundleIdentifier": "co.il.torgroup.snipbb",
        "CFBundleShortVersionString": "2.0.0",
        "CFBundleVersion": "2.0.0",
        "LSUIElement": True,  # menu-bar only app, no Dock icon, no app menu
        "NSHumanReadableCopyright": "MIT License",
        "NSAppleEventsUsageDescription": (
            "SnipBB uses this to add itself as a login item and to show "
            "notifications, so screenshots upload automatically."
        ),
    },
    "packages": [],
    "includes": ["core"],
}

setup(
    app=APP,
    name="SnipBB",
    data_files=DATA_FILES,
    options={"py2app": OPTIONS},
    setup_requires=["py2app"],
)
