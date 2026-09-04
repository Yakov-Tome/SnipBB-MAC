#!/bin/bash
#
# Install snipbb: copies snipbb.py into place, installs a `snipbb` CLI
# shortcut in ~/.local/bin, and registers a LaunchAgent that runs the
# watcher in the background and auto-starts on login.
#
set -euo pipefail

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
INSTALL_DIR="$HOME/.local/share/snipbb"
BIN_DIR="$HOME/.local/bin"
CONFIG_DIR="$HOME/.config/snipbb"
LAUNCH_AGENT_DIR="$HOME/Library/LaunchAgents"
LABEL="com.snipbb.daemon"
PLIST="$LAUNCH_AGENT_DIR/$LABEL.plist"

echo "==> Installing snipbb"

mkdir -p "$INSTALL_DIR" "$BIN_DIR" "$CONFIG_DIR" "$LAUNCH_AGENT_DIR"

# Copy the daemon script
cp "$SCRIPT_DIR/snipbb.py" "$INSTALL_DIR/snipbb.py"
chmod +x "$INSTALL_DIR/snipbb.py"

# CLI wrapper
cat > "$BIN_DIR/snipbb" <<EOF
#!/bin/bash
exec /usr/bin/env python3 "$INSTALL_DIR/snipbb.py" "\$@"
EOF
chmod +x "$BIN_DIR/snipbb"

# Materialize default config on first run
if [ ! -f "$CONFIG_DIR/config.json" ]; then
  /usr/bin/env python3 "$INSTALL_DIR/snipbb.py" show-config > /dev/null
fi

# Accept an API key from:
#   1) the first CLI argument to install.sh
#   2) the SNIPBB_API_KEY env var
#   3) an interactive prompt (only if a TTY is attached and no key is set)
CURRENT_KEY=$(/usr/bin/env python3 -c "import json,sys;print(json.load(open(sys.argv[1])).get('api_key',''))" "$CONFIG_DIR/config.json" 2>/dev/null || true)
NEW_KEY="${1:-${SNIPBB_API_KEY:-}}"
if [ -z "$NEW_KEY" ] && [ -z "$CURRENT_KEY" ] && [ -t 0 ]; then
  echo ""
  echo "Enter your imgbb API key (get one free at https://api.imgbb.com/):"
  read -r NEW_KEY
fi
if [ -n "$NEW_KEY" ]; then
  /usr/bin/env python3 "$INSTALL_DIR/snipbb.py" set-key "$NEW_KEY" >/dev/null
  echo "  ✓ API key saved to $CONFIG_DIR/config.json"
elif [ -z "$CURRENT_KEY" ]; then
  echo ""
  echo "⚠  No API key configured. Set one later with:  snipbb set-key <KEY>"
fi

# LaunchAgent plist
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>$LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>/usr/bin/env</string>
        <string>python3</string>
        <string>$INSTALL_DIR/snipbb.py</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>ThrottleInterval</key>
    <integer>10</integer>
    <key>StandardOutPath</key>
    <string>$CONFIG_DIR/stdout.log</string>
    <key>StandardErrorPath</key>
    <string>$CONFIG_DIR/stderr.log</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin:/opt/homebrew/bin</string>
    </dict>
</dict>
</plist>
EOF

# Move macOS's screenshot save location to a folder that is NOT TCC-protected,
# so the background daemon can read it without the user ever having to grant
# any Privacy permission. ~/Desktop, ~/Documents, ~/Downloads all require a
# permission grant for background processes — but ~/Pictures/Screenshots
# (and anything else outside those TCC-guarded folders) does not.
SCREEN_DIR="$HOME/Pictures/Screenshots"
mkdir -p "$SCREEN_DIR"

CURRENT_LOC=$(defaults read com.apple.screencapture location 2>/dev/null || true)
CURRENT_LOC=${CURRENT_LOC/#\~/$HOME}

if [ "$CURRENT_LOC" != "$SCREEN_DIR" ]; then
  echo ""
  echo "==> Redirecting macOS screenshots to $SCREEN_DIR"
  echo "    (was: ${CURRENT_LOC:-~/Desktop})"
  echo "    This lets the daemon run with zero Privacy prompts."
  defaults write com.apple.screencapture location "$SCREEN_DIR"
  # Both screencaptureui (which owns Cmd+Shift+4 on modern macOS) and
  # SystemUIServer cache the setting; relaunch both so the change takes
  # effect on the very next hotkey press.
  killall screencaptureui 2>/dev/null || true
  killall SystemUIServer 2>/dev/null || true
else
  echo "==> Screenshot folder already: $SCREEN_DIR"
fi

# Write it into the daemon's config too, so it never falls back to ~/Desktop
# even if the user later resets the macOS setting.
/usr/bin/env python3 "$INSTALL_DIR/snipbb.py" set screenshot_dir "$SCREEN_DIR" >/dev/null

# Sanity-check that Python can actually read the folder (no TCC block expected).
if ! /usr/bin/env python3 -c "import os,sys; os.listdir(sys.argv[1])" "$SCREEN_DIR" >/dev/null 2>&1; then
  echo "⚠  Unexpected: $SCREEN_DIR is unreadable. Aborting."
  exit 1
fi
echo "  ✓ $SCREEN_DIR is readable by Python (no Privacy grant needed)"

# (Re)load the agent
launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"

echo ""
echo "✓ Installed."
echo ""
echo "  Config:      $CONFIG_DIR/config.json"
echo "  Log:         $CONFIG_DIR/snipbb.log"
echo "  Daemon:      $INSTALL_DIR/snipbb.py"
echo "  CLI:         $BIN_DIR/snipbb"
echo "  LaunchAgent: $PLIST"
echo ""
if ! echo ":$PATH:" | grep -q ":$BIN_DIR:"; then
  echo "⚠  $BIN_DIR is not on your PATH."
  echo "   To use the 'snipbb' command from anywhere, add this to ~/.zshrc:"
  echo ""
  echo "     export PATH=\"\$HOME/.local/bin:\$PATH\""
  echo ""
fi
echo "Screenshots now save to:  $SCREEN_DIR"
echo ""
echo "Try it now:  Cmd+Shift+4, drag to select, release — the URL will be on your clipboard."
echo "Change API key later:  snipbb set-key <NEW_KEY>   (or:  snipbb edit)"
echo ""
echo "To restore screenshots to ~/Desktop later:"
echo "  defaults write com.apple.screencapture location ~/Desktop && killall SystemUIServer"
