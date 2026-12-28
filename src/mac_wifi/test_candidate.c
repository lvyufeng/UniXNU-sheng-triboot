// SPDX-License-Identifier: BSD-2-Clause-Patent
#include "candidate.h"
#include <assert.h>
#include <stdio.h>

int main(void) {
    int tests = 0;
    for (unsigned bits = 0; bits < 128; bits++) {
        for (int channel = -1; channel <= 165; channel++) {
            struct Candidate c = {bits & 1, bits & 2, bits & 4, bits & 8,
                                  bits & 16, bits & 32, bits & 64, channel};
            assert(suitable(c) == (bits == 115 && channel > 0 && channel < 14));
            tests++;
        }
    }
    printf("%d candidate checks passed\n", tests);
}
