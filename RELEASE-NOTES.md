# gtok-lite v1.0.1 (TikTok 47.6.0)

## v1.0.1 — install fix (TrollStore Error 175)

v1.0.0 could not be installed: TrollStore failed with Error 175
(`ldid.cpp _assert target.sputn == writ`) while signing the app
bundle. Root cause: the CI re-signed the patched dylib with macOS
`ldid -S`, which writes a 3-blob ad-hoc signature that TrollStore's
ldid cannot replace. v1.0.1 ships the patched dylib UNSIGNED
(`codesign --remove-signature`) so TrollStore's ldid signs it fresh
— its normal path. Same lite patch as v1.0.0, nothing else changed.

# gtok-lite v1.0.0 (TikTok 47.6.0)

Light build for iPhone 7 Plus (A10 + 3 GB RAM, iOS 15.8.8).

## Why

Full gtok 2.6.1 crashes on heavy use: TikTok's allocator throws an
uncaught `std::bad_alloc` (OOM abort) after ~23 min of heavy scrolling.
GTok's extra load (hundreds of hooks + Go runtime + timers, 209–263
wakeups/sec vs the 150 limit) pushes the phone over the edge. Stock
TikTok never crashes on the same phone.

## Cut

VLESS proxy, AppIdentity, MediaFeature (playback speed / background
audio / subtitles / gestures), Region, NickBadge / AppBadge, AnonStory,
all decoration, all feed filters, feed/live hiders, OnlineTracker,
MessageTimes, CommentTools, CommentSearch, CommentMediaBan, Streak,
SuggestedAccountHider.

## Kept

Downloads, OfflineVideo, anti-recall, ChatLock, AppLock, GhostMode,
InboxReadAll, Confirmation, CrashGuard, StoryAutoAdvance, AdBlocker,
AdSkipper, RecordSettings, Font, OpenInSafari, BlockedProfile,
CopyrightSound, AdvancedFeature, FeedNavigation, NewTabBar,
AudioComment, CommentRepost, PhotoAndWallpaper, CustomVoiceUpload,
ProfileAdHooks, ABActivator — and translation (comment + DM).

## Settings

Hidden tabs (entirely cut): Feed and filters, Appearance, Region and
VPN. 8 tabs stay. Mixed tabs still list some cut rows (their toggles
do nothing — the features are dead); those rows are removed in a
later version if wanted.

## Base

Original gtok 2.6.1 IPA, byte-identical, SHA-256-gated at build time:
`ffc093540364efed367e99875794013d8273308bf585e122fb6f63c3c426e3cb`.

## Install

TrollStore, iOS 15.8.8. Live test: heavy scrolling + effects + GIFs +
chat/comments. If it stays alive where the full build froze/crashed,
the fix is confirmed.
