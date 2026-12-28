// SPDX-License-Identifier: BSD-2-Clause-Patent
// Parse the two compiled descriptors with the OS profile's IOHIDFamily sources.
// No device is opened and no input is sent to the host.
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "IOHIDDescriptorParser.h"

static void check(uint8_t *desc, size_t size, int layout) {
    HIDPreparsedDataRef data = NULL;
    HIDCapabilities caps = {0};
    assert(HIDOpenReportDescriptor(desc, size, &data, 0) == 0 && data);
    assert(HIDGetCapabilities(data, &caps) == 0);
    assert(caps.usagePage == 1 && caps.usage == 6);
    assert(caps.inputReportByteLength == 9 && caps.outputReportByteLength == 2);
    // This parser counts the report ID byte even without feature fields.
    assert(caps.featureReportByteLength == (layout ? 2u : 1u));
    assert(caps.numberFeatureValueCaps == (layout ? 1u : 0u));
    if (layout) {
        uint8_t report[] = {8, 1};
        SInt32 value = 0;
        assert(HIDGetUsageValue(kHIDFeatureReport, 0x0c, 0, 0x2c3,
                                &value, data, report, sizeof report) == 0);
        assert(value == 1);
    }
    assert(HIDCloseReportDescriptor(data) == 0);
}

int main(void) {
    uint8_t original[90], candidate[113];
    assert(fread(original, 1, sizeof original, stdin) == sizeof original);
    assert(fread(candidate, 1, sizeof candidate, stdin) == sizeof candidate);
    assert(getchar() == EOF && !ferror(stdin));
    assert(memcmp(original, candidate, 64) == 0);
    assert(memcmp(original + 64, candidate + 87, sizeof original - 64) == 0);
    check(original, sizeof original, 0);
    check(candidate, sizeof candidate, 1);
    puts("PASS IOHIDFamily layout 101, unchanged keyboard input and LED output sizes");
    return 0;
}
