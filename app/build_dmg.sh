#!/usr/bin/env bash
# Dev-only packaging script: builds SnipBB.app (via py2app) and wraps it in a
# nice drag-to-Applications SnipBB.dmg. Run from the app/ directory inside
# the build venv. Not part of the end-user install — the end user only
# double-clicks the resulting SnipBB.dmg.
set -euo pipefail
cd "$(dirname "$0")"

APP_NAME="SnipBB"
VOL_NAME="SnipBB"
DIST_DIR="dist"
STAGING="dmg_staging"
DMG_RW="${APP_NAME}-rw.dmg"
DMG_FINAL="${DIST_DIR}/${APP_NAME}.dmg"

echo "==> Building ${APP_NAME}.app with py2app"
rm -rf build "${DIST_DIR}"
python3 setup.py py2app >/dev/null

if [ ! -d "${DIST_DIR}/${APP_NAME}.app" ]; then
  echo "py2app build failed: ${DIST_DIR}/${APP_NAME}.app not found" >&2
  exit 1
fi

echo "==> Staging DMG contents"
rm -rf "${STAGING}" "${DMG_RW}"
mkdir -p "${STAGING}/.background"
cp -R "${DIST_DIR}/${APP_NAME}.app" "${STAGING}/"
cp "Resources/dmg_background.png" "${STAGING}/.background/background.png"
ln -s /Applications "${STAGING}/Applications"

# Size the RW image generously; hdiutil convert at the end shrinks it back down.
SIZE_MB=$(( $(du -sm "${STAGING}" | cut -f1) + 60 ))

echo "==> Creating writable DMG (${SIZE_MB}MB)"
hdiutil create -volname "${VOL_NAME}" -srcfolder "${STAGING}" -ov \
  -fs HFS+ -format UDRW -size "${SIZE_MB}m" "${DMG_RW}" >/dev/null

echo "==> Mounting and arranging Finder window"
MOUNT_DIR="/Volumes/${VOL_NAME}"
if [ -d "${MOUNT_DIR}" ]; then
  hdiutil detach "${MOUNT_DIR}" -quiet -force || true
  sleep 1
fi
hdiutil attach "${DMG_RW}" -readwrite -noverify -noautoopen >/dev/null

osascript <<APPLESCRIPT
tell application "Finder"
  tell disk "${VOL_NAME}"
    open
    set current view of container window to icon view
    set toolbar visible of container window to false
    set statusbar visible of container window to false
    set the bounds of container window to {400, 200, 1060, 620}
    set viewOptions to the icon view options of container window
    set arrangement of viewOptions to not arranged
    set icon size of viewOptions to 128
    set background picture of viewOptions to file ".background:background.png"
    set position of item "${APP_NAME}.app" of container window to {165, 260}
    set position of item "Applications" of container window to {495, 260}
    close
    open
    update without registering applications
    delay 1
  end tell
end tell
APPLESCRIPT

sync
hdiutil detach "${MOUNT_DIR}" -quiet
sleep 1

echo "==> Compressing to final read-only DMG"
mkdir -p "${DIST_DIR}"
rm -f "${DMG_FINAL}"
hdiutil convert "${DMG_RW}" -format UDZO -imagekey zlib-level=9 -ov -o "${DMG_FINAL}" >/dev/null

rm -rf "${STAGING}" "${DMG_RW}"
echo "==> Done: ${DMG_FINAL}"
du -h "${DMG_FINAL}"
