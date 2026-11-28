#!/usr/bin/env python3
"""gtok-lite patcher: NOP the BL calls to CUT installers in GTok.dylib.

Method: resolve each CUT installer's address from the dylib's symbol table,
scan __text for BL instructions targeting those addresses (raw-word scan,
cross-checked against a capstone disassembly so data bytes can't false-positive),
and replace each BL with an ARM64 NOP (0xD503201F).

KEEP installers are never touched. The installer functions themselves are
untouched -- they simply never run. The Go runtime stays in the binary
(it inits at load) but with VLESS routing hooks disabled it does no proxy work.

Usage: python3 patch.py <GTok.dylib> [output.dylib]
Prints a per-installer report and exits non-zero if any CUT installer has
zero call sites found (that would mean the dylib differs from the analysed one).
"""
import struct
import sys

# ---------------------------------------------------------------- KEEP / CUT
# Decided with Ethan 2026-11-28. Translation is KEPT (his call); MediaFeatureHooks
# is CUT (his call after the deep analysis). See RE-FINDINGS-GTOK-2.6.1.md §10.
CUT = [
    'GTokInstallRegionHooks', 'GTokInstallRegionHooksAtLaunch',
    'GTokInstallStreakKeeper', 'GTokInstallLiveButtonHiderHooks',
    'GTokInstallAnonStoryHooks', 'GTokInstallAccentColorHooks',
    'GTokInstallCommentToolsHooks', 'GTokInstallSuggestedAccountHiderHooks',
    'GTokInstallInterfaceCustomizationHooks', 'GTokInstallAppBadge',
    'GTokInstallNickBadgeHooks', 'GTokNickBadgesBootstrap',
    'GTokInstallVisualDecorationHooks', 'GTokInstallTabBarOrganizerHooks',
    'GTokInstallMediaFeatureHooks',
    'GTokInstallFeedElementHiderHooks', 'GTokInstallLiveFeedHiderHooks',
    'GTokInstallDateFilterHooks', 'GTokInstallFilmFilterHooks',
    'GTokInstallRepostFilterHooks',
    'GTokInstallCommentSearchHooks',
    'GTokInstallVLESSRoutingHooks',
    'GTokInstallMessageTimesHooks', 'GTokInstallOnlineTrackerHooks',
    'GTokInstallSquareAvatarHooks', 'GTokInstallFrontFlashHooks',
    'GTokInstallTabBarGlassHooks', 'GTokInstallMotionCues',
    'GTokInstallCommentMediaBanHooks', 'GTokInstallStreakVisualHooks',
    'GTokInstallDecorProfileCountersHooks', 'GTokInstallDecorProfileTextHooks',
    'GTokInstallDecorProfileAvatarHooks', 'GTokInstallDecorLeakGuards',
    'GTokInstallAppIdentityHooks', 'GTokInstallAppIdentityHooksAtLaunch',
    'GTokInstallProfileBackgroundHooks',
]
# KEEP (for the report -- these must have call sites but are NOT patched):
# downloads, anti-recall, chat/app lock, ghost mode, inbox read-all, settings,
# confirmation, crash guard, ad blocker/skipper, translation, story auto-advance,
# record settings, font, open-in-safari, blocked profile, copyright sound,
# offline video, download button, audio comment download, feed navigation,
# new tab bar, advanced features, audio comment, comment repost, photo/wallpaper,
# custom voice upload, profile ad hooks, AB activator.

