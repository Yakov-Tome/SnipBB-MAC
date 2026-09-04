#!/bin/bash
#
# Uninstall snipbb. Keeps ~/.config/snipbb (your API key + logs) by default;
# pass --purge to delete that too.
#
set -euo pipefail

LABEL="com.snipbb.daemon"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
INSTALL_DIR="$HOME/.local/share/snipbb"
BIN="$HOME/.local/bin/snipbb"
CONFIG_DIR="$HOME/.config/snipbb"

echo "==> Uninstalling snipbb"

if [ -f "$PLIST" ]; then
  launchctl unload "$PLIST" 2>/dev/null || true
  rm -f "$PLIST"
  echo "  removed LaunchAgent"
fi

[ -e "$BIN" ] && rm -f "$BIN" && echo "  removed CLI: $BIN"
[ -d "$INSTALL_DIR" ] && rm -rf "$INSTALL_DIR" && echo "  removed: $INSTALL_DIR"

if [ "${1:-}" = "--purge" ]; then
  [ -d "$CONFIG_DIR" ] && rm -rf "$CONFIG_DIR" && echo "  removed config: $CONFIG_DIR"
else
  echo ""
  echo "Config kept at $CONFIG_DIR (pass --purge to delete it too)."
fi

echo "✓ Done."
