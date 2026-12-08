#!/usr/bin/env bash
set -euo pipefail
pkg=kr.memotalk.app.sharingpreview5.syncfix
activity="$pkg/kr.memotalk.app.MainActivity"
adb install release-assets/modutalk/Modutalk-Android-17.5.0.apk
old=$(adb shell dumpsys package "$pkg" | grep -m1 firstInstallTime)
adb shell am start -W -n "$activity" | grep -F 'Status: ok'
adb install -r android-stage/Modutalk-Android-17.5.7.apk
adb shell dumpsys package "$pkg" > /tmp/modutalk-installed-package
grep -F 'versionName=17.5.7' /tmp/modutalk-installed-package
test "$old" = "$(grep -m1 firstInstallTime /tmp/modutalk-installed-package)"
adb shell am start -W -n "$activity" | grep -F 'Status: ok'
