#!/bin/bash
# Builds "Flowtide Timer.app" into ~/Applications (no admin password needed).
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
APP="${1:-$HOME/Applications}/Flowtide Timer.app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$HERE/mac-app/Info.plist" "$APP/Contents/Info.plist"
cp "$HERE/mac-app/launcher" "$APP/Contents/MacOS/launcher"
cp "$HERE/mac-app/helper.py" "$APP/Contents/Resources/helper.py"
cp "$HERE/web/index.html" "$APP/Contents/Resources/index.html"
chmod +x "$APP/Contents/MacOS/launcher" "$APP/Contents/Resources/helper.py"
echo "Built: $APP"
