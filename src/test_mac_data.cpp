// SPDX-License-Identifier: BSD-2-Clause-Patent
// Use the actual RamBlock overlay implementation and a sparse memory-only UFS model.
#include "ShengMacData.h"
#include "ShengMacSeed.h"
#include <cassert>
#include <cstdio>
#include <map>
#include <vector>

using namespace shengMacData;
using persist::kBlock;
using persist::Open;
using persist::Overlay;
using Bytes = std::vector<uint8_t>;
static constexpr Request normal = {73, 2, 1024, 1, false, true, kFirst, kPages};
static constexpr size_t metaBytes = (kBitmap + 1) * kBlock;

struct Model {
  Bytes metadata = Bytes(metaBytes);
  Bytes bits = Bytes(kBitmap * kBlock);
  Bytes stage = Bytes(2 * kBlock);
  std::map<uint64_t, Bytes> data;
  unsigned reads = 0, writes = 0, syncs = 0, checks = 0;
  unsigned failRead = 0, mutateHeader = 0, mutateBits = 0, failCheck = 0;
  bool failWrite = false, failSync = false, torn = false, creating = true;
  bool read(uint64_t pos, uint32_t n, void *dst) {
    assert(n && pos + n <= persist::windowBlocks(kPages));
    if (++reads == failRead) return false;
    if (reads == mutateHeader) metadata[kBlock - 1] = 0x81;
    if (reads == mutateBits) metadata.back() = 0x40;
    if (pos <= kBitmap) {
      assert(pos + n <= 1 + kBitmap);
      memcpy(dst, metadata.data() + pos * kBlock, n * kBlock);
    } else {
      assert(n == 1 && data.count(pos));
      memcpy(dst, data.at(pos).data(), kBlock);
    }
    return true;
  }
  bool write(uint64_t pos, uint32_t n, const void *src) {
    assert(n == 1 && kFirst + pos + n <= kReserveStart);
    ++writes;
    if (creating) {
      assert(writes == 1 && pos == 0 && checks == 1 && reads == 5);
      assert(zero(metadata.data(), metaBytes));
    }
    if (failWrite) return false;
    if (pos <= kBitmap) {
      memcpy(metadata.data() + kBlock * pos, src, torn ? 28 : kBlock);
    } else {
      data[pos] = Bytes(kBlock);
      memcpy(data[pos].data(), src, kBlock);
    }
    return true;
  }
  bool sync() { ++syncs; return !failSync; }
  Open boot(Overlay &o, Request req = normal, const uint8_t *seed = kShengMacSeed) {
    return attach(o, *this, req, seed, kShengMacSeed, bits.data(), stage.data(),
                  [this] { return ++checks != failCheck; });
  }
};

static void rejection() {
  Model store;
  Overlay o;
  auto reject = [&](Request bad) {
    assert(store.boot(o, bad) == Open::Failed);
    assert(!o.active && !store.reads && !store.writes && !store.syncs);
  };
  auto q = normal;
  q.os = 27; reject(q);
  q = normal; q.mode = 0; reject(q);
  q = normal; q.mode = 1; reject(q);
  q = normal; q.mode = 3; reject(q);
  q = normal; q.reserveMiB = 32; reject(q);
  q = normal; q.reset = true; reject(q);
  q = normal; q.gptValid = false; reject(q);
  q = normal; q.create = 2; reject(q);
  q = normal; ++q.first; reject(q);
  q = normal; --q.first; reject(q);
  q = normal; q.first = 134011975; reject(q);
  q = normal; q.pages = 215ULL << 18; reject(q);
  q = normal; --q.pages; reject(q);
  uint8_t other[32];
  memcpy(other, kShengMacSeed, 32);
  other[31] ^= 1;
  assert(store.boot(o, normal, other) == Open::Failed);
  assert(!store.reads && !store.writes);
  q = normal; q.create = 0;
  assert(store.boot(o, q) == Open::Kept);
  assert(!o.active && !store.writes);
  for (size_t i : {size_t(0), size_t(63), size_t(kBlock-1), size_t(kBlock),
                   size_t(kBlock+1), metaBytes / 2, metaBytes-1}) {
    store.metadata[i] = 0x7f;
    assert(store.boot(o) == Open::Kept);
    assert(!o.active && !store.writes && store.metadata[i] == 0x7f);
    store.metadata[i] = 0;
  }
  for (unsigned mode = 0; mode < 3; ++mode) {
    persist::encodeHeader(store.metadata.data(), kPages + (mode == 1),
                          mode == 0 ? other : kShengMacSeed, 9);
    if (mode == 2) store.metadata[60] ^= 1;
    Bytes before = store.metadata;
    assert(store.boot(o) == Open::Kept);
    assert(!o.active && !store.writes && before == store.metadata);
  }
  puts("PASS wrong OS, mode, reserve, reset, seed, geometry, GPT, header and bitmap");
}

