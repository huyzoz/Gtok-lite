# gtok-lite v1.0.3 (TikTok 47.6.0)

## v1.0.3 — fix sideloaded login ("You are visiting our service too frequently")

- **Restored `GTokInstallAppIdentityHooks` + `GTokInstallAppIdentityHooksAtLaunch` (moved from CUT → KEEP):**
  When sideloading via PC/free Apple ID (iLoader / Sideloadly / AltStore / SideStore), Apple
  rewrites `CFBundleIdentifier` away from `com.zhiliaoapp.musically`. With `AppIdentityHooks`
  disabled in v1.0.0–v1.0.2, TikTok's login server rejected the mismatched bundle ID / sideload
  metadata with *"You are visiting our service too frequently"* (*"Bạn truy cập dịch vụ của chúng
  tôi quá thường xuyên"*). Restoring these 2 hooks fixes sideloaded login while keeping all 36
  heavy CUT installers, Go runtime kill, ABActivator cut, chained-fixup fix, and tail-call fix intact.
- Also uploads standalone signed `GTok-lite.dylib` alongside `GTok-lite-2.6.1.ipa` on the Release.

---

# gtok-lite v1.0.2 (TikTok 47.6.0)

## v1.0.2 — critical launch-crash fixes, full Go runtime kill & TrollStore CI verification

Deep REA (Reverse Engineer Anything) audit of `GTok-lite-2.6.1.ipa` (v1.0.1) and the
TrollStore Error 175 log uncovered **two fatal instant-crash bugs** in `patch.py` v1.0.0/v1.0.1,
**two major remaining RAM/CPU bottlenecks**, and the **true cause of TrollStore Error 175**:

### Critical Crash Fixes
1. **Fixed `LC_DYLD_CHAINED_FIXUPS` corruption (592 un-rebased pointers -> instant launch crash):**
   v1.0.0/v1.0.1 swapped 40-byte entries in `TABMAP_TABLE` (`0xef62a0`, inside `__DATA_CONST`
   page 2) without rewriting chained-fixup `next` strides. Swapping tab 9 ↔ tab 10 redirected
   `dyld` from `0xef6420` (`next=+32`) onto integer `0x26` at `0xef6440` and truncated the chain,
   leaving **592 pointers** (`0xef6430..0xef7fff`) un-rebased/un-bound.
   - **Fix:** Never swap `TABMAP_TABLE` pointers. Hide only Tab 9 (`Region+VPN`, the sole
     100%-CUT tab) by updating `GROUP_TABLE[3]` plain integers `(9, 2)` → `(10, 1)`.
     Also restores **Tab 1 (`Feed+filters`, containing kept AdBlocker & AdSkipper)** and
     **Tab 7 (`Appearance`, containing kept Font & OLED)** in Settings!
   - `patch.py` now walks and verifies **all 106,815 `LC_DYLD_CHAINED_FIXUPS` pointers** across
     all 180 pages (0 errors, 0 orphans).
2. **Fixed 6 tail-call `B -> NOP` fallthrough crashes (instant `EXC_BAD_ACCESS` at launch & 5s timer):**
   v1.0.0/v1.0.1 replaced ARM64 tail-call `B` (`0x05`) instructions after `ldp x29, x30, [sp], #16`
   with `NOP` (`0xD503201F`). Execution fell off function ends into unrelated code:
   - `0x65fe48` (launch `dispatch_async` callback `0x65fe38`) fell into `0x65fe4c`
   - `0x6601ac` (5-second recurring timer `0x66019c`) fell into `0x6601b0`
     (`__Block_byref_object_copy_` dereferencing garbage `[x1 + 40]` -> instant crash)
   - plus `0x7cf504`, `0x7cf508`, `0x71cc98`, `0x828ed4`.
   - **Fix:** Patch the **first instruction of each `void(void)` CUT installer to `RET` (`0xD65F03C0`)**
     instead of NOPing call sites. Direct `BL`, tail-call `B`, and indirect `BLR` all return cleanly.

### Memory / CPU / Mid-Scroll Stability Fixes (iPhone 7 Plus 3 GB RAM, iOS 15.8.8)
3. **Disabled the embedded Go runtime (`ggxray`) at startup:**
   v1.0.0/v1.0.1 only disabled VLESS routing hooks; Go's constructor `__TEXT.__init_offsets[0]`
   (`0x896b0` → `_rt0_arm64_darwin_lib`) still booted at launch, spawning 6+ permanent OS threads,
   `sysmon` wakeups, GC workers, `SIGSEGV`/`SIGURG` handlers, and touching 33 MB `__noptrbss`.
   - **Fix:** Patch `0x896b0` → `RET` and stub all 11 `_ggxray_*` C-bridge entrypoints to
     `mov x0, #0; ret` (prevents any deadlock on `_cgo_wait_runtime_init_done`).
4. **Cut `GTokInstallABActivatorHooks`:**
   REA confirmed it only hooks TikTok's hottest A/B lookup methods (`AWEABTestManager` &
   `IESLiveSettingsImpl`) to force Liquid Glass tab bar and HideFilms (both already CUT).

### TrollStore Error 175 (`ldid.cpp(2817): _assert(): target.sputn(data, writ) == writ`)
- Both v1.0.0 (`ldid -S`) and v1.0.1 (`codesign --remove-signature`) failed at the exact same
  `ldid.cpp(2817)` stream-copy assertion after ~6.3 s of `ldid -s Payload/TikTok.app`.
- Root cause: `ldid`'s `DiskFolder::Save` copies every Mach-O in `Frameworks/` (including
  **896 MB `MusicallyCore`**) to `.ldid.*` temp files in `/var/tmp` and holds all of them until
  `~DiskFolder()`. Peak `/var` space required during install is **~2.45 GB free** (505 MB IPA +
  978 MB extracted app + 930 MB `ldid` temp copies), hitting `ENOSPC` on low-storage devices.
- **CI Fix:** `scripts/build.sh` now strips & re-signs `GTok.dylib` with **Procursus `ldid -S`**
  (`ldid-procursus`), fixes `0755` executable bits on all 19 Mach-Os, and runs a **real
  `ldid -s` bundle-signing test** on a temp copy of `TikTok.app` in CI before publishing.
- **On-device install requirement:** Free **at least 3.5–4.0 GB** of real storage on iPhone
  (uninstall existing TikTok first + clear Photos "Recently Deleted" / TrollStore Inbox) before
  installing via TrollStore.

### Kept Tweaks (all core tweaks preserved)
Downloads (feed / story / download button / audio comment), OfflineVideo, anti-recall (deleted
messages), ChatLock, AppLock, GhostMode, InboxReadAll, Confirmation, CrashGuard, StoryAutoAdvance,
AdBlocker, AdSkipper, RecordSettings, Font, OpenInSafari, BlockedProfile, CopyrightSound,
AdvancedFeature, FeedNavigation, NewTabBar, AudioComment, CommentRepost, PhotoAndWallpaper,
CustomVoiceUpload, ProfileAdHooks — and **translation** (comment auto-translate + DM translation).

---

# gtok-lite v1.0.1 (TikTok 47.6.0)

Attempted Error 175 fix via `codesign --remove-signature` (superseded by v1.0.2).

# gtok-lite v1.0.0 (TikTok 47.6.0)

Initial light build for iPhone 7 Plus (A10 + 3 GB RAM, iOS 15.8.8).
