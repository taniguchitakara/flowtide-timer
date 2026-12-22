#!/bin/bash
# Turns "Flowtide Timer.app" into a native window app (no Chrome or Safari needed).
# Needs the free Xcode command line tools: run  xcode-select --install  once if swiftc is missing.
set -e
APP="${1:-$HOME/Applications/Flowtide Timer.app}"
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$HERE/FlowtideTimer.swift"
[ -f "$SRC" ] || SRC="$APP/Contents/Resources/FlowtideTimer.swift"
if ! command -v swiftc >/dev/null; then echo "swiftc not found. Run: xcode-select --install   then run this again."; exit 1; fi
swiftc -O -o "$APP/Contents/MacOS/FlowtideTimer" "$SRC" -framework Cocoa -framework WebKit
/usr/libexec/PlistBuddy -c "Set :CFBundleExecutable FlowtideTimer" "$APP/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Delete :NSPrincipalClass" "$APP/Contents/Info.plist" 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Add :NSPrincipalClass string NSApplication" "$APP/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Add :NSHighResolutionCapable bool true" "$APP/Contents/Info.plist" 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Add :NSAppTransportSecurity dict" "$APP/Contents/Info.plist" 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Add :NSAppTransportSecurity:NSAllowsLocalNetworking bool true" "$APP/Contents/Info.plist" 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Delete :NSAppleEventsUsageDescription" "$APP/Contents/Info.plist" 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Add :NSAppleEventsUsageDescription string Flowtide Timer hides blocked apps and replaces blocked websites during focus sessions." "$APP/Contents/Info.plist"
codesign --force --sign - "$APP" 2>/dev/null || true
touch "$APP"
echo "Done. Quit Flowtide Timer if it is open, then open it again."
