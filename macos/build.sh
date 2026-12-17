#!/bin/zsh
set -eu
cd "${0:A:h}"
app="dist/Gemini 地区检测.app"
mkdir -p "$app/Contents/"{Resources,MacOS}
xcrun clang -fobjc-arc -Os -arch arm64 -arch x86_64 -mmacosx-version-min=12.0 -framework AppKit main.m -o "$app/Contents/MacOS/RegionCheck"
cp Info.plist "$app/Contents/"
cp checker.py summary.py Start.command Region.icns "$app/Contents/Resources/"
chmod 755 "$app/Contents/Resources/Start.command"
codesign -f -s - "$app"
codesign --verify --strict "$app"
