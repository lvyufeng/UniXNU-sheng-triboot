# macOS scan probe

Build on the development Mac with Xcode.

```sh
clang -arch arm64 -Wall -Wextra -Werror -fobjc-arc -framework Foundation -framework CoreWLAN probe.m -o /tmp/sheng-probe
clang -Wall -Wextra -Werror -fsanitize=address,undefined test_candidate.c -o /tmp/sheng-check
/tmp/sheng-check
```

On the tablet, run the probe as the logged-in account with the preferred network name as its first argument. Append `all` for a wildcard scan. A useful comparison is wildcard, named, wildcard, spaced at least three seconds apart. A scan can briefly occupy the radio. The probe never requests association or handles passwords.

When profile_visible or visible is zero, CoreWLAN withheld the SSID. A zero exact match does not prove the profile is absent. The eligibility field models a disconnected interface. Do not infer actual association from it.

Record the boot tag, SSH reachability before and after login, driver scan counts, and any manual intervention. Keep network names and account credentials out of evidence.
