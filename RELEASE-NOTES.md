# gtok-lite v1.0.4 (Standalone Dylib · 100% Tiếng Việt)

## v1.0.4 — Standalone `GTok-lite.dylib` only + 100% Native Vietnamese UI + Cross-Version Stability

### 1. Standalone Dylib-Only Release (No IPA)
- Drops the 505 MB `.ipa` repack and ships **only `GTok-lite.dylib`** (`18.9 MB`) + `GTok-lite.dylib.sha256`.
- Built for direct injection into **App Store TikTok** (oldest to newest versions) via **TrollFools** (inject once, then you can uninstall TrollFools; keeps Apple's native `increased-memory-limit` and `extended-virtual-addressing` entitlements so 3 GB RAM iPhones stop crashing mid-scroll with `VM - Fault hit memory shortage`, with no 7-day signing limit and no TrollStore Error 175).
- Standalone Mach-O (`arm64`, minOS 14.0) with **zero** CydiaSubstrate / ElleKit / external bundle dependencies, signed cleanly with **Procursus `ldid -S`**.

### 2. 100% Native Vietnamese UI by Default (Zero Google Translate)
- Translated **all 1,261 UI strings** (`1,253` Russian UI `CFString`s + `8` English language-UI `CFString`s) into clean, natural Vietnamese TikTok terminology (`vi_locale.json`), embedded directly as UTF-16LE in dead Go `__TEXT.__text` space (`82 KB`).
- Verified **100% printf/ObjC format-specifier parity** (`%@`, `%ld`, `%lu`, `%lld`, `%d`, `%.0f`, `%.1f`, `%%`) on every single string and **0 remaining untranslated Cyrillic UI strings**.
- Patched `GTokLocalize(NSString*)` directly to `B _objc_retainAutoreleaseReturnValue` (exact ARM64 ARC fast-path return — zero dictionary lookup overhead, zero `translate.googleapis.com` network calls).
- Permanently locked language to native **Tiếng Việt** (`GTokCurrentLanguage() == 0`, `GTokLanguageWasChosen() == 1`, `GTokSelectedCustomLanguageCode() == nil`, `GTokSetLanguage`/`GTokSelectCustomLanguage` → `RET`), automatically clearing/ignoring any old Google Translate preference saved in `NSUserDefaults`.

### 3. Cross-Version TikTok & Low-RAM Stability Improvements (38 CUT installers)
- Added `GTokInstallFeedActionSideHooks` (leftover from already-cut `InterfaceCustomizationHooks`) and `GTokInstallRecordSettingsHooks` (removed `VEAdaptivePerfManager` hooks that disabled A10 thermal/RAM throttling and used version-sensitive camera internals) to CUT.
- Verified zero kept hooks call `mprotect`/`vm_protect` or hardcode `MusicallyCore` offsets — all kept hooks resolve ObjC classes/selectors dynamically and safely no-op if a class changes on older/newer TikTok versions.
- Keeps **all core tweaks**: `AppIdentity` (login fix), Downloads (video no-watermark / audio / cover / story / slideshow / audio-comment), OfflineVideo, Anti-recall (deleted messages), ChatLock, AppLock, GhostMode, InboxReadAll, Confirmation, CrashGuard, StoryAutoAdvance, AdBlocker, AdSkipper, ProfileAdHooks, Font, OpenInSafari, BlockedProfile, CopyrightSound, AdvancedFeature, FeedNavigation, NewTabBar, AudioComment, CommentRepost, PhotoAndWallpaper, CustomVoiceUpload, plus TikTok's native Comment Auto-Translate & DM Translation.
- All **106,815 `LC_DYLD_CHAINED_FIXUPS` pointers** across all 180 pages verified 100% intact (0 errors, 0 orphans).

---

# gtok-lite v1.0.3 (TikTok 47.6.0)

- Restored `GTokInstallAppIdentityHooks` + `GTokInstallAppIdentityHooksAtLaunch` (CUT → KEEP) to fix sideloaded login error *"You are visiting our service too frequently"*.

# gtok-lite v1.0.2 (TikTok 47.6.0)

- Fixed `LC_DYLD_CHAINED_FIXUPS` corruption (592 un-rebased pointers in `patch_tabs`), 6 tail-call `B -> NOP` fallthrough crashes, disabled embedded Go runtime (`__init_offsets[0]` + 11 `_ggxray_*` stubs), cut `GTokInstallABActivatorHooks`, and switched to Procursus `ldid -S`.
