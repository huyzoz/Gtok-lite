# gtok-lite v1.0.0

A light build of **gtok 2.6.1** (TikTok 47.6.0 mod) for a weak phone
(iPhone 7 Plus, A10 + 3 GB RAM, iOS 15.8.8).

## Why lite

The full gtok 2.6.1 crashes on heavy use on this phone. The crash log
proves the cause: TikTok's own allocator throws an uncaught
`std::bad_alloc` (out-of-memory abort) after ~23 minutes of heavy
scrolling — heap 1.3 GB, total VM 4.4 GB. GTok is not the direct cause
(zero GTok frames in the faulting thread), but its extra load pushes the
phone over the edge: hundreds of hooks on hot paths + a Go runtime +
timers → 209–263 wakeups/sec (limit 150) → the UI freezes, audio
distorts, memory climbs, `new` fails, the app aborts. Stock TikTok
never crashes on the same phone, so the fix is to cut GTok's heaviest
load, not to patch TikTok.

Full reverse-engineering report: [`RE-FINDINGS-GTOK-2.6.1.md`](RE-FINDINGS-GTOK-2.6.1.md)
in this repo.

## What is cut

- **VLESS proxy** (routing hooks + subsystem) — the biggest extra runtime.
  The Go runtime stays in the binary (it inits at load) but does no proxy
  work once the routing hooks are disabled.
- **AppIdentity** hooks (were in the wakeups hot stacks).
- **MediaFeatureHooks** — playback speed, background audio-only, subtitle
  scaling, shake / three-finger menu. (CUT by the owner's call after a
  deep analysis: it hooks the video-player controller on every video.)
- **Region** hooks, **NickBadge / AppBadge**, **AnonStory**.
- All decoration: VisualDecoration, TabBarGlass, MotionCues, SquareAvatar,
  FrontFlash, AccentColor, InterfaceCustomization, TabBarOrganizer,
  DecorProfile*, DecorLeakGuards, ProfileBackground.
- All feed filters (Date, Film, Repost, Duration, Keyword, Author,
  Country, Popularity) + FeedElementHider + LiveFeedHider + LiveButtonHider.
- Trackers/extras: OnlineTracker, MessageTimes, CommentTools,
  CommentSearch, CommentMediaBan, StreakKeeper, StreakVisual,
  SuggestedAccountHider.

## What is kept

Downloads (feed / story / audio-comment), OfflineVideo, anti-recall
(deleted messages), ChatLock, AppLock, GhostMode, InboxReadAll, Settings,
Confirmation, CrashGuard, StoryAutoAdvance, AdBlocker, AdSkipper,
RecordSettings, Font, OpenInSafari, BlockedProfile, CopyrightSound,
AdvancedFeature, FeedNavigation, NewTabBar, AudioComment, CommentRepost,
PhotoAndWallpaper, CustomVoiceUpload, ProfileAdHooks, ABActivator —
and **translation** (comment auto-translate + DM translation), kept
by the owner's call.

## Settings UI

Three settings tabs that are entirely cut features are hidden from the
settings index (no dead buttons): **Feed and filters**, **Appearance**,
**Region and VPN**. Eight tabs stay: Downloads, Video and stories,
Comments, Ghost, Protection, Messages and streaks, Interface, More.

Known residual: the mixed tabs still list rows for cut features
(their rows are built programmatically, not from a table). The features
behind those rows are dead (their installers never run), so a row opens
a settings page whose toggles do nothing. Those rows are removed in a
later version if the owner wants them gone.

## Base integrity

The base is the **original gtok 2.6.1 IPA, byte-identical, never modified**.
The CI downloads it from Google Drive and SHA-256-gates it before
patching — a tweaked base fails the build instead of shipping.

- Base: `gtok_2.6.1-base.ipa`, 505,731,257 bytes
- SHA-256: `ffc093540364efed367e99875794013d8273308bf585e122fb6f63c3c426e3cb`
- MD5: `3d6ed21dd1cc1bc4bb80308bff112da8`

## Build

`patch.py` NOPs the BL/B call sites of every CUT installer (69 sites)
and hides the 3 cut settings tabs (data patch on the tab tables), then
verifies its own work. The workflow (`scripts/build.sh`) downloads the
base, hash-gates it, patches, re-signs the dylib with `ldid -S`,
repacks, re-verifies the finished IPA, and publishes release `v1.0.0`.

Run it from the Actions tab (workflow_dispatch). No binary is vendored
in this repo.

## Install / test

Install the release IPA via TrollStore (iOS 15.8.8, iPhone 7 Plus).
Live test: heavy scrolling + effects + GIFs + chat/comments. Watch for
the freeze / distorted sound / crash that the full build had. If the
lite build stays alive where the full build died, the diagnosis is
confirmed by the fix.
