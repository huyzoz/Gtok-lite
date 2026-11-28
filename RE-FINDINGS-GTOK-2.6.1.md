# RE-FINDINGS — gtok 2.6.1.ipa (TikTok mod)

Date: 2026-11-27. Analyst: Muse (manual static analysis; rea install pending, see §7).
Source file: `~/workspace/browser_downloads/sess-920470542/browser-download-20261127T155756.599916666Z-0-gtok_2.6.1.ipa`
Extracted at: `~/workspace/gtok-261/extract/` (1.0 GB, 8,340 files).
Standalone injected dylib: `~/workspace/gtok-261/GTok.dylib` (copy of the injected file).
Scripts: `~/workspace/gtok-261/scratch/{macho_scan.py,bind_scan.py,selrefs_scan.py,hook_scan.py}`.
Outputs: `scratch/{macho_inventory.json,gtok_strings.txt,gtok_imports.txt,gtok_selrefs.txt,hook_sites.txt}`.

## 1. Identity — what this IPA actually is

| field | value |
|---|---|
| File | gtok 2.6.1.ipa, 505,731,257 B |
| SHA-256 | `ffc093540364efed367e99875794013d8273308bf585e122fb6f63c3c426e3cb` |
| MD5 | `3d6ed21dd1cc1bc4bb80308bff112da8` |
| App inside | TikTok.app — **TikTok 47.6.0 (build 476038)**, bundle `com.zhiliaoapp.musically` |
| MinimumOSVersion | 15.0 (app), built with iOS SDK 27.1 |
| Main binary | `Payload/TikTok.app/TikTok`, 97,104 B (thin launcher; real code is in MusicallyCore.framework) |
| Frameworks | 16 stock frameworks + 1 injected dylib |
| App extensions | 1 stock: OpenTikTokSafariExtension.appex |
| Encryption | cryptid 0 on all 19 Mach-O binaries (decrypted) |

**"gtok" = a TikTok mod.** Version 2.6.1 is the mod's own version; the TikTok base is 47.6.0.

## 2. The injection — YES, it has one injected dylib

Only ONE injected file: **`Payload/TikTok.app/Frameworks/GTok.dylib`** (19,067,328 B).

- Loaded at launch: main TikTok binary has `LC_LOAD_DYLIB @executable_path/Frameworks/GTok.dylib`
  (hard link, not weak — if it failed to load, the app would crash on every launch).
- GTok.dylib: arm64 only, min iOS 14.0, `__init_offsets` present, no `__mod_init_func`,
  CodeDirectory SHA-256 `64b499bd…`, ident `GTok.dylib`.
- **No CydiaSubstrate.framework / ElleKit anywhere in the app.** GTok does its own hooking.

### 2.1 What GTok is (feature surface, from its own class list — ~150 GTok* classes)

Download buttons/targets (`GTokDownloadButtonTarget`, `GTokStoryDownloadButton`,
`GTokAudioDownloadJob`), anonymous story viewer (`GTokAnonStoryViewer`, `GTokAnonStoryBundle`),
chat lock (`GTokChatLockCoverView`), deleted-message marks (`GTokDeletedMarkView`),
inbox read state (`GTokInboxReadState`, `clientMarkConversationAsRead…` selectors),
app badges/studio (`GTokBadgeStudioViewController`, `GTokAppBadgeWindow`),
settings UI (`GTokSettingsViewController`, `GTokSettingsIndexEntry`),
VLESS proxy core (`GTokVLESSCore`, `GTokVLESSConnection` — Go runtime embedded:
`__gopclntab`, `__go_buildinfo` sections present), leak window (`GTokLeakWindow`),
plus Swift code (one `$s4GTok…` symbol, `__swift5_typeref`).

### 2.2 Hook mechanism — manual ObjC swizzling, no substrate

Imported symbols (833 undefined, from `bind_scan.py`):
- `_objc_getClass`, `_class_getInstanceMethod`, `_class_getClassMethod`,
  `_class_getMethodImplementation`, `_method_setImplementation`,
  `_imp_implementationWithBlock`, `_object_setClass`,
  `_dyld_register_func_for_add_image`, `_dyld_get_image_name`, `_dlsym`, `_dladdr`.
- **No** `MSHookMessageEx`, `MSHookFunction`, `fishhook`, `CydiaSubstrate` anywhere.

Installer: C++ template `GTokLeakWindow<Signature>::install(objc_class*, objc_selector*)`
— 29 instantiations found in the symbol table (signatures cover void / bool /
object-returning methods with 0–8 args). It is (almost certainly) inlined at call
sites. **CORRECTION (2026-11-28, MediaFeatureHooks deep dive):** the first stub
map was off by one — the chained-fixup bind ordinal is a **0-based** import index,
not `(val & 0xFF) - 1`. Corrected static-scan counts (capstone, `__text` 8.6 MB,
skipdata on): 251× `method_setImplementation`, 235× `class_addMethod`,
212× `imp_implementationWithBlock`, 202× `sel_registerName`,
103× `class_getInstanceMethod`, 15× `class_getClassMethod`, 248× `objc_getClass`,
238× `class_copyMethodList`, 271× `method_getImplementation`, plus 245×
`NSClassFromString` and 695× `NSSelectorFromString` (string-based class/selector
resolution — GTok resolves TikTok classes by name at runtime, so no direct
class references appear in the binary). Counts are static-scan results (skipdata
can add false positives from data bytes); the order of magnitude — hundreds of
swizzle sites — is the finding, not the exact count. The earlier numbers
(439/256/239/213/107/12/5/4) were the off-by-one labels and are withdrawn.