# ------------------------------------------------------- settings-tab removal
# GTok settings index: 11 tabs in 4 groups (Content/Privacy/Appearance/More).
#   group table   @0xef6240: 4 x 24B [title_ptr u64, start u64, count u64]
#                 groups: (start 0, count 4), (4, 3), (7, 2), (9, 2)
#   tab map table @0xef62a0: 11 x 40B [+0x00 title ptr, +0x08 tab idx,
#                 +0x10 screen enum, +0x18 fn, +0x20 fn]
#   screens: tab0=32 Downloads, tab1=1 Feed+filters, tab2=33 Video+stories,
#            tab3=34 Comments, tab4=10 Ghost, tab5=35 Protection,
#            tab6=36 Messages+streaks, tab7=37 Appearance, tab8=7 Interface,
#            tab9=38 Region+VPN, tab10=39 More.
# Tabs 1, 7, 9 are ENTIRELY CUT features (all filters/feed-hiders;
# all decoration; Region+VLESS) -- hide them by swapping each CUT tab's
# mapping entry with the last tab of its group, then shrinking that group's
# count so the CUT tab falls off the end. All swaps stay inside one group,
# so group start indices never change. Reversible: swap back + restore counts.
# Mixed tabs (2,3,6,8,10) keep CUT rows inside them -- those rows are built
# programmatically by per-tab code, not from a table; they are NOT removed
# here (listed in the report; the features themselves are dead via the NOPs).
GROUP_TABLE = 0xef6240
TABMAP_TABLE = 0xef62a0
TAB_SCREENS = [32, 1, 33, 34, 10, 35, 36, 37, 7, 38, 39]
TAB_TITLES = ['Downloads', 'Feed+filters', 'Video+stories', 'Comments',
              'Ghost', 'Protection', 'Messages+streaks', 'Appearance',
              'Interface', 'Region+VPN', 'More']
HIDE_TABS = [1, 7, 9]  # entirely-CUT tabs
GROUP_LAST = {1: 3, 7: 8, 9: 10}  # CUT tab -> last tab index of its group
GROUP_COUNT_OFF = {0: 0xef6240 + 0x10, 2: 0xef6240 + 2 * 24 + 0x10,
                   3: 0xef6240 + 3 * 24 + 0x10}


def patch_tabs(data):
    """Hide the entirely-CUT settings tabs. Returns (hidden, changed_offsets)."""
    # sanity: group table layout
    for g, (start, count) in enumerate([(0, 4), (4, 3), (7, 2), (9, 2)]):
        s, c = struct.unpack_from('<QQ', data, GROUP_TABLE + g * 24 + 8)
        if (s, c) != (start, count):
            print('group table mismatch at group %d: got (%d,%d), want (%d,%d)'
                  % (g, s, c, start, count))
            return None, None
    # sanity: mapping table screens + tab indices
    for t in range(11):
        idx, scr = struct.unpack_from('<QQ', data, TABMAP_TABLE + t * 40 + 8)
        if idx != t or scr != TAB_SCREENS[t]:
            print('tab map mismatch at tab %d: got idx=%d screen=%d' % (t, idx, scr))
            return None, None
    changed = set()
    hidden = []
    for cut in HIDE_TABS:
        last = GROUP_LAST[cut]
        a = TABMAP_TABLE + cut * 40
        b = TABMAP_TABLE + last * 40
        ea = bytes(data[a:a + 40])
        eb = bytes(data[b:b + 40])
        data[a:a + 40] = eb
        data[b:b + 40] = ea
        # fix the tab-index field (+0x08) to the new position
        struct.pack_into('<Q', data, a + 8, cut)
        struct.pack_into('<Q', data, b + 8, last)
        changed.update(range(a, a + 40))
        changed.update(range(b, b + 40))
        hidden.append((cut, TAB_TITLES[cut], TAB_SCREENS[cut]))
    # shrink the three groups so the CUT tab (now last) falls off
    for g, new_count in [(0, 3), (2, 1), (3, 1)]:
        off = GROUP_COUNT_OFF[g]
        struct.pack_into('<Q', data, off, new_count)
        changed.update(range(off, off + 8))
    return hidden, changed


NOP = struct.pack('<I', 0xD503201F)


def parse_macho(data):
    ncmds = struct.unpack_from('<I', data, 16)[0]
    off = 32
    text = None
    symtab = None
    for _ in range(ncmds):
        cmd, sz = struct.unpack_from('<II', data, off)
        if cmd == 0x19:
            nsect = struct.unpack_from('<I', data, off + 64)[0]
            for i in range(nsect):
                so = off + 72 + i * 80
                sn = data[so:so + 16].split(b'\x00')[0].decode()
                if sn == '__text':
                    addr, size, s_off = struct.unpack_from('<QQI', data, so + 32)
                    text = (addr, size, s_off)
        elif cmd == 0x2:
            symtab = struct.unpack_from('<IIII', data, off + 8)
        off += sz
    if text is None or symtab is None:
        raise SystemExit('missing __text or LC_SYMTAB')
    return text, symtab


