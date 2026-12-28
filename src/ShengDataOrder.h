// SPDX-License-Identifier: BSD-2-Clause-Patent
#pragma once
#include <libkern/c++/OSBoolean.h>

// Give the 215 GiB iPadOS medium the first BSD disk number if it is ready.
// UFS has prepared its windows. Only this worker waits for the Data service.
// The normal UUID and provider checks still select each volume.
namespace shengDataOrder {
static bool requested (unsigned os, unsigned persist)
{
  return os == 27 && persist == 2;
}

static bool dataPublished ()
{
  OSDictionary *matching = IOService::serviceMatching ("IOMedia");
  if (!matching) return false;
  OSIterator *entries = IOService::getMatchingServices (matching);
  matching->release ();
  if (!entries) return false;
  bool ready = false;
  for (unsigned n = 0; n < 32 && !ready; ++n) {
    OSObject *object = entries->getNextObject ();
    if (!object) break;
    IOService *medium = OSDynamicCast (IOService, object);
    if (!medium || medium->isInactive ()) continue;
    IOService *storage = medium->getProvider ();
    IOService *parent = storage ? storage->getProvider () : nullptr;
    if (!parent || strcmp (parent->getMetaClass ()->getClassName (), "NativeRamBlock")) continue;
    OSString *name = OSDynamicCast (OSString, medium->getProperty (kIOBSDNameKey));
    OSNumber *bytes = OSDynamicCast (OSNumber, medium->getProperty ("Size"));
    ready = name && name->getLength () && bytes && bytes->unsigned64BitValue () == (215ULL << 30) &&
        medium->getProperty ("Whole") == kOSBooleanTrue && medium->getProperty ("Writable") == kOSBooleanTrue;
  }
  entries->release ();
  return ready;
}

template <class Operations> static unsigned waitForData (Operations &ops)
{
  for (unsigned n = 0; n < 50; ++n) {
    if (ops.ready ()) return n;
    ops.pause ();
  }
  return 50;
}

static void beforeRoots ()
{
  unsigned os = 0, persist = 0;
  if (!PE_parse_boot_argn ("sheng-os", &os, sizeof (os)) ||
      !PE_parse_boot_argn ("data-persist", &persist, sizeof (persist)) ||
      !requested (os, persist)) return;
  struct Probe {
    bool ready () { return dataPublished (); }
    void pause () { IOSleep (10); }
  } probe;
  unsigned polls = waitForData (probe);
  IOLog ("NativeUfs: sheng Data before roots ready=%u pauses=%u\n", polls < 50 ? 1u : 0u, polls);
}
}
