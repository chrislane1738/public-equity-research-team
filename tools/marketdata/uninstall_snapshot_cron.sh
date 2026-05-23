#!/usr/bin/env bash
# Remove the options-snapshot LaunchAgent for the current user.

set -euo pipefail

LABEL="com.equity-research.options-snapshot"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
UID="$(id -u)"

launchctl bootout "gui/$UID/$LABEL" 2>/dev/null || true
if [ -f "$PLIST" ]; then
  rm -f "$PLIST"
  echo "Removed: $PLIST"
else
  echo "Plist not present at $PLIST — nothing to remove."
fi
echo "Uninstalled: $LABEL"
