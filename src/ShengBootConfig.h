/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/* Read the two board selectors and boot mode from the Android boot inputs.
 * The FDT and the initrd trailer stay read-only. */
#ifndef SHENG_BOOT_CONFIG_H
#define SHENG_BOOT_CONFIG_H

BOOT_TOKEN(cfg_chosen, "chosen");
BOOT_TOKEN(cfg_args, "bootargs");
BOOT_TOKEN(cfg_start, "linux,initrd-start");
BOOT_TOKEN(cfg_end, "linux,initrd-end");
BOOT_TOKEN(cfg_hw, "androidboot.hardware");
BOOT_TOKEN(cfg_slot, "androidboot.slot_suffix");
BOOT_TOKEN(cfg_mode, "androidboot.mode");
BOOT_TOKEN(cfg_monitor, "bootmonitor.bootmode");
BOOT_TOKEN(cfg_qcom, "qcom");
BOOT_TOKEN(cfg_b, "_b");
BOOT_TOKEN(cfg_recovery, "recovery");
BOOT_TOKEN(cfg_charger, "charger");
BOOT_TOKEN(cfg_cg, "poweroff_cg");
BOOT_TOKEN(cfg_magic, "#BOOTCONFIG");

struct sheng_boot {
  const u8 *args;
  u32 len;
  u64 start, end;
  unsigned hw, slot;
};

static inline int cfg_equal(const u8 *p, u32 n, const char *s, u32 count) {
  if (n != count) return 0;
  for (u32 i = 0; i < n; ++i) if (p[i] != (u8)s[i]) return 0;
  return 1;
}
#define CFG_IS(p, n, token) cfg_equal(p, n, token, sizeof(token) - 1)

static inline u64 cfg_address(const u8 *p, u32 n) {
  if (n == 4) return piano_fdt_u32(p);
  if (n == 8) return ((u64)piano_fdt_u32(p) << 32) | piano_fdt_u32(p + 4);
  return 0;
}

/* The reference FDT parser has checked the complete structure and the
 * uniqueness of /chosen and its bootargs before this second pass. */
static int cfg_chosen_props(const u8 *f, struct sheng_boot *b) {
  u32 pos = piano_fdt_u32(f + 8), end = pos + piano_fdt_u32(f + 36);
  u32 strings = piano_fdt_u32(f + 12), size = piano_fdt_u32(f + 32);
  u32 depth = 0, chosen = 0;
  while (pos + 4 <= end) {
    u32 tag = piano_fdt_u32(f + pos);
    pos += 4;
    if (tag == 1) {
      u32 n = piano_fdt_string_len(f + pos, end - pos);
      if (n == end - pos) return 0;
      if (++depth == 2) chosen = CFG_IS(f + pos, n, cfg_chosen);
      pos += (n + 4) & ~3u;
    } else if (tag == 2) {
      if (!depth) return 0;
      if (depth-- == 2 && chosen) return b->args != 0;
    } else if (tag == 3) {
      if (end - pos < 8) return 0;
      u32 n = piano_fdt_u32(f + pos), offset = piano_fdt_u32(f + pos + 4);
      pos += 8;
      if (n > end - pos || offset >= size) return 0;
      if (depth == 2 && chosen) {
        const u8 *name = f + strings + offset;
        u32 len = piano_fdt_string_len(name, size - offset);
        if (len == size - offset) return 0;
        if (CFG_IS(name, len, cfg_args)) {
          if (!n || n > 32768 || b->args || f[pos+n-1]) return 0;
          b->args = f + pos;
          b->len = n - 1;
        } else if (CFG_IS(name, len, cfg_start)) {
          if (b->start || !(b->start = cfg_address(f + pos,n))) return 0;
        } else if (CFG_IS(name, len, cfg_end)) {
          if (b->end || !(b->end = cfg_address(f + pos,n))) return 0;
        }
      }
      pos += (n + 3) & ~3u;
    } else if (tag != 4) return 0;
  }
  return 0;
}

static inline int cfg_space(u8 c) { return c == ' ' || c == '\t' || c == '\r'; }