Hooked paths visible near install sites (selectors + classes): `UICollectionView` /
`UITableView` delegate + layout methods (`willDisplayCell`, `didEndDisplayingCell`,
`layoutSubviews`, `viewDidAppear:`, `viewDidLayoutSubviews`, size/layout delegates),
IM/chat (`IESIMMessageUtility`, `clientMarkConversationAsRead…`, `conversationModel`),
player (`PlayerDidFinishPlaying:successfully:`), comment/avatar classes
(`TTKCommentAvatarView`, `TTKCommentAvatarHandler`).

## 3. Crash analysis — Ethan's exact pattern

Reported pattern (2026-11-27 23:02): NOT every launch. Crashes immediately when
loading **effects**, **GIF images**, **chat conversations**, **comments**, or
**high-resolution videos**. Stock TikTok on the same phone only stutters, never crashes.

### 3.1 Ruled OUT (with evidence)

- **Bad/template code signature** (the Zalo 261002 killer): NO. All 19 binaries have
  distinct CodeDirectory hashes with correct idents (main `81e21cf0…`,
  GTok `64b499bd…`, etc.). A template-signature kill would also crash on launch or on
  first fault-in of a bad page, not selectively on effects/GIF/chat.
- **arm64e-only binary on the A10**: NO. Every binary is plain arm64 (subtype 0).
  iPhone 7 Plus (A10) runs arm64 natively.
- **min iOS too high**: NO. GTok min iOS 14.0, app min iOS 15.0 — both fine on 15.8.8.
- **Dylib fails to load**: NO. It is a hard `LC_LOAD_DYLIB`; a load failure would
  crash on EVERY launch, and the app demonstrably runs.

### 3.2 Prime suspects (in order — NOT proven without the device crash log)

1. **Jetsam (memory kill) — most likely.** iPhone 7 Plus has 3 GB RAM. Effects, GIFs,
   high-res video, chat/comments are exactly the memory-spike paths (decoded frames,
   effect pipelines, image caches, web views). Stock TikTok stutters because it sheds
   load under pressure; GTok adds a whole extra runtime on top (its own UI overlays,
   download machinery, an embedded Go runtime + VLESS core, extra layers/caches) and
   swizzles the very collection/table/image/video paths that allocate. When the spike
   crosses the jetsam limit, iOS kills the app instantly with no exception — which
   matches "crash đột ngột" (sudden, no freeze, no error dialog). A jetsam kill also
   explains why it is intermittent: it depends on what is in memory at that moment.
2. **A swizzle bug on a hot path.** Manual swizzling with `method_setImplementation` +
   `imp_implementationWithBlock` is fragile: a replacement block whose signature does
   not exactly match the original method, a wrong `orig` call, or work done on the
   wrong thread crashes exactly when that method runs — i.e. when an effect cell is
   displayed, a GIF image is set, a chat cell is laid out, or a high-res frame is
   delivered. The swizzled surface here is huge (hundreds of sites across
   collection/table delegates, layout, image, player, IM), so a single bad one only
   fires on the content that reaches it.
3. **Threading/race in a swizzled delegate** (e.g. UI work from a background queue in
   a `willDisplayCell`/`layoutSubviews` replacement). Same signature as (2), same
   intermittency.

### 3.3 What decides it — the on-device crash log

Read `Settings → Privacy & Security → Analytics & Improvements → Analytics Data →
TikTok-<date>.ips` (latest one right after a crash). The termination reason decides:
- `Jetsam` / memory-limit termination → suspect 1 confirmed → fix is memory-side
  (trim GTok's footprint / disable the heaviest hooks on low-RAM devices).
- `EXC_BAD_ACCESS` / `SIGSEGV` with a crashing thread inside a GTok replacement or a
  swizzled UIKit/TikTok method → suspect 2/3 confirmed → fix is to disable/patch
  that exact hook.
- `0x8badf00d` (watchdog) → main-thread stall, different fix.
**Do not name a cause as proven until that log is read.** (Per the manual-IPA skill.)

## 4. iOS 15.8.8 — any conflict?

No hard version conflict found: GTok min iOS 14.0, app min 15.0, every linked
framework exists on 15.8.8 (UIKit, WebKit, AVFoundation, CoreImage, ImageIO,
Photos/PhotosUI, UniformTypeIdentifiers, Swift system libs). The constraint on this
phone is **hardware, not iOS version**: A10 + 3 GB RAM. Nothing in the dylib demands
iOS 16+ APIs.

## 5. Fix plan (Ethan authorised "mạnh dạn fix")

1. Get the crash log from his phone (see §3.3) — this picks the fix.
2. If jetsam: identify GTok's heaviest always-on hooks (Go/VLESS core, overlay
   layers) and build a "lite" GTok with those install calls NOP-ed out, or gate them
   behind a low-RAM check; rebuild the IPA via GitHub Actions macOS runner with
   `ldid -S` on every touched binary (same pipeline as the Zalo mod).