static void failures() {
  for (unsigned n : {1U,2U,3U,4U,5U,6U,7U,8U,847U,kBitmap+7U}) {
    Model s;
    Overlay o;
    s.failRead = n;
    assert(s.boot(o) == Open::Failed && !o.active);
    assert(s.writes == (n > 5 ? 1U : 0U));
  }
  for (unsigned type = 0; type < 7; ++type) {
    Model s;
    Overlay o;
    s.failCheck = type == 0 ? 1 : type == 1 ? 2 : 0;
    s.mutateHeader = type == 2 ? 5 : 0;
    s.mutateBits = type == 3 ? 4 : 0;
    s.failWrite = type == 4;
    s.failSync = type == 5;
    s.torn = type == 6;
    auto state = s.boot(o);
    assert((state == Open::Kept || state == Open::Failed) && !o.active);
    assert(s.writes == (type == 1 || type >= 4 ? 1U : 0U));
    if (s.torn) {
      auto before = s.metadata;
      Overlay retry;
      assert(s.boot(retry) == Open::Kept && !retry.active);
      assert(s.writes == 1 && s.metadata == before);
    }
  }
  puts("PASS read, write, flush, torn header, GPT recheck and changing metadata");
}

static void boots() {
  Model s;
  Overlay first;
  assert(s.boot(first) == Open::Fresh && first.active && !first.readOnly);
  assert(s.writes == 1 && s.syncs == 1 && s.checks == 2 && !first.present);
  assert(first.generation == 1 && zero(s.metadata.data() + kBlock, metaBytes - kBlock));
  s.creating = false;
  Bytes page(kBlock, 0);
  std::vector<uint64_t> indices = {0, 1, 32767, 32768, kPages - 1};
  for (size_t i = 0; i < indices.size(); ++i) {
    memset(page.data(), int(i + 1), kBlock);
    assert(first.writePage(s, indices[i], page.data()));
  }
  assert(!first.writePage(s, kPages, page.data()));
  assert(first.present == indices.size() && s.data.size() == indices.size());
  auto writes = s.writes;
  auto before = s.metadata;
  for (unsigned i : {1U, 0U, 2U}) {
    Overlay next;
    auto request = normal;
    request.create = i;
    Open state = i == 2 ? next.open(s, kPages, kShengMacSeed, false, s.bits.data(), false)
                        : s.boot(next, request);
    assert(state == Open::Resumed && next.active && next.present == indices.size());
    assert(next.generation == 1 && s.writes == writes && before == s.metadata);
    for (size_t j = 0; j < indices.size(); ++j) {
      assert(next.has(indices[j]));
      assert(s.read(persist::pageBlock(kPages, indices[j]), 1, page.data()));
      assert(page == Bytes(kBlock, uint8_t(j + 1)));
    }
    assert(!next.has(2) && !next.has(kPages - 2));
  }
  puts("PASS 210 GiB create, boundary writes, two guarded reopens and original driver");
}

int main() {
  assert(persist::windowBlocks(kPages) == 55051921);
  assert(persist::pageBlock(kPages, kPages - 1) + kFirst + 1 == kReserveStart);
  rejection();
  failures();
  boots();
}
