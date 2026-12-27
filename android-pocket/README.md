# Trinity Pocket Large 1.4

Android 8–15 companion for Aman's existing Trinity Momentum account. Original
1×1 widget layout, original logo, enlarged scale (1.12× and −4dp translation),
same package `in.trinity.pocket.large`, version code 5. Separate from web app,
Telegram, trading executor and original launcher shortcut.

## Setup and preferences

Install a correctly signed APK, open Trinity Pocket Large, connect using your
usual HTTPS Trinity URL and sign in as Aman. Choose Add to home screen, or
long-press Home → Widgets → Trinity Pocket Large. Tap the widget to open the
dashboard. Open the companion (not the dashboard shortcut) → Widget settings
to select frames and 3, 5 or 10 seconds; 3 seconds is the default. The launcher
flips pre-rendered cached frames, independent from network refresh. Some
launchers suspend widget animations; exact timing is not guaranteed.

Defaults: logo, TODAY (actual account daily return), separate frames for
confirmed open holdings, BREADTH, HEALTH, TOTAL (cash-flow-adjusted since
inception), and GIFT NIFTY when the existing provider supplies an off-hours
quote. EMA warning priority is on: confirmed close breaks or current provisional
EMA touches/breaks alternate with normal faces. EMA warnings are informational,
never a trade instruction. Optional PF preserves the old value-weighted daily
holdings-only basket (excluding cash, fees and realized trades). Grey dots are
unfilled/unknown slots; red means below/touch or confirmed break; green means
above the active EMA. Health follows actual open holdings, not watchlists.

TODAY/TOTAL follow the ledger's start-of-day flow convention and verified
close curve, not an average of stock returns. Date/time labels are IST and
indicate the quote/close used, not the display time. Unavailable values show
a dash; unverified EMA readings are grey. A dated prior close is not today's
live return. GIFT is omitted if the upstream feed has no qualifying quote;
this backend does not serve GIFT during the regular NSE session.

## Privacy and refresh

All requests are read-only with the existing isolated Aman session. No
credentials, account data or signing keys are in this source. No watchlist,
recommendations or simulated positions in native holding frames. Cache is in
memory and rendered to the launcher; anyone seeing the screen can see it.
Privacy/disconnect immediately clear widget data and suppress late responses.
Default Android JobScheduler refresh ~15 minutes, which Android can defer.
Manual Refresh now and the original opt-in 1-minute foreground sync for up
to two hours remain. Rotation causes no requests. A previously rendered
frame can remain on a launcher until refresh; its timestamp is authoritative.

## Build and checks

JDK 21, zip, Android SDK platform 35, build-tools 35.0.0. Export
ANDROID_HOME, KEYSTORE, STORE_PASSWORD, then run `bash build.sh`.
The filename is Trinity-Pocket.apk; ID is the Large variant. To update the
previous installed Large APK without reinstalling, the original signing key
is required. Do not commit signing secrets. The CI-generated smoke-test APK
uses a temporary key, is not an in-place upgrade, and is not a production
release.

Logic tests (org.json 20240303) cover existing portfolio math and new account
returns, EMA switch/close priority, stale/coverage guards, GIFT, selection and
privacy. The Android CI workflow compiles, verifies the temporary APK and
smoke-tests app launch/provider registration on Android 15. Actual rotation
and clock/size on the intended phone launcher require device verification.
Web backend uses existing read-only endpoints; no server deployment or
production credentials change is required.

## Dashboard widget (1.4)

Choose **Add dashboard widget** in the companion or long-press Home → Widgets →
Trinity Pocket Dashboard (2×2 default). The existing 1×1 classic widget and
its settings remain available. Both share a single cached account refresh,
sign-in, privacy switch, and scheduler. The dashboard shows TODAY, TOTAL,
BREADTH, three health dots with their source timestamp, up to three holdings,
EMA alerts, and GIFT NIFTY when available. The header's LIVE indicates the
snapshot was live when drawn; the synced timestamp is authoritative. Dates
rather than live times expose prior closing data. A red breadth reading means
below 50%, matching the iOS companion. The new default is a compact 2×2 allocation; launcher-provided dimensions drive a square or tall rendering. Larger wide allocations retain the original wide arrangement. Existing placed widgets may need a one-time long-press and resize, or remove/re-add only the dashboard widget (not the app). Actual cell sizes depend on the launcher. Refresh fetches data; Android requires a same-signature package upgrade to change native layout. No updater downloads executable code from the dashboard.

## Permanent release signing and updates

- Distribution branch: `trinity-pocket-release`. Release job runs only on a push to this branch, not on a pull request. Keep the signing environment limited to this branch. Review every source change before pushing it there.
- Environment `trinity-pocket-release`: encrypted secrets `POCKET_KEYSTORE_B64` and `POCKET_KEYSTORE_PASSWORD`; variable `POCKET_CERT_SHA256` (public signing certificate fingerprint, lowercase hex, no colons). Do not add private keys, passwords or base64 keys to source, artifacts, chat or logs. Use a secure offline backup outside GitHub if available; GitHub secrets cannot be read back.
- Signed release workflow verifies the package and signing certificate before publishing only the APK and SHA-256 checksum. The certificate must match every previous permanent release. Never replace the key to resolve a build failure. Increase versionCode and versionName for every release. Tags are `trinity-pocket-build-<versionCode>`.
- Open the companion and tap **Check app update**. The app reads public release metadata from the specific GitHub repository, without sending account credentials. It offers only a newer stable release with the exact expected APK asset. Android's installer validates the signature and prompts for confirmation. It cannot silently install updates. Widget data refresh remains independent.
- First installation signed by the permanent key may require removal of the earlier temporary-key build; it resets local login/settings once. All future upgrades signed with the same key retain the package and app data.
