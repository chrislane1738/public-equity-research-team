#!/usr/bin/env bash
# Install the options-snapshot LaunchAgent for the current user.
#
# Copies the plist to ~/Library/LaunchAgents, then bootstraps it into
# launchd's gui domain so it runs as the logged-in user.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLIST_SRC="$SCRIPT_DIR/com.equity-research.options-snapshot.plist"
PLIST_DST="$HOME/Library/LaunchAgents/com.equity-research.options-snapshot.plist"
LABEL="com.equity-research.options-snapshot"
# Note: UID is a bash readonly variable, so use a different name.
USER_UID="$(id -u)"

if [ ! -f "$PLIST_SRC" ]; then
  echo "ERROR: plist not found at $PLIST_SRC" >&2
  exit 1
fi

mkdir -p "$HOME/Library/LaunchAgents"
mkdir -p "$HOME/Library/Logs"

# Boot out any prior instance, ignoring "not loaded" errors.
launchctl bootout "gui/$USER_UID/$LABEL" 2>/dev/null || true

cp "$PLIST_SRC" "$PLIST_DST"
launchctl bootstrap "gui/$USER_UID" "$PLIST_DST"
launchctl enable "gui/$USER_UID/$LABEL"

echo "Installed and bootstrapped: $LABEL"
echo "Verify with:    launchctl list | grep options-snapshot"
echo "Logs:           ~/Library/Logs/options-snapshot.{out,err}.log"
echo "Manual fire:    launchctl kickstart -k gui/$USER_UID/$LABEL"
