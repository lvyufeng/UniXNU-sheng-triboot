#!/bin/sh
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Report only known wait symbols for the foreground user's processes.
set -eu
export LC_ALL=C
uid=$(id -u)
if [ "$(uname -s)" != Darwin ] || [ "$uid" = 0 ] || [ "$(stat -f %u /dev/console)" != "$uid" ]; then
    echo 'Run as the logged-in desktop user on the target.' >&2
    exit 2
fi
for app in Photos photolibraryd ScopedBookmarkAgent; do
    pid=$(pgrep -u "$uid" -x "$app" | head -1)
    if [ -z "$pid" ]; then
        echo "$app absent"
        continue
    fi
    sample "$pid" 1 10 -file /dev/stdout 2>/dev/null | awk -v app="$app" '
        /Call graph:/ {graph=1}
        /Thread_/ && graph {thread++}
        graph && thread==1 && /PLPhotoLibraryPathManagerCore.*systemLibraryURL/ {url=1}
        graph && thread==1 && /IS_WAITING_FOR_A_SYNCHRONOUS_REPLY/ {syncwait=1}
        graph && thread==1 && /KeyManager _migrateAgentKey/ {migration=1}
        END {
            if (!graph || !thread) print app, "sample unavailable"
            else printf "%s main_url=%d main_sync_wait=%d main_migration=%d\n",app,url,syncwait,migration
        }'
done
