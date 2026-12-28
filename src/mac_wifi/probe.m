// SPDX-License-Identifier: BSD-2-Clause-Patent
#import <CoreWLAN/CoreWLAN.h>
#import <Foundation/Foundation.h>
#include "candidate.h"
#include <stdio.h>

int main(int argc, const char **argv) {
    @autoreleasepool {
        if (argc != 2 && argc != 3) return 2;
        NSData *wanted = [[NSString stringWithUTF8String:argv[1]]
            dataUsingEncoding:NSUTF8StringEncoding];
        if (!wanted.length || wanted.length > 32) return 2;
        CWInterface *iface = [CWWiFiClient.sharedWiFiClient interfaceWithName:@"en0"];
        printf("wifi=%d power=%d channel=%ld\n", !!iface, iface.powerOn,
               (long)iface.wlanChannel.channelNumber);
        if (!iface.powerOn) return 3;
        CWConfiguration *config = iface.configuration;
        BOOL saved = NO;
        for (CWNetworkProfile *p in config.networkProfiles) {
            printf("profile_visible=%d\n", p.ssidData.length > 0);
            if ([p.ssidData isEqual:wanted]) saved = YES;
        }
        printf("configuration=%d profiles=%lu saved=%d\n", !!config,
               (unsigned long)config.networkProfiles.count, saved);
        NSError *err = nil;
        NSSet *results = [iface scanForNetworksWithSSID:(argc == 3 ? nil : wanted) error:&err];
        printf("scan=%lu code=%ld\n", (unsigned long)results.count, (long)err.code);
        NSUInteger b2 = 0, b5 = 0;
        for (CWNetwork *ap in results) {
            b2 += ap.wlanChannel.channelBand == kCWChannelBand2GHz;
            b5 += ap.wlanChannel.channelBand == kCWChannelBand5GHz;
            if (argc == 3) continue;
            // Model an offline interface. This probe never requests association.
            struct Candidate c = {true, saved, false, false,
                [ap.ssidData isEqual:wanted], [ap supportsSecurity:kCWSecurityWPA2Personal],
                ap.wlanChannel.channelBand == kCWChannelBand2GHz,
                (int)ap.wlanChannel.channelNumber};
            printf("visible=%d channel=%d exact=%d personal=%d eligible_if_offline=%d\n",
                   ap.ssidData.length > 0, c.channel, c.exact_ssid, c.wpa2_personal, suitable(c));
        }
        printf("scan_2g=%lu scan_5g=%lu\n", (unsigned long)b2, (unsigned long)b5);
        return err ? 4 : 0;
    }
}
