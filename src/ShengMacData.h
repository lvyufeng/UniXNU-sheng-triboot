// SPDX-License-Identifier: BSD-2-Clause-Patent
// Optional policy for the 210 GiB macOS volume on the 1 TB sheng trial.
#pragma once
#include "PersistOverlay.h"

namespace shengMacData {
static constexpr uint64_t kFirst = 202431599;  // Absolute 4096-byte LBA.
static constexpr uint64_t kPages = 210ULL << 18;
static constexpr uint32_t kBitmap = 1680;
static constexpr uint64_t kReserveStart = 257483520;
static_assert(kFirst + 1 + kBitmap + kPages == kReserveStart, "Unexpected macOS Data end");
static_assert(kReserveStart + (1024ULL << 8) == 190636800ULL + (256ULL << 18),
              "The final GiB belongs to diagnostics");

struct Request {
  unsigned os, mode, reserveMiB, create;
  bool reset, gptValid;
  uint64_t first, pages;
};

inline bool zero(const uint8_t *p, uint64_t count)
{
  for (uint64_t i = 0; i < count; ++i)
    if (p[i]) return false;
  return true;
}

// Called under the block driver's attachment lock, before I/O to Data.
// The board has exclusively opened the validated macos window. The staging
// area has at least two pages. The legacy reset path is never invoked.
template <class Store, class Check>
persist::Open attach(persist::Overlay &overlay, Store &store, const Request &r,
                     const uint8_t *seed, const uint8_t *expected, uint8_t *bits,
                     uint8_t *stage, Check check)
{
  using persist::Open;
  constexpr uint32_t block = persist::kBlock;
  if (!bits || !stage || !expected || !seed || overlay.active || r.reset ||
      r.os != 73 || r.mode != 2 || r.reserveMiB != 1024 || r.create > 1 ||
      !r.gptValid || r.first != kFirst || r.pages != kPages ||
      persist::bitmapBlocks(r.pages) != kBitmap || memcmp(seed, expected, 32))
    return Open::Failed;

  if (!store.read(0, 1, stage)) return Open::Failed;
  if (!zero(stage, block)) {
    if (persist::checkHeader(stage, r.pages, seed, nullptr)) return Open::Kept;
    return overlay.open(store, r.pages, seed, false, bits, false);
  }
  if (!r.create) return Open::Kept;

  // Both scans must see an entirely empty bitmap and a still-empty header.
  // Keep a changed window untouched even if the header magic is absent.
  for (unsigned pass = 0; pass != 2; ++pass) {
    if (!store.read(1, kBitmap, bits)) return Open::Failed;
    if (!zero(bits, uint64_t(kBitmap) * block)) return Open::Kept;
    if (!store.read(0, 1, stage)) return Open::Failed;
    if (!zero(stage, block)) return Open::Kept;
  }
  if (!check()) return Open::Failed;

  // The bitmap is already zero. Only write block zero and read it back.
  persist::encodeHeader(stage, r.pages, seed, 1);
  if (!store.write(0, 1, stage) || !store.sync() ||
      !store.read(0, 1, stage + block) || memcmp(stage, stage + block, block) ||
      !check()) return Open::Failed;
  if (overlay.open(store, r.pages, seed, false, bits, false) != Open::Resumed ||
      overlay.generation != 1 || overlay.present != 0) {
    overlay.active = false;
    return Open::Failed;
  }
  return Open::Fresh;
}
} // namespace shengMacData
