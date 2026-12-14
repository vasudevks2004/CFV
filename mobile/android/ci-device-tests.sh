#!/usr/bin/env bash
set -euo pipefail

run_checks() {
    local label="$1" scale="$2" night="$3"
    shift 3
    adb shell settings put system font_scale "$scale"
    adb shell cmd uimode night "$night"
    bash ./gradlew -PciAndroidTest=true :app:connectedDebugAndroidTest \
        --no-daemon --console=plain --warning-mode=fail "$@"
    local output="app/build/reports/quality/$label"
    mkdir -p "$output"
    cp -R app/build/outputs/androidTest-results/connected/. "$output/"
}

run_checks day 1.0 no
run_checks night-large-font 2.0 yes --rerun-tasks
