#!/bin/sh
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Run on the tablet from the checkout or concatenate with the status function.
set -eu
export LC_ALL=C
uid=$(id -u)
if [ "$(uname -s)" != Darwin ] || [ "$uid" = 0 ] ||
    [ "$(stat -f %u /dev/console)" != "$uid" ] ||
    ! pgrep -u "$uid" -x Finder >/dev/null; then
    echo "No matching desktop"
    exit 2
fi
case " $(sysctl -n kern.bootargs) " in
    *" sheng-os=73 "*) ;;
    *) echo "Not the sheng macOS profile"; exit 2 ;;
esac
# A locked login can still have a console owner and Finder.
if ! {
    ioreg -n Root -d1 -l -w0 && printf '\nEND_OF_CONSOLE\n'
} | awk '
    /"IOConsoleUsers"/ && /"kCGSSessionOnConsoleKey"=Yes/ {desktop=1}
    /"CGSSessionScreenIsLocked"=Yes/ {locked=1}
    /^END_OF_CONSOLE$/ {ok=1}
    END {exit !(ok && desktop && !locked)}
'; then
    echo "Desktop locked or unavailable, skipping Photos"
    exit 2
fi
if pgrep -x Photos >/dev/null; then
    echo "Photos already running, leaving it alone"
    exit 2
fi
case ${SHENG_PHOTOS_OPEN:-default} in
    default) open -gj -a Photos ;;
    existing)
        library="$HOME/Pictures/Photos Library.photoslibrary"
        set -- "$HOME"/Pictures/*.photoslibrary
        if [ "$#" != 1 ] || [ "$1" != "$library" ] || [ ! -d "$library" ] ||
            [ -L "$library" ] || [ -L "$HOME/Pictures" ]; then
            echo "Expected one existing standard library"
            exit 2
        fi
        open -gj -a Photos "$library"
        ;;
    *) exit 2 ;;
esac
sleep 12
pid=$(pgrep -u "$uid" -x Photos || true)
case "$pid" in
    ''|*[!0-9]*) echo "No unique instance"; exit 3 ;;
esac
echo "New test process $pid"
if command -v sheng_photos_status >/dev/null; then
    sheng_photos_status
else
    sh "$(dirname "$0")/photos-status.sh"
fi
# AppKit requests a normal quit. Leave any active app and any dialog alone.
if [ "$(stat -f %u /dev/console)" != "$uid" ]; then exit 3; fi
result=$(osascript -l JavaScript -e "
ObjC.import('AppKit');
var apps = $.NSRunningApplication.runningApplicationsWithBundleIdentifier('com.apple.Photos');
var state = 'skipped';
if (apps.count === 1) {
    var app = apps.objectAtIndex(0);
    if (app.processIdentifier === $pid && !app.active && !app.terminated) {
        state = app.terminate ? 'requested' : 'refused';
    }
}
state")
echo "Normal quit $result"
[ "$result" = requested ] || exit 3
n=0
while kill -0 "$pid" 2>/dev/null; do
    if [ "$n" -ge 12 ]; then
        echo "Still running after 12 seconds"
        exit 4
    fi
    n=$((n + 1))
    sleep 1
done
if pgrep -x Photos >/dev/null; then echo "Photos restarted"; exit 4; fi
echo "Exited after quit request"
