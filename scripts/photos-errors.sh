#!/bin/sh
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Aggregate only error counts. A quiet log does not prove the app works.
set -eu
export LC_ALL=C
if [ "$(uname -s)" != Darwin ] || [ "$(id -u)" = 0 ]; then exit 2; fi
case " $(sysctl -n kern.bootargs) " in
    *' sheng-os=73 '*) ;;
    *) exit 2 ;;
esac
{
    /usr/bin/log show --last 3m --style compact --info --predicate \
        '(process == "ScopedBookmarkAgent" OR process == "secd" OR process == "securityd") AND (eventMessage CONTAINS "errSecInteractionNotAllowed" OR eventMessage CONTAINS "-25308" OR eventMessage CONTAINS "-25291" OR category == "dp_login")' \
        2>/dev/null && printf '%s\n' END_OF_LOG
} | awk '
    /ScopedBookmarkAgent\[/ && /_migrateAgentKey/ && /errSecInteractionNotAllowed/ {retry++}
    /ScopedBookmarkAgent\[/ && /_fetchDataProtectionAgentKey/ && /-25308/ {locked++}
    /secd\[/ && /SecDbMetadataKeyStore/ && /-25308/ {meta++}
    /secd\[/ && /-25291/ {missing++}
    /securityd\[/ && /dp_login/ && /failed to validate to keybag/ {login++}
    /^END_OF_LOG$/ {ok=1}
    END {
        if (!ok) {print "log_unavailable"; exit 1}
        printf "window_seconds=180 migration_retries=%d protected_read_errors=%d metadata_errors=%d unavailable=%d login_errors=%d\n", retry, locked, meta, missing, login
    }'