3. If a bad hook: NOP out that single `install` call site in GTok.dylib, re-sign,
   rebuild the IPA, deliver for live test.
4. Binary patching without the crash log would be guessing — do not ship a patched
   build until the log names the target.

## 6. Deliverables in this workspace

- `GTok.dylib` — standalone copy of the injected dylib (19,067,328 B, SHA-256 to be
  recorded on copy; source path `extract/Payload/TikTok.app/Frameworks/GTok.dylib`).
- This report: `RE-FINDINGS-GTOK-2.6.1.md`.

## 7. rea status

- `npm view morluto/rea` = 6.10.1 (latest). `rea` was NOT installed in this sandbox.
- `npm install morluto/rea` SUCCEEDED (164 packages, ~8 min). Bin present at
  `rea-tool/node_modules/.bin/rea`.
- `rea --version` FAILS: "REA's compiled runtime is missing. Run `npm ci &&
  npm run build:cached` in …/node_modules/rea-agents…".
- Named fix attempted once: `npm ci` failed (no package-lock.json in the installed
  package dir) and `npm run build:cached` failed with MODULE_NOT_FOUND.
- One further fix attempt: `npm install` (instead of `npm ci`) in rea-agents FAILED
  with an npm internal error ("Cannot read properties of null (reading
  'edgesOut')"); `build:cached` still MODULE_NOT_FOUND; `rea --version` still
  reports the compiled runtime missing.
- **VERDICT (2026-11-27 23:16): rea is UNUSABLE in this sandbox.** Two environmental
  fixes attempted, both failed. No further retries per the manual-analysis skill.
  Manual analysis (this report) stands as the result — consistent with history:
  rea has failed on every iOS IPA tried here (ForgeTax, Zalo ×2).

## 8. Crash-log analysis (Ethan sent 4 .ips files, 2026-11-28 09:42)

Files: `TikTok.wakeups_resource-2026-11-28-{074253,074818,075349}.ips`,
`xp_amp_app_usage_dnu-2026-11-28-002944.ips` (in `~/workspace/user/files/`).

### 8.1 What the files actually are — NOT crash logs

- The 3 TikTok files are **wakeups_resource reports (bug_type 142)** — iOS resource
  warnings. **Action taken: none** in all three: iOS did NOT terminate the app in
  any of them. They are smoke, not the fire.
- The `xp_amp_app_usage_dnu` file is App Store analytics (Photos + Google
  Authenticator launches) — irrelevant, no TikTok content at all.
- The real proof is still missing: a `TikTok-2026-11-28-*.ips` crash log (with
  Exception Type) or a `JetsamEvent-*.ips` from the same morning.

### 8.2 What they prove (measured on-device, iPhone9,2 = iPhone 7 Plus, iOS 15.8.8)

Three separate launches (PIDs 367, 484, 522), 07:39–07:53 on 2026-11-28:

| run | wakeups/s (limit 150) | footprint growth | peak |
|---|---|---|---|
| 07:42 | 209/s (45,001 in 215 s) | 286 → 566 MB (+280 MB) | 640.8 MB |
| 07:48 | 252/s (45,001 in 178 s) | 195 → 654 MB (+459 MB) | — |
| 07:53 | 263/s (45,001 in 171 s) | 250 → 569 MB (+319 MB) | 625.7 MB |

- **Memory balloons +280–459 MB in ~3 minutes of use, every launch.** Consistent,
  leak-like growth (~100–150 MB/min of active use).
- **Heaviest sampled work** (UUID-matched): MusicallyCore
  (`D6FB67AD-EFDA-32BA-A661-DF6D595AB309`, confirmed == extracted MusicallyCore)
  video/effect rendering → MetalKit → AGXMetalA10 (A10 GPU driver) → IOGPU → malloc.
  Matches "load hiệu ứng" as the trigger.
- **GTok confirmed loaded and running.** UUID `5E7F1F50-5066-3AED-9203-D41C5E6BE83A`
  (== extracted GTok.dylib) appears in all 3 logs (7 / 34 / 4 frames), load bases
  0x101df8000 / 0x13a668000 / 0x13a418000. GTok frames sit on dispatch-queue paths
  and UI paths (UIKitCore → MusicallyCore → GTok).

### 8.3 The "14-deep recursion" — bounded tree walk, NOT infinite recursion

- Run 2 samples GTok offset +7620336 (0x7446f0) at 14 consecutive stack depths.
  Disassembly shows 0x7446f0 is the return address right after `bl 0x7445f0`
  inside function 0x7445f0, which loops over an array and recurses into itself
  per element (`bl 0x7445f0` at 0x7446ec, `add x23,#1` at 0x7446f0, loop back).
  Nearest symbols: `GTokDataGestureSettingsSummary` / `GTokInstallMediaFeatureHooks`
  region — GTok's settings/gesture data tree walk.
