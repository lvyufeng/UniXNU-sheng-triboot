// SPDX-License-Identifier: BSD-2-Clause-Patent
// Scripted UEFI services for the unmodified UniXNU picker loop.
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define IN
#define STATIC static
#define VOID void
#define BOOLEAN bool
#define TRUE true
#define FALSE false
#define CHAR16 wchar_t
#define UINTN size_t
#define INTN long
#define UINT32 uint32_t
#define INT32 int32_t
#define EFI_STATUS int
#define EFI_ERROR(x) ((x) != 0)
#define EFI_TIMER_PERIOD_MILLISECONDS(x) (x)
#define UniXNULog(...) ((void)0)
#define UnicodeSPrint(...) ((void)0)
#define UniXNUUiDrawFrame(...) ((void)0)
#define UniXNUUiDrawStatus(...) ((void)0)
#define FreePool(x) ((void)(x))

enum { SCAN_UP = 1, SCAN_DOWN = 2, SCAN_RIGHT = 3, SCAN_HOME = 5, SCAN_END = 6,
       CHAR_CARRIAGE_RETURN = 13, CHAR_LINEFEED = 10, EVT_TIMER, TPL_CALLBACK,
       TimerPeriodic, TimerCancel, ByProtocol };
typedef void *EFI_HANDLE;
typedef int EFI_EVENT;
typedef struct { unsigned ScanCode, UnicodeChar; } EFI_INPUT_KEY;
typedef struct { wchar_t Notice[2]; } UNIXNU_UI;
typedef struct { const char *Id; const wchar_t *Title; } Entry;
typedef struct {
  UINTN EntryCount, DefaultIndex, RotateSeconds, FallbackTimeout;
  INTN Timeout;
  Entry Entries[5];
} UNIXNU_CONFIG;

static int gEfiSimpleTextInProtocolGuid, gEfiDevicePathProtocolGuid;
static unsigned physical, ticks, failAt, first, gap, keyCount, cursor, seen, trials;
static bool closed, createError;
static EFI_INPUT_KEY sequence[10];

static int locate(int kind, int *protocol, void *skip, size_t *count, EFI_HANDLE **out) {
  static EFI_HANDLE handles[1];
  *count = 1;
  *out = handles;
  return 0;
}
static int path(EFI_HANDLE h, int *protocol, void **out) { return !physical; }
static int create(int type, int level, void *fn, void *ctx, EFI_EVENT *timer) {
  *timer = 1;
  return createError;
}
static int timer(EFI_EVENT ev, int kind, int milliseconds) {
  assert(ev == 1 && (kind == TimerCancel || milliseconds == 100));
  return 0;
}
static int finish(EFI_EVENT ev) { closed = true; return 0; }
static int wait_event(size_t count, EFI_EVENT *events, size_t *index) {
  assert(!closed && events[0] == 1 && ticks < 4096);
  if (ticks == failAt) return 1;
  if (cursor < keyCount && ticks >= first + cursor * gap) {
    assert(count == 2 && events[1] == 2);
    *index = 1;
  } else {
    ++ticks;
    *index = 0;
  }
  return 0;
}
struct Input { int (*ReadKeyStroke)(struct Input *, EFI_INPUT_KEY *); EFI_EVENT WaitForKey; };
static int key(struct Input *input, EFI_INPUT_KEY *out) {
  assert(cursor < keyCount);
  *out = sequence[cursor++];
  return 0;
}
static struct Input device = {key, 2};
static struct { struct Input *ConIn; } system_table;
#define gST (&system_table)
static struct {
  int (*LocateHandleBuffer)(int, int *, void *, size_t *, EFI_HANDLE **);
  int (*HandleProtocol)(EFI_HANDLE, int *, void **);
  int (*CreateEvent)(int, int, void *, void *, EFI_EVENT *);
  int (*SetTimer)(EFI_EVENT, int, int);
  int (*CloseEvent)(EFI_EVENT);
  int (*WaitForEvent)(size_t, EFI_EVENT *, size_t *);
} boot_services = {locate, path, create, timer, finish, wait_event};
#define gBS (&boot_services)
static void UniXNUUiDrawEntry(UNIXNU_UI *ui, UNIXNU_CONFIG *cfg, size_t i, bool selected) {
  assert(i < cfg->EntryCount);
  if (selected) seen |= 1U << i;
}

#include "Picker.inc"

static UNIXNU_CONFIG cfg;
static size_t run(unsigned inputs, unsigned when, unsigned failure, bool timerError,
                  const char *keys, unsigned spacing) {
  UNIXNU_UI ui = {0};
  first = when; failAt = failure; gap = spacing; createError = timerError;
  gST->ConIn = inputs == 0 ? NULL : &device;
  physical = inputs == 2;
  cursor = ticks = seen = 0; closed = false;
  keyCount = (unsigned)strlen(keys);
  assert(keyCount <= 10);
  for (unsigned i = 0; i < keyCount; ++i) {
    unsigned scan = keys[i] == 'd' ? SCAN_DOWN : keys[i] == 'u' ? SCAN_UP :
                    keys[i] == 'p' ? SCAN_SUSPEND : keys[i] == 'r' ? SCAN_RIGHT : 0;
    sequence[i] = (EFI_INPUT_KEY){scan, scan ? 0 : (unsigned)keys[i]};
  }
  size_t target = UniXNUMenuRun(&ui, &cfg, true);
  assert(closed != timerError && cursor == keyCount);
  ++trials;
  return target;
}

int main(int argc, char **argv) {
  assert(argc == 5);
  cfg.EntryCount = 5;
  cfg.DefaultIndex = strtoul(argv[1], NULL, 10);
  cfg.Timeout = strtol(argv[2], NULL, 10);
  cfg.RotateSeconds = strtoul(argv[3], NULL, 10);
  unsigned guarded = (unsigned)strtoul(argv[4], NULL, 10);
  unsigned end = (unsigned)cfg.Timeout * 10;
  assert(cfg.DefaultIndex < 2 && end && end <= 600);
  for (unsigned input = 0; input <= 2; ++input) {
    assert(run(input, 0, ~0U, true, "", 0) == cfg.DefaultIndex);
    assert(run(input, 0, ~0U, false, "", 0) == cfg.DefaultIndex && ticks == end);
    if (guarded) {
      assert(cfg.DefaultIndex == 0 && seen == 1);
      for (unsigned i = 0; i < end; ++i) {
        assert(run(input, 0, i, false, "", 0) == 0 && seen == 1);
      }
    }
  }
  for (unsigned input = 1; input <= 2; ++input) {
    for (unsigned when = 0; when < end; ++when) {
      for (unsigned dest = 0; dest < cfg.EntryCount; ++dest) {
        char seq[10] = {0};
        unsigned n = (dest + 5 - (unsigned)cfg.DefaultIndex) % 5;
        memset(seq, 'd', n);
        seq[n] = 'p';
        assert(run(input, when, ~0U, false, seq, 2) == dest);
        seq[n] = '\r';
        assert(run(input, when, ~0U, false, seq, 2) == dest);
        seq[0] = (char)('1' + dest); seq[1] = 0;
        assert(run(input, when, ~0U, false, seq, 1) == dest);
      }
      assert(run(input, when, ~0U, false, "ur", 3) == (cfg.DefaultIndex + 4) % 5);
    }
    // A first key stops the timeout. Do not boot an idle highlight later.
    assert(run(input, end - 1, ~0U, false, "dp", end + 3) == cfg.DefaultIndex + 1);
  }
  printf("PASS %u menu selections, timing and fallback cases\n", trials);
}
