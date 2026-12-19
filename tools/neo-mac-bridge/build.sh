#!/bin/sh
set -eu
cd "$(dirname "$0")"
out="${1:?specify run directory}"
mkdir -p "$out/NeoBridge.app/Contents/MacOS"
cp Info.plist "$out/NeoBridge.app/Contents/"
cp flash.py bridge.py "$out/"
swiftc main.swift -o "$out/NeoBridge.app/Contents/MacOS/NeoBridge"
codesign --force -s - "$out/NeoBridge.app"
