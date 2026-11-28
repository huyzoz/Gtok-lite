# gtok-lite v1.0.2

A light, crash-fixed build of **gtok 2.6.1** (TikTok 47.6.0 mod) for low-RAM devices
(iPhone 7 Plus, A10 + 3 GB RAM, iOS 15.8.8).

## Why lite (and what v1.0.2 fixed)

Full gtok 2.6.1 crashes on heavy scrolling on 3 GB RAM devices: TikTok's allocator
throws an uncaught `std::bad_alloc` (OOM abort) after ~23 minutes — heap 1.3 GB,
total VM 4.4 GB — pushed over the edge by GTok's hundreds of swizzled hooks,
embedded Go runtime (`ggxray`), and high wakeup rate (209–263 wakeups/s vs 150 limit).

In addition, REA reverse engineering of `v1.0.0`/`v1.0.1` uncovered **two fatal
instant-crash bugs** introduced by the original `patch.py` and fixed in **v1.0.2**:
1. **Chained-fixup corruption in `patch_tabs`:** swapping `TABMAP_TABLE` structs in
   `__DATA_CONST` broke `LC_DYLD_CHAINED_FIXUPS` on page 2 (`0xef6440` integer `0x26`),
   leaving **592 pointers un-rebased/un-bound** at launch.
2. **Tail-call `B -> NOP` fallthrough crashes:** NOPing ARM64 `B` tail-calls at
   `0x65fe48` and `0x6601ac` (5-second recurring timer) caused execution to fall straight
   into `0x65fe4c` and `__Block_byref_object_copy_` (`0x6601b0`) -> instant `EXC_BAD_ACCESS`.
3. **Go runtime still booting at launch:** `__init_offsets[0]` (`0x896b0`) still spawned
   6+ Go OS threads, `sysmon`, GC workers, signal handlers, and 33 MB `__noptrbss`.
   v1.0.2 disables `0x896b0` (`RET`) and safely stubs all 11 `_ggxray_*` C entrypoints.
4. **Hot-path A/B hook removed:** `GTokInstallABActivatorHooks` (Liquid Glass + HideFilms
   only, hooked onto `AWEABTestManager` / `IESLiveSettingsImpl`) is now also cut.

Full reverse-engineering report: [`RE-FINDINGS-GTOK-2.6.1.md`](RE-FINDINGS-GTOK-2.6.1.md).

## What is cut (38 installers + Go runtime)

- **Embedded Go runtime (`ggxray`) + VLESS proxy** — completely disabled at load (`0` Go threads).
- **ABActivator** (`AWEABTestManager` / `IESLiveSettingsImpl` Liquid Glass & HideFilms hook).
- **AppIdentity**, **MediaFeatureHooks** (playback speed / background audio / subtitles / gestures).
- **Region**, **NickBadge / AppBadge**, **AnonStory**.
- All decoration: VisualDecoration, TabBarGlass, MotionCues, SquareAvatar,
  FrontFlash, AccentColor, InterfaceCustomization, TabBarOrganizer,
  DecorProfile*, DecorLeakGuards, ProfileBackground.
- Feed filters (Date, Film, Repost, Duration, Keyword, Author, Country, Popularity)
  + FeedElementHider + LiveFeedHider + LiveButtonHider.
- Trackers/extras: OnlineTracker, MessageTimes, CommentTools, CommentSearch,
  CommentMediaBan, StreakKeeper, StreakVisual, SuggestedAccountHider.

## What is kept (core tweaks intact)

Downloads (feed / story / download button / audio-comment), OfflineVideo, anti-recall
(deleted messages), ChatLock, AppLock, GhostMode, InboxReadAll, Settings,
Confirmation, CrashGuard, StoryAutoAdvance, AdBlocker, AdSkipper, ProfileAdHooks,
RecordSettings, Font, OpenInSafari, BlockedProfile, CopyrightSound,
AdvancedFeature, FeedNavigation, NewTabBar, AudioComment, CommentRepost,
PhotoAndWallpaper, CustomVoiceUpload — and **translation** (comment auto-translate
+ DM translation).

## Settings UI

Only **Region and VPN** (tab 9, 100% cut) is hidden by updating `GROUP_TABLE[3]`
integers `(9, 2) -> (10, 1)` without touching any `TABMAP_TABLE` pointers.
**Feed and filters** (contains kept AdBlocker/AdSkipper) and **Appearance**
(contains kept Font/OLED) remain visible so all kept tweaks are configurable.

## Base integrity

The base is the **original gtok 2.6.1 IPA, byte-identical, never modified**.
CI downloads it from Google Drive and SHA-256-gates it before patching:

- Base: `gtok_2.6.1-base.ipa`, 505,731,257 bytes
- SHA-256: `ffc093540364efed367e99875794013d8273308bf585e122fb6f63c3c426e3cb`
- MD5: `3d6ed21dd1cc1bc4bb80308bff112da8`

## Build

`patch.py` patches 38 CUT installer entries to `RET`, disables Go's `__init_offsets[0]`
(`RET`), stubs all 11 `_ggxray_*` C entrypoints (`mov x0, #0; ret`), hides tab 9 safely,
and verifies all **106,815 `LC_DYLD_CHAINED_FIXUPS` pointers** (0 errors).
`scripts/build.sh` downloads & hash-gates the base, patches, fixes executable bits,
re-signs `GTok.dylib` with **Procursus `ldid -S`**, simulates TrollStore's `ldid -s` on
a copy of `TikTok.app`, repacks, re-verifies, and publishes release `v1.0.2`.

Run it from the Actions tab (`workflow_dispatch`). No binary is vendored in this repo.

## Install via TrollStore (avoiding Error 175)

Because TikTok's `MusicallyCore` binary is **896 MB** uncompressed, TrollStore's
`ldid -s` requires **~2.45 GB of peak temporary disk space** in `/var/tmp` (505 MB IPA +
978 MB extracted app + 930 MB `.ldid.*` temp copies). If your iPhone runs out of space
mid-copy, `ldid` aborts with **Error 175** (`ldid.cpp(2817): _assert(): target.sputn(data, writ) == writ`).

Before installing:
1. Uninstall the existing TikTok app first.
2. Ensure **at least 3.5–4.0 GB** of real free space in *Settings → General → iPhone Storage*
   (empty *Photos → Recently Deleted* and clean old IPAs in TrollStore/Files).
3. Install `GTok-lite-2.6.1.ipa` (`v1.0.2`) directly in TrollStore.
