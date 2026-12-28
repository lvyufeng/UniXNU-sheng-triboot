/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/* Entry, metadata and FDT helpers come from the pinned sheng selector.
 * Keep firmware/selector/NOTICE.md with the generated source. */
#ifndef SHENG_MENU_KEY_H
#define SHENG_MENU_KEY_H
#include "ShengSpmiKeys.h"

extern const char want_rec[30], want_cg[33];

#define BOOT_TOKEN(name, value) \
  extern const char name[sizeof(value)]; \
  __asm__(".section .text,\"ax\",%progbits\n" #name ":\n.asciz \"" value "\"\n.balign 4\n.previous\n")
BOOT_TOKEN(sheng_qcom, "androidboot.hardware=qcom");
BOOT_TOKEN(sheng_slot, "androidboot.slot_suffix=_b");
BOOT_TOKEN(sheng_charge, "androidboot.mode=charger");
BOOT_TOKEN(sheng_recovery, "androidboot.mode=recovery");
#ifdef SHENG_BOOTCONFIG
#include "ShengBootConfig.h"
#endif
#undef BOOT_TOKEN

static int menu_platform(const void *fdt, const struct piano_meta *m, u64 base) {
  u64 el, control;
  __asm__ volatile("mrs %0, CurrentEL" : "=r"(el));
  if (el != 4) return 0;
  __asm__ volatile("mrs %0, sctlr_el1" : "=r"(control));
  if (control & 5) return 0;
  /* The checked ROM boots inside the 256 MiB Kernel reservation. Stay
   * below the observed initrd, even with the entire transport embedded. */
  if (!fdt || ((u64)fdt & 7) || base < 0xa8000000 || base > 0xa8200000 ||
      m->kernel_size != 47577600 || m->image_size != 48234496 ||
      m->selector_offset != m->image_size ||
      m->uefi_offset != m->selector_offset + 65536 ||
      m->uefi_size < 0x301000 || m->uefi_size > (144ull << 20) ||
      m->uefi_offset + m->uefi_size > 0xb4000000 - base)
    return 0;
  const u64 end = base + m->uefi_offset + m->uefi_size;
  if ((u64)fdt >= base && (u64)fdt < end) return 0;
  const u64 *shim = (const u64 *)(base + m->uefi_offset);
  if (shim[2] != m->uefi_size || (u32)shim[7] != 0x644d5241u ||
      *(const u64 *)((const u8 *)shim + 336 + 0x300000) != 0x315441464e584e55ull)
    return 0;
#define HAS(token) piano_fdt_has_bootarg(fdt, 2u << 20, token, sizeof(token) - 1)
#ifdef SHENG_BOOTCONFIG
  return HAS(want_rec) == 0 && HAS(want_cg) == 0 &&
         HAS(sheng_charge) == 0 && HAS(sheng_recovery) == 0 && cfg_matches(fdt,end);
#else
  return HAS(sheng_qcom) == 1 && HAS(sheng_slot) == 1 &&
         HAS(want_rec) == 0 && HAS(want_cg) == 0 &&
         HAS(sheng_charge) == 0 && HAS(sheng_recovery) == 0;
#endif
#undef HAS
}

static u64 menu_clock(void) {
  u64 now;
  __asm__ volatile("isb\nmrs %0, cntvct_el0" : "=r"(now));
  return now;
}

/* Accept one deliberate volume-up press followed by a release. A stuck
 * key, a partial tap, a chord or an observer error takes the stock path. */
static __attribute__((used)) int piano_sel_main(void *fdt, const struct piano_meta *m, u64 base) {
  if (!menu_platform(fdt, m, base)) return 0;
  const struct sk_arbiter arb = {
    (volatile u32 *)0x0c400000, (volatile u32 *)0x0c440000, 0
  };
  struct sk_keys keys;
  if (sk_open(&arb, &keys) || keys.gpio < 0) return 0;
  u64 hz;
  __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(hz));
  if (hz < 1000000 || hz > 100000000) return 0;
#ifndef SHENG_IDLE_RAM_TEST
  unsigned pressed = 0, up = 0;
#endif
  for (unsigned i = 0; i < 150; ++i) {
    u8 sample;
    if (sk_sample(&arb, &keys, &sample) || (sample & ~SK_KEY_VOLUP)) return 0;
#ifdef SHENG_IDLE_RAM_TEST
    /* Single-shot diagnostic. Exercise the whole handoff on a quiet bus. */
    if (sample) return 0;
#else
    if (sample == SK_KEY_VOLUP) {
      if (i < 4) return 0;
      ++pressed;
      up = 0;
    } else if (pressed >= 6) {
      if (++up == 4) return 1;
    } else {
      pressed = 0;
    }
#endif
    u64 start = menu_clock();
    for (unsigned spins = 0; menu_clock() - start < hz / 100; ++spins)
      if (spins == 2000000) return 0;
  }
#ifdef SHENG_IDLE_RAM_TEST
  return 1;
#else
  return 0;
#endif
}
#endif