static int cfg_values(struct sheng_boot *b, const u8 *p, u32 n, int lines) {
  u32 i = 0;
  while (i < n) {
    while (i < n && (cfg_space(p[i]) || p[i] == '\n')) ++i;
    if (i == n) break;
    u32 key = i;
    while (i < n && p[i] != '=' && p[i] != '\n' && !cfg_space(p[i])) ++i;
    u32 len = i - key;
    int hw = CFG_IS(p+key,len,cfg_hw), slot = CFG_IS(p+key,len,cfg_slot);
    int mode = CFG_IS(p+key,len,cfg_mode) || CFG_IS(p+key,len,cfg_monitor);
    if (lines) while (i < n && cfg_space(p[i])) ++i;
    int assigned = i < n && p[i] == '=';
    if (assigned) ++i;
    if (lines) while (i < n && cfg_space(p[i])) ++i;
    u32 val = i;
    while (i < n && p[i] != '\n' && (lines || !cfg_space(p[i]))) ++i;
    if (!hw && !slot && !mode) continue;
    u32 last = i;
    while (last > val && cfg_space(p[last-1])) --last;
    if (last > val + 1 && (p[val] == '"' || p[val] == '\'') && p[last-1] == p[val]) {
      ++val;
      --last;
    }
    if (!assigned || last == val) return 0;
    if (hw) {
      if (!CFG_IS(p+val,last-val,cfg_qcom)) return 0;
      b->hw = 1;
    } else if (slot) {
      if (!CFG_IS(p+val,last-val,cfg_b)) return 0;
      b->slot = 1;
    } else if (CFG_IS(p+val,last-val,cfg_recovery) ||
               CFG_IS(p+val,last-val,cfg_charger) ||
               CFG_IS(p+val,last-val,cfg_cg)) return 0;
  }
  return 1;
}

static inline u32 cfg_le(const u8 *p) {
  return p[0] | (u32)p[1] << 8 | (u32)p[2] << 16 | (u32)p[3] << 24;
}

/* XBC consumes a terminated string. Bytes after it still participate
 * in the trailer checksum. Never use a suffix as a source of boot
 * decisions. Fall back if it contains another board, slot or mode key. */
static int cfg_extra(const u8 *p, u32 n) {
#define EXTRA_KEY(k) (n >= sizeof(k)-1 && CFG_IS(p, sizeof(k)-1, k))
  while (n) {
    if (EXTRA_KEY(cfg_hw) || EXTRA_KEY(cfg_slot) ||
        EXTRA_KEY(cfg_mode) || EXTRA_KEY(cfg_monitor)) return 0;
    ++p;
    --n;
  }
#undef EXTRA_KEY
  return 1;
}

static int cfg_trailer(struct sheng_boot *b, const u8 *ram, u32 bytes) {
  if (bytes < 20) return 0;
  u32 end = bytes;
  while (bytes-end < 3 && !ram[end-1]) --end;
  if (end < 20 || ram[end-1] != '\n' || !CFG_IS(ram + end - 12,11,cfg_magic))
    return 0;
  u32 size = cfg_le(ram+end-20), check = cfg_le(ram+end-16);
  if (!size || size > 32768 || size > end-20) return 0;
  const u8 *data = ram+end-20-size;
  u32 sum = 0;
  for (u32 j = 0; j < size; ++j) sum += data[j];
  if (sum != check) return 0;
  while (size && !data[size-1]) --size;
  if (!size) return 0;
  u32 len = piano_fdt_string_len(data, size);
  if (!len) return 0;
  for (u32 j = 0; j < len; ++j) {
    u8 c = data[j];
    if ((c < 0x20 && c != '\n' && c != '\r' && c != '\t') || c > 0x7e)
      return 0;
  }
  if (!cfg_values(b, data, len, 1)) return 0;
  if (len == size) return 1;
  return data[len-1] == '\n' && b->hw && b->slot &&
         cfg_extra(data + len + 1, size - len - 1);
}

static int cfg_matches(const void *fdt, u64 image_end) {
  struct sheng_boot b = {0};
  if (!cfg_chosen_props(fdt,&b) || !cfg_values(&b,b.args,b.len,0)) return 0;
  if (b.start || b.end) {
    if (b.start < image_end || b.end <= b.start || b.end > 0xb8000000ull ||
        b.end-b.start > (80u << 20) || b.end-b.start < 20) return 0;
    if (!cfg_trailer(&b,(const u8 *)b.start,(u32)(b.end-b.start))) return 0;
  }
  return b.hw && b.slot;
}
#undef CFG_IS
#endif