- **Verdict: bounded recursion (depth = tree depth), normal operation.** It proves
  GTok code runs on dispatch queues and burns CPU, but it is NOT evidence of a
  swizzle self-call loop. The swizzle-recursion crash theory is NOT supported by
  these logs.

### 8.4 Revised crash verdict

- **Jetsam (memory kill) is now the strongest explanation.** Footprint climbs
  ~100–150 MB/min; keep using effects/GIF/high-res video and it crosses the
  jetsam limit → iOS kills the app instantly, no freeze, no error dialog — exactly
  Ethan's "crash đột ngột". Stock TikTok stutters because it sheds load; the mod
  (GTok's extra runtime, overlays, Go/VLESS core, swizzled paths) adds pressure.
- Still unproven without a JetsamEvent / TikTok crash log: the logs cannot split
  the memory growth between TikTok's own rendering and GTok's additions
  (MusicallyCore dominates the sampled work; GTok frames are a minority).
- Fix path unchanged: confirm with JetsamEvent/TikTok-*.ips, then build the fix
  (lite GTok / memory trim / disable heaviest hooks) via macOS CI + ldid re-sign.
  No blind patch without that confirmation.

## 9. The crash log — CAUSE PROVEN (TikTok-2026-11-27-231035.ips + 4 JetsamEvents)

Ethan sent the real crash log on 2026-11-28 09:50. **The crash cause is now PROVEN.**

### 9.1 The crash: uncaught `std::bad_alloc` → abort (OUT OF MEMORY)

- `TikTok-2026-11-27-231035.ips`, 23:10:35 on 2026-11-27, app launched 22:47:35
  (ran ~23 min before dying). `EXC_CRASH` / `SIGABRT`, `abort() called`.
- Faulting thread 115, named `AOutle2-V2` (background render worker):
  `operator new` → `__cxa_throw` → `__cxa...failed_throw` → `std::__terminate`
  → `_objc_terminate` → `demangling_terminate_handler` → `abort_message` →
  `abort` → `pthread_kill` → `__pthread_kill`.
- That chain is a textbook **uncaught C++ `std::bad_alloc`: `operator new` failed
  to allocate, the exception was never caught, the runtime terminated the process.**
- All frames below `operator new` are MusicallyCore `__text`
  (+273273436, +273276712, +273088388, +273093860, +470605372, +470602368,
  +466584048, +466583328, +466580836). The +466M offsets are the SAME code seen in
  the morning wakeups logs' heaviest stacks (Metal rendering path) — the same
  rendering pipeline that was burning CPU all morning is the one that ran out of
  memory at 23:10.
- Heap at crash (`vmSummary`): **MALLOC 1.3 GB** (1,757 regions), WebKit Malloc
  288 MB, CG raster data 181.5 MB (448 regions), Stack 55 MB (127 threads),
  TOTAL virtual 4.4 GB. The heap was exhausted — `new` had nothing left to give.

### 9.2 GTok is NOT the direct cause

- **Zero GTok frames in the faulting thread.** The crash is pure MusicallyCore +
  C++ runtime.
- GTok threads present in the crash log: threads #6–#10 and #13 — all Go runtime
  threads **parked idle** (`__psynch_cvwait` / `_pthread_cond_wait`, `kevent`).
  Their offsets map to `__cgo_topofstack` / `_x_crosscall2_ptr` (Go runtime:
  VLESS proxy + netpoller, idle). GTok adds memory/CPU pressure, but it did not
  throw, did not recurse, did not crash anything here.

### 9.3 JetsamEvents: TikTok was never jetsam-killed

- 17:55 Nov 27: TikTok pid 12180, 7,432 rpages (~119 MB), not killed (victim: Gmail).
- 18:51 Nov 27: same pid, ~119 MB, not killed (victim: Messenger).
- 19:41 Nov 27: TikTok pid 12852, 12,613 rpages (~202 MB), not killed
  (victim: ForgeTazBlacksmithLegends).
- 07:26 Nov 28: TikTok not running at all (victim context: SpringBoard largest).
- The phone was under memory pressure all evening, but **TikTok's death was the
  OOM abort (§9.1), NOT a jetsam kill.** Different mechanism, same root cause:
  3 GB RAM is not enough for what the app does in a long heavy session.

### 9.4 Fix — what can and cannot be done

- **No GTok binary patch fixes TikTok's heap growth itself.** The failing
  allocation is TikTok's own rendering heap (1.3 GB MALLOC).
- **BUT the stock-vs-mod differential changes the fix calculus (Ethan, 2026-11-28
  09:54): App Store TikTok NEVER crashes on his phone; the mod freezes, the sound
  distorts, then it crashes on heavy scrolling.** The crash log shows WHERE it
  died (TikTok's allocator), not WHO pushed it over the edge. The differential
  evidence says GTok is the trigger: its hundreds of swizzled hooks on hot paths
  + Go runtime + timers keep the CPU over-active (wakeups 209–263/s vs the 150
  limit), starving the main/render/audio threads → UI freeze + audio-callback
  misses (sound rè) → memory keeps climbing → `new` fails → abort. Stock proves
  the 3 GB phone CAN run TikTok; GTok's extra load is what pushes it over the line.
- So a **lite GTok is now a real fix attempt, not just a delay**: disable the
  Go/VLESS core + the heaviest installers (badge studio, anon story, media
  features) by NOP-ing their installer calls in GTok.dylib, rebuild the IPA via
  macOS CI + ldid re-sign (same pipeline as the Zalo mod), deliver for live test.
  If the lite build stops the freeze/crash on heavy scrolling, the diagnosis is
  confirmed by the fix itself.
- Practical mitigations (do these now regardless): restart TikTok every 15–20 min
  of heavy use (effects/GIF/high-res video); close other apps first
  (Gmail/Messenger/ForgeTax were also being killed that evening — the whole phone
  was pressured); don't stack long effect/GIF sessions in one run.
- The real fix is hardware: more RAM than the iPhone 7 Plus's 3 GB.

## 10. gtok-lite v1.0.0 — build plan (approved by Ethan 2026-11-28 09:58, feature list pending his confirm)

### 10.1 Patch method — NOP the installer calls in the master bootstrap table

GTok's installers are all called from a master dispatch table of consecutive `BL`
instructions at 0x660018–0x6600f4 (plus a second "AtLaunch" table at
0x65fb08–0x65fb5c). The patch NOPs (`0xD503201F`) the BL at each CUT installer's
call site(s) — the installer function itself is untouched, it simply never runs.
Full call-site map in `scratch/bootstrap_table.txt` (385 BL targets scanned).
At patch time, do a whole-`__text` BL scan for every CUT installer address and
NOP **all** its call sites (some installers are called from 2–3 places, e.g.
AppIdentityHooks at 0x660018 + 0x65fdec; NickBadgeHooks at 0x6600c8 + 0x6600f4).

### 10.2 KEEP (core value, light)

DownloadButtonHooks (0x66002c), FeedDownloadHooks (0x660024),
StoryDownloadHooks (0x660028), AudioCommentDownloadHooks, OfflineVideoHooks
(0x6600e4), DeletedMessageHooks / anti-recall (0x660064), ChatLockHooks
(0x6600e0), AppLockHooks (0x6600b0), GhostModeHooks (0x660060),
InboxReadAllHooks (0x660080), SettingsChrome, ConfirmationHooks (0x6600a4),
CrashGuardHooks, StoryAutoAdvanceHooks (0x660030), AdBlockerHooks (0x660050),
AdSkipperHooks, RecordSettingsHooks (0x660048), FontHooks (0x660058),
OpenInSafariHooks (0x660068), BlockedProfileHooks (0x660034),
CopyrightSoundHooks (0x660038), AdvancedFeatureHooks (0x66009c — big unknown
function, kept rather than cut blindly).

### 10.3 CUT (heaviest / cosmetic / network)

- **VLESSRoutingHooks** (call site 0x65fb5c) + VLESS subsystem (GTokVLESSCore /
  Manager / Connection / Server / subscriptions / ping). Biggest extra runtime.
  Note: the Go runtime itself stays in the binary (linked, inits at load) — with
  VLESS disabled it does no proxy work and its threads stay idle (as seen parked
  in the crash log). Only cut if Ethan confirms he doesn't use VLESS.
- **AppIdentityHooks** (0x660018 + 0x65fdec) + AppIdentityHooksAtLaunch (0x65fb08)
  — in the wakeups-logs' hot stacks.
- **MediaFeatureHooks** (0x6600a8) — **DEEP ANALYSIS DONE 2026-11-28 (Ethan asked
  for it).** NOT downloads — it is TikTok's **playback-speed + background-audio +
  subtitle + gesture** pack, hooked by name at runtime (`NSClassFromString` +
  `NSSelectorFromString`, then the `GTokLeakWindow::install`-style helper at
  0x7402f0, with method introspection first: `class_copyMethodList`,
  `method_getName`, `method_getNumberOfArguments`, `method_copyReturnType`,
  `method_copyArgumentType`, `method_getImplementation`,
  `imp_implementationWithBlock`, `method_setImplementation`, `class_addMethod`).
  Hooked (class → selectors, verified from the `__cfstring` constants):
  - `TTKPlaybackSpeedManager` → `buttonTapped:`, `recordRate:`,
    `changeSpeedwithContext:model:speed:enterMethod:`, `canMaintainSpeed`
  - `TTKMediaVideoPlayerController` → `player:didChangePlaybackStateWithAction:`
  - `TTKPlaybackSharePanelCellView` (speed cell in the share panel)
  - `TTKABTest` → `feedSupport3xSpeed` (3× speed A/B gate)
  - `AWEBackgroundAudioSettingsManager` → `isEnableScene:`, `isEnableType:`,
    `isEnableWithOtherScene`, `isCurrentSceneEnable:`, `isEnabledForLongPressPanel`
  - Settings keys: `GTokRememberPlaybackSpeed`, `GTokExtendedPlaybackSpeed`,
    `GTokAudioOnlyBackground`, `GTokSubtitleFontScale`, `GTokShakeOpensMenu`,
    `GTokThreeFingerOpensMenu`, `playbackRate`, `%.0f%%`
  - Same address range also holds settings export/import strings
    (`GTok-settings.json`, `com.gtok.settings`, `exportedAt`, `format`, `version`)
    — whether that code is inside this installer or a neighbouring function is
    UNVERIFIED (range [0x73f970, 0x7434b0) is bounded by the next symbol).
  - **Crash relevance: HIGH.** It hooks `TTKMediaVideoPlayerController` and
    `TTKPlaybackSpeedManager` — methods that run on EVERY video (state change,
    speed change, rate record), i.e. the video-playback hot path where the OOM
    crash happens (high-res video, heavy scrolling). Cutting it removes hooks
    from that path. **Cost of cutting:** loses playback-speed control (speed
    button, 3×, remember speed, extended speed), background audio-only playback
    (listen with screen off), subtitle font scaling, shake / three-finger menu.
  - **Decision: PENDING Ethan's call (CUT vs KEEP)** — presented 2026-11-28.
- NickBadgeHooks (0x6600c8 + 0x6600f4) + NickBadgesBootstrap (0x65fb54) +
  InstallAppBadge (0x65fb4c); AnonStoryHooks; RegionHooks (0x66004c) +
  RegionHooksAtLaunch (0x65fb44); VisualDecorationHooks (0x66008c),
  TabBarGlass, MotionCues (0x65fb50), SquareAvatar (0x660090),
  FrontFlash (0x660094), AccentColor (0x66006c), InterfaceCustomization
  (0x660088), TabBarOrganizer (0x660098), FeedElementHider (0x6600a0),
  LiveButtonHider (0x66005c); feed filters (Date 0x6600ac, Film, Repost,
  Duration, Keyword, Author, Country, Popularity); OnlineTracker (0x660040),
  MessageTimes (0x66003c), CommentTools (0x660070), CommentSearch (0x660074),
  CommentMediaBan (0x660078), DMTranslation **MOVED TO KEEP per Ethan 2026-11-28**,
  StreakKeeper (0x660054) + StreakVisual (0x66007c), SuggestedAccountHider
  (0x660084), LiveFeedHider, DecorProfile* (counters/text/avatar/leak guards).

### 10.3b Translation — KEEP (Ethan, 2026-11-28: "trừ cái dịch đi phải giữ lại dịch")

`GTokInstallCommentAutoTranslateHooks` (0x660044) + `GTokInstallDMTranslationHooks`
(0x77b1cc) + the auto-translate picker (`GTokCreateAutoTranslatePickerViewController`)
move from CUT to **KEEP**. They run on comment/DM text (not the video path), so
keeping them costs little on the crash path.

### 10.4 Build + verify

Patch GTok.dylib → rebuild IPA (original IPA + patched dylib) via macOS CI +
`ldid -S` on every touched binary (same pipeline as the Zalo mod) → verify
(unzip -t, dylib present, distinct CodeDirectory hashes, NOPs at the right file
offsets) → deliver v1.0.0 for Ethan's live test (heavy scrolling + effects +
GIFs, watch for freeze/sound/crash).

## §11. gtok-lite v1.0.0 — patch (built 2026-11-28, Ethan approved CUT MediaFeature)

Patcher: `patch.py` (run at CI build time on the ORIGINAL dylib extracted
from the base IPA; the repo holds NO binary, NO pre-patched dylib).

### §11.1 Installer NOPs — 69 BL/B sites, 37 CUT installers
Resolved each CUT installer's address from the symbol table, scanned __text
for BL (0x25) and B tail-call (0x05) instructions targeting it (raw-word
scan, cross-checked against capstone instruction boundaries), replaced each
with ARM64 NOP 0xD503201F. Verified: only those 69 sites differ; every site
reads NOP. Notable: SquareAvatar 9 sites, FrontFlash 6, AppIdentity 4,
MediaFeature 3, CommentTools 3, ProfileBackground 3, LiveFeedHider 3.
DecorProfileAvatarHooks is reached ONLY by a B tail-call (0x71cc98) from
inside VisualDecorationHooks (itself CUT) — NOPed too.
KEEP installers (downloads, anti-recall, locks, ghost, inbox, settings,
confirmation, crash guard, ad block/skip, TRANSLATION, story auto-advance,
record settings, font, open-in-safari, blocked profile, copyright sound,
offline video, download button, audio comment download, feed navigation,
new tab bar, advanced features, audio comment, comment repost,
photo/wallpaper, custom voice upload, profile ad hooks, AB activator)
are never touched.

### §11.2 Settings UI — 3 whole tabs hidden (no dead buttons for those)
Settings index: 11 tabs in 4 groups (Content/Privacy/Appearance/More).
Group table @0xef6240 (4x24B [title, start, count]); tab map @0xef62a0
(11x40B [title, tab idx, screen, fn, fn]). Tab titles (Russian):
0 Downloads, 1 Feed+filters, 2 Video+stories, 3 Comments, 4 Ghost,
5 Protection, 6 Messages+streaks, 7 Appearance, 8 Interface,
9 Region+VPN, 10 More.
Hidden (entirely CUT): tab 1 Feed+filters (all filters + feed hiders),
tab 7 Appearance (all decoration), tab 9 Region+VPN (Region + VLESS).
Method: swap each CUT tab's 40B mapping entry with the last tab of its
group, fix the +0x08 index field, shrink the group's count
(group0 4->3, group2 2->1, group3 2->1). 8 tabs stay visible.
Verified independently in the patched dylib (group counts + titles).
RISK (told to Ethan): if a KEEP feature's settings turn out to live in a
hidden tab (chief suspect: Font in Appearance), it is restored in v1.0.1.
RESIDUAL (known, not hidden): mixed tabs 2, 3, 6, 8, 10 still list CUT
rows (MediaFeature/AnonStory/FrontFlash; CommentTools/Search/MediaBan;
Streak/MessageTimes/OnlineTracker; TabBarOrganizer/MotionCues;
AppIdentity/NickBadge/AppBadge/ProfileBackground). Those rows are built
programmatically by per-tab code (GTokSettingsTabViewController
gtok_rebuild), not from a table, so no clean per-row patch was found;
the features behind them are dead (installers NOPed), so the rows open
a settings page whose toggles do nothing. Live test will confirm which
rows Ethan still sees; they are patched in v1.0.1 if he wants them gone.

### §11.3 Base integrity (Ethan's requirement)
The base IPA is the ORIGINAL gtok 2.6.1 he sent (GoFile), byte-identical:
505,731,257 B, SHA-256 ffc093540364efed367e99875794013d8273308bf585e122fb6f63c3c426e3cb,
MD5 3d6ed21dd1cc1bc4bb80308bff112da8. It is NEVER modified; the patch runs
at CI build time only. Drive copy `gtok_2.6.1-base.ipa`
(id 1Vu1lUuyCegA3uJc5Bx8IRhEdiFn1-Xuu, anyone-with-link, MD5 verified
on Drive). The CI workflow SHA-256-gates the download before patching:
a tweaked base fails the build instead of shipping.
Patched dylib (local, verified): GTok-lite.dylib, 19,067,328 B,
SHA-256 cb9d160a0c19139ae331bfb712a4ab963ef94ca3d5a7e38cbec7854b9a0116dd.


## §12. REA Deep Audit of v1.0.0 / v1.0.1 & Root Causes (2026-11-28)

Audit performed directly on `GTok-lite-2.6.1.ipa` (v1.0.1, SHA-256
`6feaa55a97c31199c78b67c1297fd9a4af2b1865ee89b92590bc928cdc1a9305`), `eror 175 trollstore.txt`,
`patch.py`, and `scripts/build.sh`.

### §12.1 Fatal Instant-Crash Bug #1 — `patch_tabs()` broke `LC_DYLD_CHAINED_FIXUPS` (592 orphaned pointers)

- `TABMAP_TABLE` (`0xef62a0`, 11 × 40 B) sits in `__DATA_CONST` page 2 (`0xef4000..0xef8000`).
- `GTok.dylib` uses `LC_DYLD_CHAINED_FIXUPS` (`ptr_format = 2`, `DYLD_CHAINED_PTR_64_OFFSET`),
  where every pointer stores a 12-bit `next` stride (bits 51..62) linking all fixups on the page.
- Originally, Tab 10's `fn1` at `0xef6448` encoded `next = 8` (+32 B), jumping over NULL `fn2`
  and the trailing gap directly to `0xef6468`.
- Swapping raw 40 B entries Tab 9 (`0xef6408`) ↔ Tab 10 (`0xef6430`) moved `next = +32` to
  `0xef6420`. Walking page 2 then jumped to `0xef6440` — the plain integer `0x26` (screen 38) —
  which `dyld` rebases as `ASLR_SLIDE + 0x26` and terminates the chain (`next == 0`).
- Measured on `GTok-lite-2.6.1.ipa`: **487 visited, 592 pointers orphaned/un-rebased**
  (`0xef6430..0xef7fff`, including `_NSConcreteGlobalBlock` bindings and CFStrings).
- Additionally, disassembly of the tab builders confirmed **Tab 1 (`Feed+filters`)** hosts kept
  `AdBlocker` + `AdSkipper`, and **Tab 7 (`Appearance`)** hosts kept `Font` + `OLED`. Only
  **Tab 9 (`Region+VPN`)** is 100% CUT.
- Reader at `0x7c7df0` computes `tab_idx = GROUP_TABLE[g].start + row`. Changing only
  `GROUP_TABLE[3]` integers `(9, 2)` → `(10, 1)` hides Tab 9 with **0 pointers moved** and
  **106,815 / 106,815** chained fixups intact (0 errors, 0 orphans).

### §12.2 Fatal Instant-Crash Bug #2 — Tail-call `B` instructions replaced with `NOP`

- `patch.py` v1.0.0/v1.0.1 matched both `BL` (`0x25`) and `B` (`0x05`) and overwrote both with
  `NOP` (`0xD503201F`).
- `LC_FUNCTION_STARTS` confirms **6 tail-call `B` instructions at function ends** were NOPed:
  - `0x65fe48` (last 4 B of launch `dispatch_async` callback `0x65fe38..0x65fe4c`) → falls into `0x65fe4c`
  - `0x6601ac` (last 4 B of 5-second recurring timer `0x66019c..0x6601b0`) → falls into `0x6601b0`
    (`__Block_byref_object_copy_`: `ldr x8, [x1, #40]; str x8, [x0, #40]`) → guaranteed `EXC_BAD_ACCESS`
  - `0x7cf504`, `0x7cf508` (4 B thunks) → fall into `0x7cf50c`
  - `0x71cc98` (`0x71ca5c..0x71cc9c`) and `0x828ed4` (`0x828eb0..0x828ed8`) → fall off function end.
- **Fix (v1.0.2):** All 38 CUT installers are verified `void(void)`. Patch each installer's entry
  instruction to ARM64 `RET` (`0xD65F03C0`). Eliminates all fallthrough bugs and removes `capstone`.

### §12.3 Bottleneck #3 & #4 — Embedded Go runtime still booting + `GTokInstallABActivatorHooks`

- `__TEXT.__init_offsets` has exactly two constructors:
  - `init[0] = 0x896b0` (`b 0x86970` = Go `_rt0_arm64_darwin_lib`)
  - `init[1] = 0x65fad8` (GTok C++ initializer)
- Full cross-reference scan proves ALL 10 calls from ObjC/C++ (`>= 0x65a300`) into Go
  (`< 0x65a300`) are exclusively `_ggxray_*` inside `GTokVLESS*` (`0x7ac484..0x7ace9c`), and zero
  ObjC/C++ data sections reference Go code.
- Disabling `0x896b0` (`RET`) + stubbing all 11 `_ggxray_*` C bridges (`mov x0, #0; ret`) kills
  all 6+ Go OS threads, `sysmon` wakeups, GC workers, `SIGSEGV`/`SIGURG` handlers, and 33 MB
  `__noptrbss` dirtying without any risk of deadlock in `_cgo_wait_runtime_init_done`.
- `GTokInstallABActivatorHooks` (`0x78446c..0x785014`) hooks TikTok's hottest A/B lookup methods
  (`AWEABTestManager` `reversalValueWithKey:origABValue:` / `getStableValueWithKey:` and
  `IESLiveSettingsImpl` `valueForKey:defaultValue:abType:`) solely to force `ttk_tabbar_liquid_glass_*`
  and `GTokHideFilms` (both already CUT). Added to CUT in v1.0.2.

### §12.4 TrollStore Error 175 (`ldid.cpp(2817): _assert(): target.sputn(data, writ) == writ`)

- `eror 175 trollstore.txt` shows `OpenTikTokSafariExtension` and `TikTok` both signed with exit 0;
  failure occurs 6.29 s into `ldid -s /var/tmp/.../Payload/TikTok.app` inside `ldid.cpp`'s
  `copy()` helper (`_assert(target.sputn(data, writ) == writ)`).
- Both v1.0.0 (`ldid -S` signed dylib) and v1.0.1 (`codesign --remove-signature` unsigned dylib)
  produced the exact same line-2817 stream write assertion, disproving the v1.0.1 3-blob hypothesis.
- `ldid`'s `DiskFolder::Save` opens `.ldid.<binary>` temporary files in `/var/tmp` for every Mach-O
  in `Frameworks/` (885.1 MiB total; `MusicallyCore` alone is **896,023,056 B**) and keeps all of
  them until `~DiskFolder()`. Peak free storage required on `/private/var`: **~2.45 GB** (505 MB IPA
  + 978 MB unpacked app + 930 MB `.ldid.*` temp copies). Insufficient free blocks trigger `ENOSPC`
  mid-copy of `MusicallyCore` after ~6 s.
- `scripts/build.sh` v1.0.2 also hardens packaging by signing `GTok.dylib` with `ldid-procursus`,
  setting `0755` executable bits on all 19 Mach-Os, and running a live `ldid -s` bundle-signing
  verification gate in macOS CI before publishing.
