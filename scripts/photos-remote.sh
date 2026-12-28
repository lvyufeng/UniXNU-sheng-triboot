#!/bin/sh
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Pass a single, previously configured SSH host alias. No target-side files.
set -eu
case ${1:-} in ''|-*|*[!a-zA-Z0-9_.-]*) echo "Expected an SSH alias" >&2; exit 2 ;; esac
cd "$(dirname "$0")"
{
    echo 'sheng_photos_status() ('
    cat photos-status.sh
    echo ')'
    cat photos-trial.sh
} | ssh -T -o StrictHostKeyChecking=yes -o ConnectTimeout=8 "$1" 'sh -s'
