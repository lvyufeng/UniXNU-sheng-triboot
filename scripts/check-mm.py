#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Host-check the mm sysctl callbacks with synthetic counts. No device access."""
from pathlib import Path
import subprocess
import sys
import tempfile

PREFIX = r"""
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
static unsigned uid;
static int delay, replies, health_reads;
static char text_out[256];
static volatile int32_t sheng_sleep_stats[8]={2,4,1,2,4,4,5,4};
static int timer(int set, uint32_t seconds) {
    if (set) delay = (int)seconds;
    return set ? 0 : delay;
}
static int locked(void) { return 1; }
static size_t sample_users(uint32_t *ids,size_t count,uint32_t *pending,_Bool *legacy) {
    assert(count == 12);
    health_reads++;
    ids[0] = UINT32_MAX;
    ids[1] = 123456;
    *pending = 2;
    *legacy = 0;
    return 2;
}
static unsigned kauth_cred_get(void) { return uid; }
static unsigned kauth_cred_getuid(unsigned cred) { return cred; }
struct sysctl_req {int *newptr;};
#define SYSCTL_HANDLER_ARGS (void *oidp, void *arg1, int arg2, struct sysctl_req *req)
#define SYSCTL_PROC(...)
#define BDE_DC __attribute__((unused))
static int sysctl_handle_int(void *oid, int *v, int z, struct sysctl_req *r) {
    (void)oid; (void)z;
    replies = *v;
    if (r->newptr) *v = *r->newptr;
    return 0;
}
#define SYSCTL_OUT(r,t,n) ((void)(r),memcpy(text_out,t,n),0)
"""
SUFFIX = r"""
int main(void) {
    struct sysctl_req request = {0};
    int value = 45;
    uid = 501;
    request.newptr = &value;
    assert(unixnu_wake_once(NULL,NULL,0,&request) == EPERM && delay == 0);
    request.newptr = NULL;
    assert(unixnu_bag_health(NULL,NULL,0,&request) == EPERM && !health_reads);
    assert(!unixnu_resume_diag(NULL,NULL,0,&request));
    assert(!strcmp(text_out,"stage=2 entries=4 lid=1 power=2 will=5 did=4"));
    uid = 0;
    assert(!unixnu_bag_health(NULL,NULL,0,&request));
    assert(health_reads == 1);
    assert(!strcmp(text_out,"device_locked=1 user_entries=1 pending=1 legacy_slot=0"));
    request.newptr = &value;
    assert(!unixnu_wake_once(NULL,NULL,0,&request) && delay == 45);
    for (int i=-1; i<=121; i++) {
        value = i;
        const int old = delay;
        int valid = (value == 0 || (value >= 15 && value <= 120));
        assert(unixnu_wake_once(NULL,NULL,0,&request) == (valid ? 0 : EINVAL));
        assert(replies == old && delay == (valid ? value : old));
    }
    request.newptr = NULL;
    assert(!unixnu_wake_once(NULL,NULL,0,&request) && replies == 120);
    return 0;
}
"""


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: check-mm.py path/to/patched/BootDiagExport.c")
    src = Path(sys.argv[1]).read_text()
    root = src.split("static int unixnu_require_root(", 1)[1].split("\n}", 1)[0]
    code = src.split("static int unixnu_wake_once ", 1)[1].split("\n#endif", 1)[0]
    unit = (PREFIX + "static int unixnu_require_root(" + root + "\n}\n"
            + "static int unixnu_wake_once " + code + SUFFIX)
    with tempfile.TemporaryDirectory() as tmp:
        binary = Path(tmp) / "check"
        subprocess.run(
            ["clang", "-x", "c", "-std=c11", "-Wall", "-Wextra", "-Werror",
             "-Wno-pointer-bool-conversion", "-Darmcpu_sleep_once=timer",
             "-Dnative_aks_keybag_locked_fast=locked",
             "-Dnative_aks_list_passcode_users_kernel=sample_users",
             "-fsanitize=address,undefined", "-", "-o", binary],
            input=unit, text=True, check=True,
        )
        subprocess.run([binary], check=True)
    print("PASS: wake limits, cancellation, root writes, aggregate status")


if __name__ == "__main__":
    main()
