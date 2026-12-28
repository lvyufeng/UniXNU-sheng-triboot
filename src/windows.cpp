// SPDX-License-Identifier: BSD-2-Clause-Patent
// Real window selection code runs against mock host open calls.
struct { bool valid; uint64_t first, last, imageBytes; } gStoreGeometry;
struct { bool ready; } gHost = {true};
uint64_t gStoreRegionBlocks, gStoreRegionFirst, gLogRegionBlocks, gLogRegionFirst;
constexpr uint64_t kLogReserveBlocks=8192, kExportBlocks=65536;
uint64_t reserve=262144;
uint64_t reserveBlocks(){return reserve;}
unsigned storeMode(){return 2;}
unsigned logMode(){return 1;}
unsigned opens;
bool hostStoreOpen(uint64_t start,uint64_t n){
  assert(start>=gStoreGeometry.first+(gStoreGeometry.imageBytes/4096)+1024);
  assert(start+n==gStoreGeometry.last+1-reserve);
  ++opens; return true;
}
bool hostLogOpen(uint64_t start,uint64_t n){
  assert(start>=gStoreGeometry.last+1-reserve && start+n==gStoreGeometry.last+1);
  ++opens; return true;
}
#include "open.inc"
void windows(RootLayout l,uint64_t pages){
  uint64_t start,n,blocks=1+pages+(pages+32767)/32768;
  assert(!native_ufs_store_open(blocks,&start,nullptr));
  assert(!native_ufs_log_open(&start,&n,nullptr));
  gStoreGeometry={true,l.userdataFirst,l.userdataLast,l.imageBytes};
  assert(!native_ufs_store_open(blocks+1,&start,nullptr));
  reserve=0;
  assert(!native_ufs_store_open(blocks,&start,nullptr));
  assert(!native_ufs_log_open(&start,&n,nullptr));
  assert(!opens);
  reserve=262144;
  assert(native_ufs_store_open(blocks,&start,nullptr));
  assert(start==l.userdataLast+1-reserve-blocks);
  assert(native_ufs_log_open(&start,&n,nullptr));
  assert(n==8192 && start+n==l.userdataLast+1 && opens==2);
}
