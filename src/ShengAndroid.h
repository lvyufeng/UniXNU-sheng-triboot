// SPDX-License-Identifier: BSD-2-Clause-Patent
// Only for a sheng firmware paired with the PIANO-UEFI-SEL1 selector.
static int ShengRequestAndroid (void)
{
  unsigned next;
  u8 old, back;
  if (!spmi_ok ()) return 0;
  struct apid channel = spmi_find (PIANO_BOOTFLAG_PPID);
  if (channel.apid < 0 || channel.owner != 0 ||
      spmi_read8 (channel.apid, PIANO_BOOTFLAG_OFFSET, &old) ||
      piano_bootflag_apply (old, PIANO_REQ_ONCE_ANDROID, &next)) return 0;
  if (old != next && spmi_write8 (channel, PIANO_BOOTFLAG_OFFSET, (u8)next)) return 0;
  return !spmi_read8 (channel.apid, PIANO_BOOTFLAG_OFFSET, &back) && back == next;
}
