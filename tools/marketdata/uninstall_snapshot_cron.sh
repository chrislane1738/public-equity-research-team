#!/usr/bin/env bash
# Remove the options-snapshot LaunchAgent for the current user.

set -euo pipefail

LABEL="com.equity-research.options-snapshot"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
# Note: UID is a bash readonly variable, so use a different name.
USER_UID="$(id -u)"

launchctl bootout "gui/$USER_UID/$LABEL" 2>/dev/null || true
if [ -f "$PLIST" ]; then
  rm -f "$PLIST"
  echo "Removed: $PLIST"
else
  echo "Plist not present at $PLIST — nothing to remove."
fi
echo "Uninstalled: $LABEL"
