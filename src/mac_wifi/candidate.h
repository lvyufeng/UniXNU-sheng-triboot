// SPDX-License-Identifier: BSD-2-Clause-Patent
#pragma once
#include <stdbool.h>

struct Candidate {
    bool radio_on;
    bool saved;
    bool associated;
    bool has_ip;
    bool exact_ssid;
    bool wpa2_personal;
    bool band_2ghz;
    int channel;
};

// A known network can have the same name on both radios.
static inline bool suitable(struct Candidate c) {
    return c.radio_on && c.saved && !c.associated && !c.has_ip &&
           c.exact_ssid && c.wpa2_personal && c.band_2ghz &&
           c.channel >= 1 && c.channel <= 13;
}