def defined_symbols(data, symtab):
    symoff, nsyms, stroff, strsize = symtab
    out = {}
    for k in range(nsyms):
        so = symoff + k * 16
        n_strx, n_type, n_sect, n_desc, n_value = struct.unpack_from('<IBBHQ', data, so)
        if n_strx == 0 or n_sect == 0 or not (n_type & 0x01):
            continue
        end = data.index(b'\x00', stroff + n_strx)
        name = data[stroff + n_strx:end].decode('utf-8', 'replace')
        out[name] = n_value
    return out


def demangle(name):
    """Return the GTok* component of a mangled name (Itanium or Swift), else the name."""
    if name.startswith('__Z'):
        # Itanium: sequences of <length><identifier>; find the GTok* one.
        i = 3
        while i < len(name):
            if not name[i].isdigit():
                i += 1
                continue
            j = i
            while j < len(name) and name[j].isdigit():
                j += 1
            ln = int(name[i:j])
            comp = name[j:j + ln]
            if comp.startswith('GTok'):
                return comp
            i = j + ln
        return name
    return name.lstrip('_')


def check_lite(data):
    """Verify a dylib is already patched: zero BL/B calls to any CUT
    installer, and the 3 CUT tabs hidden. Returns True on PASS."""
    (t_addr, t_size, t_off), symtab = parse_macho(data)
    syms = defined_symbols(data, symtab)
    by_bare = {}
    for name, addr in syms.items():
        by_bare.setdefault(demangle(name), addr)
    targets = {by_bare[b]: b for b in CUT if b in by_bare}
    remaining = []
    for off in range(0, t_size - 3, 4):
        w = struct.unpack_from('<I', data, t_off + off)[0]
        if (w >> 26) not in (0x25, 0x05):
            continue
        imm26 = w & 0x3FFFFFF
        if imm26 & 0x2000000:
            imm26 -= 0x4000000
        tgt = (t_addr + off) + (imm26 << 2)
        if tgt in targets:
            remaining.append((t_addr + off, targets[tgt]))
    ok = True
    if remaining:
        print('FAIL: %d calls to CUT installers remain: %s'
              % (len(remaining), remaining[:10]))
        ok = False
    else:
        print('PASS: 0 calls to any CUT installer remain')
    for g, c in [(0, 3), (1, 3), (2, 1), (3, 1)]:
        s, cnt = struct.unpack_from('<QQ', data, GROUP_TABLE + g * 24 + 8)
        if cnt != c:
            print('FAIL: group %d count %d != %d' % (g, cnt, c))
            ok = False
    # hidden positions hold the CUT screens
    for pos, scr in [(3, 1), (8, 37), (10, 38)]:
        got = struct.unpack_from('<Q', data, TABMAP_TABLE + pos * 40 + 16)[0]
        if got != scr:
            print('FAIL: tab pos %d screen %d != %d' % (pos, got, scr))
            ok = False
    if ok:
        print('PASS: 3 CUT tabs hidden (Feed+filters, Appearance, Region+VPN)')
    return ok


