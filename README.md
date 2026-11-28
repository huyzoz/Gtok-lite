# gtok-lite v1.0.4 (Standalone Dylib · 100% Tiếng Việt)

A lightweight, crash-fixed, **100% native Vietnamese** standalone `GTok-lite.dylib`
built from **gtok 2.6.1** for injection into **App Store TikTok** (oldest to newest
versions) via **TrollFools** (or any dylib injector), designed for low-RAM devices
like iPhone 7 Plus (A10, 3 GB RAM, iOS 15.8.8).

## Why Standalone Dylib (v1.0.4) instead of IPA

- **Zero OOM crashes from stripped entitlements:** Free Apple ID sideloading
  (`iLoader`/`Sideloadly`/`AltStore`) strips Apple's `increased-memory-limit` and
  `extended-virtual-addressing` entitlements, causing TikTok to hit `SIGSEGV` inside
  `AutoreleasePoolPage` (`VM - Fault hit memory shortage`) after a few minutes of scrolling.
  Injecting `GTok-lite.dylib` into **App Store TikTok** preserves Apple's original
  entitlements and login trust.
- **No TrollStore Error 175 & no 7-day signing limit:** Never runs `ldid -s` on the
  896 MB `MusicallyCore` binary. Inject `GTok-lite.dylib` (18.9 MB) into App Store
  TikTok with TrollFools, then optionally uninstall TrollFools — the tweak stays
  permanently injected!
- **Cross-version TikTok compatibility:** Every kept hook resolves TikTok classes and
  selectors dynamically at runtime (`NSClassFromString` / `objc_getClass` /
  `class_copyMethodList`), with zero hardcoded binary offsets and zero `mprotect`/`vm_protect`
  code patching.
- **Standalone:** Zero external dependencies (no CydiaSubstrate, no ElleKit, no bundle).

## 100% Native Vietnamese UI (Zero Google Translate)

- All **1,261 UI strings** (`1,253` Russian UI `CFString`s + `8` English language-UI
  `CFString`s) are translated into natural Vietnamese in [`vi_locale.json`](vi_locale.json)
  and embedded directly into the dead Go `__TEXT.__text` space (`82 KB` UTF-16LE).
- `GTokLocalize(NSString*)` is patched directly to `B _objc_retainAutoreleaseReturnValue`
  (zero dictionary lookups, zero `translate.googleapis.com` calls).
- Language is permanently locked to native **Tiếng Việt** (`GTokCurrentLanguage() == 0`,
  `GTokLanguageWasChosen() == 1`, `GTokSelectedCustomLanguageCode() == nil`).

## What is cut (38 installers + Go runtime)

- **Embedded Go runtime (`ggxray`) + VLESS proxy** — completely disabled (`0` Go threads).
- **ABActivator** (`AWEABTestManager` / `IESLiveSettingsImpl` Liquid Glass & HideFilms hook).
- **RecordSettings** (`VEAdaptivePerfManager` — keeps A10 thermal/RAM throttling intact & avoids version-fragile camera hooks).
- **FeedActionSide** (leftover from InterfaceCustomization).
- **MediaFeatureHooks**, **Region**, **NickBadge / AppBadge**, **AnonStory**.
- All decoration: VisualDecoration, TabBarGlass, MotionCues, SquareAvatar,
  FrontFlash, AccentColor, InterfaceCustomization, TabBarOrganizer,
  DecorProfile*, DecorLeakGuards, ProfileBackground.
- Feed filters (Date, Film, Repost, Duration, Keyword, Author, Country, Popularity)
  + FeedElementHider + LiveFeedHider + LiveButtonHider.
- Trackers/extras: OnlineTracker, MessageTimes, CommentTools, CommentSearch,
  CommentMediaBan, StreakKeeper, StreakVisual, SuggestedAccountHider.

## What is kept (core tweaks intact)

**AppIdentity** (login stability), Downloads (feed / story / download button / audio-comment /
slideshow multi-photo), OfflineVideo, Anti-recall (deleted messages), ChatLock, AppLock,
GhostMode, InboxReadAll, Settings, Confirmation, CrashGuard, StoryAutoAdvance,
AdBlocker, AdSkipper, ProfileAdHooks, Font, OpenInSafari, BlockedProfile, CopyrightSound,
AdvancedFeature, FeedNavigation, NewTabBar, AudioComment, CommentRepost,
PhotoAndWallpaper, CustomVoiceUpload — and **TikTok native translation** (comment auto-translate
+ DM translation).

## Build & Verification

Run from GitHub Actions (`workflow_dispatch`). CI downloads and SHA-256-verifies the
original base IPA (`ffc093540364efed367e99875794013d8273308bf585e122fb6f63c3c426e3cb`),
extracts **only `GTok.dylib`**, patches with `patch.py` + `vi_locale.json`, signs with
**Procursus `ldid -S`**, runs `patch.py --check` (verifying all 38 CUT `RET`s, Go kill,
1,261 Vietnamese `CFString`s, 0 remaining Cyrillic UI strings, and all **106,815
`LC_DYLD_CHAINED_FIXUPS` pointers** with 0 errors), and publishes **`GTok-lite.dylib`**
and **`GTok-lite.dylib.sha256`**. No binaries are stored in this repository.
