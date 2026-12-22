#!/bin/bash
# Builds "Flowtide Timer.app" into ~/Applications (no admin password needed).
# With the Xcode command line tools it gets its own window; without them it opens in Chrome or Safari.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
APP="${1:-$HOME/Applications}/Flowtide Timer.app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$HERE/mac-app/Info.plist" "$APP/Contents/Info.plist"
cp "$HERE/mac-app/launcher" "$APP/Contents/MacOS/launcher"
cp "$HERE/mac-app/helper.py" "$HERE/web/index.html" "$APP/Contents/Resources/"
cp "$HERE/mac-app/native/FlowtideTimer.swift" "$HERE/mac-app/native/build-native.sh" "$APP/Contents/Resources/"
chmod +x "$APP/Contents/MacOS/launcher" "$APP/Contents/Resources/helper.py" "$APP/Contents/Resources/build-native.sh"
if command -v swiftc >/dev/null; then
  bash "$APP/Contents/Resources/build-native.sh" "$APP"
else
  echo "swiftc not found, so the app will open in Chrome or Safari. For its own window, run: xcode-select --install   then run this again."
fi
echo "Built: $APP"