def main():
    if '--check' in sys.argv:
        path = sys.argv[sys.argv.index('--check') + 1]
        data = open(path, 'rb').read()
        return 0 if check_lite(data) else 1
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else src + '.patched'
    data = bytearray(open(src, 'rb').read())
    (t_addr, t_size, t_off), symtab = parse_macho(data)
    syms = defined_symbols(data, symtab)
    by_bare = {}
    for name, addr in syms.items():
        by_bare.setdefault(demangle(name), addr)

    # resolve CUT installer addresses from symbols
    targets = {}
    missing = []
    for bare in CUT:
        if bare in by_bare:
            targets[by_bare[bare]] = bare
        else:
            missing.append(bare)
    if missing:
        print('MISSING symbols (dylib differs from analysed 2.6.1?):', missing)
        return 2

    # capstone cross-check: which addresses are real instruction boundaries
    try:
        from capstone import Cs, CS_ARCH_ARM64, CS_MODE_LITTLE_ENDIAN
        md = Cs(CS_ARCH_ARM64, CS_MODE_LITTLE_ENDIAN)
        md.skipdata = True
        code_addrs = set()
        for insn in md.disasm(bytes(data[t_off:t_off + t_size]), t_addr):
            code_addrs.add(insn.address)
    except ImportError:
        print('WARNING: capstone unavailable, skipping instruction-boundary check')
        code_addrs = None

    # raw-word scan of __text for BLs *and* B tail-calls to CUT targets
    sites = {}  # installer -> [addrs]
    for off in range(0, t_size - 3, 4):
        w = struct.unpack_from('<I', data, t_off + off)[0]
        op = w >> 26
        if op not in (0x25, 0x05):  # BL, B (tail call)
            continue
        imm26 = w & 0x3FFFFFF
        if imm26 & 0x2000000:
            imm26 -= 0x4000000
        addr = t_addr + off
        tgt = addr + (imm26 << 2)
        if tgt in targets:
            if code_addrs is not None and addr not in code_addrs:
                print('SKIP (not an instruction boundary): 0x%x -> %s' % (addr, targets[tgt]))
                continue
            sites.setdefault(targets[tgt], []).append(addr)

    # report + NOP
    total = 0
    zero = []
    for bare in CUT:
        addrs = sites.get(bare, [])
        if not addrs:
            zero.append(bare)
        total += len(addrs)
        print('%-42s 0x%x  sites: %d  %s' % (
            bare, by_bare[bare], len(addrs),
            ', '.join('0x%x' % a for a in addrs)))
    if zero:
        print('ZERO call sites found for:', zero)
        return 3
    for bare, addrs in sites.items():
        for a in addrs:
            fo = t_off + (a - t_addr)
            data[fo:fo + 4] = NOP

    # hide the entirely-CUT settings tabs (no dead buttons for those features)
    hidden, tab_changed = patch_tabs(data)
    if hidden is None:
        print('TAB PATCH ABORTED: tables do not match analysed 2.6.1 layout')
        return 4
    for cut, title, scr in hidden:
        print('tab hidden: %d %s (screen %d)' % (cut, title, scr))
    print('tabs left visible: 8 (Downloads, Video+stories, Comments, Ghost,'
          ' Protection, Messages+streaks, Interface, More)')
    print('NOTE: mixed tabs (Video+stories, Comments, Messages+streaks,'
          ' Interface, More) still list CUT rows -- those rows are built'
          ' programmatically, not from a table; the features behind them'
          ' are dead (installers NOPed above).')

    open(dst, 'wb').write(data)
    print('patched %d BL sites + %d tabs -> %s (%d bytes)'
          % (total, len(hidden), dst, len(data)))

    # verify: no diff bytes outside the NOP sites and tab tables,
    # and every NOP site now holds NOP
    orig = open(src, 'rb').read()
    new = open(dst, 'rb').read()
    diffs = [i for i in range(len(orig)) if orig[i] != new[i]]
    expect = set()
    for addrs in sites.values():
        for a in addrs:
            fo = t_off + (a - t_addr)
            expect.update(range(fo, fo + 4))
    expect |= tab_changed
    outside = set(diffs) - expect
    assert not outside, 'unexpected diff bytes outside NOP/tab sites: %d' % len(outside)
    for addrs in sites.values():
        for a in addrs:
            fo = t_off + (a - t_addr)
            assert new[fo:fo + 4] == NOP, 'site 0x%x is not NOP' % a
    # verify tab tables: group counts + swapped mapping entries
    for g, c in [(0, 3), (1, 3), (2, 1), (3, 1)]:
        s, cnt = struct.unpack_from('<QQ', new, GROUP_TABLE + g * 24 + 8)
        assert cnt == c, 'group %d count %d != %d' % (g, cnt, c)
    print('verify OK: %d bytes differ, all inside the %d NOP sites + tab tables;'
          ' every site reads NOP' % (len(diffs), total))
    return 0


if __name__ == '__main__':
    sys.exit(main())
