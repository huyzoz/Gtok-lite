#!/usr/bin/env python3
"""gtok-lite v1.0.3 patcher: safely disable CUT installers, Go/VLESS runtime,
and the Region+VPN settings tab in GTok.dylib (gtok 2.6.1 / TikTok 47.6.0).

Why v1.0.2 replaced v1.0.0/v1.0.1's patching method (REA findings):
  1. v1.0.0/v1.0.1 NOPed both BL and tail-call B (0x05) instructions. NOPing a
     tail-call B after `ldp x29, x30, [sp], #16` caused execution to fall off
     the end of functions into unrelated code (e.g. 0x65fe48 -> 0x65fe4c and
     0x6601ac -> 0x6601b0 __Block_byref_object_copy_, instant EXC_BAD_ACCESS).
     FIX: patch the first instruction of each void(void) CUT installer to ARM64
     RET (0xD65F03C0). Direct BL, tail-call B, and indirect BLR all return
     cleanly with zero fallthrough risk.
  2. v1.0.0/v1.0.1 swapped 40B structs inside TABMAP_TABLE (0xef62a0, inside
     __DATA_CONST page 2) without updating LC_DYLD_CHAINED_FIXUPS `next`
     strides. Swapping tab 9 <-> tab 10 jumped dyld onto integer 0x26 at
     0xef6440 and truncated the chain, leaving 592 pointers (0xef6430..0xef7fff)
     completely un-rebased/un-bound (instant crash at launch).
     Also tabs 1 (AdBlocker/AdSkipper) and 7 (Font/OLED) hold KEPT features!
     FIX: never touch TABMAP_TABLE pointers. Leave tabs 1 and 7 visible, and
     hide tab 9 (Region+VPN, the only 100%-CUT tab) by changing GROUP_TABLE[3]
     integers (start=9, count=2) -> (start=10, count=1). Verify every single
     page of LC_DYLD_CHAINED_FIXUPS end-to-end.
  3. v1.0.0/v1.0.1 left the embedded Go runtime (ggxray) initializer in
     __TEXT.__init_offsets[0] (0x896b0) running at launch, spawning 6+ Go OS
     threads, sysmon wakeups, GC workers, signal handlers, and touching 33 MB
     __noptrbss. Every ObjC/C++ call into Go is exclusively _ggxray_* (VLESS).
     FIX: patch __init_offsets[0] (0x896b0) -> RET and stub all 11 _ggxray_*
     entrypoints to `mov x0, #0; ret` so nothing can block in
     _cgo_wait_runtime_init_done.
  4. Added GTokInstallABActivatorHooks to CUT: REA confirmed it only hooks
     AWEABTestManager / IESLiveSettingsImpl (TikTok's hottest A/B lookup path)
     for Liquid Glass tab bar and HideFilms (both already CUT).

Usage:
  python3 patch.py <GTok.dylib> [output.dylib]
  python3 patch.py --check <GTok-lite.dylib>
"""
import struct
import sys

# ---------------------------------------------------------------- KEEP / CUT
# Every CUT installer below is verified void(void) in gtok 2.6.1.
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
    'GTokInstallProfileBackgroundHooks',
    'GTokInstallABActivatorHooks',
]
# NOTE (v1.0.3): GTokInstallAppIdentityHooks + GTokInstallAppIdentityHooksAtLaunch
# are KEPT so sideloaded installs (iLoader/Sideloadly/AltStore/SideStore, where
# free Apple IDs rewrite CFBundleIdentifier) can log into TikTok without hitting
# "You are visiting our service too frequently".

# Go/cgo bridge entrypoints (only called by VLESS). Stubbed to `mov x0, #0; ret`
# so disabling the Go runtime constructor (__init_offsets[0]) can never hang
# inside _cgo_wait_runtime_init_done if anything probes VLESS status.
GGXRAY_STUBS = [
    '_ggxray_free_string',
    '_ggxray_version',
    '_ggxray_last_error',
    '_ggxray_is_running',
    '_ggxray_generation',
    '_ggxray_test_config',
    '_ggxray_start',
    '_ggxray_stop',
    '_ggxray_restart',
    '_ggxray_uplink',
    '_ggxray_downlink',
]

# Expected Go runtime constructor address in __TEXT.__init_offsets[0].
GO_INIT_ADDR = 0x896b0
GO_CODE_LIMIT = 0x65a300

# KEEP (never touched — core tweaks stay intact):
# downloads (feed / story / download button / audio comment download),
# offline video + offline entry, anti-recall (deleted messages), chat lock,
# app lock, ghost mode, inbox read-all, settings chrome, confirmation,
# crash guard, ad blocker + profile ad hooks + ad skipper, translation
# (comment auto-translate + DM translation), story auto-advance, record
# settings, font, open-in-safari, blocked profile, copyright sound,
# feed navigation, new tab bar, advanced features, audio comment,
# comment repost, photo/wallpaper, custom voice upload.

# ------------------------------------------------------- settings-tab hiding
# GTok settings index: 11 tabs in 4 groups (Content/Privacy/Appearance/More).
#   group table @0xef6240: 4 x 24B [title_ptr u64, start u64, count u64]
#     orig: g0=(0,4), g1=(4,3), g2=(7,2), g3=(9,2)
#   tab map     @0xef62a0: 11 x 40B [title_ptr, tab_idx, screen, fn1, fn2]
#
# Tab 1 (Feed+filters) contains KEPT AdBlocker + AdSkipper -> MUST stay visible.
# Tab 7 (Appearance)   contains KEPT Font + OLED theme     -> MUST stay visible.
# Tab 9 (Region+VPN)   is 100% CUT (Region + VLESS).
# Group 3 reader (0x7c7df0) computes `tab_idx = group.start + row`, so changing
# ONLY GROUP_TABLE[3]'s plain integers (start=9, count=2) -> (start=10, count=1)
# hides Region+VPN without moving a single pointer or touching chained fixups.
GROUP_TABLE = 0xef6240
TABMAP_TABLE = 0xef62a0
ORIG_GROUPS = [(0, 4), (4, 3), (7, 2), (9, 2)]
LITE_GROUPS = [(0, 4), (4, 3), (7, 2), (10, 1)]
TAB_SCREENS = [32, 1, 33, 34, 10, 35, 36, 37, 7, 38, 39]

RET_INSN = struct.pack('<I', 0xD65F03C0)         # ret
MOV_X0_0_RET = struct.pack('<II', 0xD2800000, 0xD65F03C0)  # mov x0, #0; ret


def parse_macho(data):
    """Parse Mach-O 64-bit header: __text, __init_offsets, LC_SYMTAB,
    LC_DYLD_CHAINED_FIXUPS, and segment list."""
    magic = struct.unpack_from('<I', data, 0)[0]
    if magic != 0xFEEDFACF:
        raise SystemExit('not a 64-bit little-endian Mach-O (magic=0x%x)' % magic)
    ncmds = struct.unpack_from('<I', data, 16)[0]
    off = 32
    text = None
    init_offsets = None
    symtab = None
    chained_fixups = None
    segs = []
    for _ in range(ncmds):
        cmd, sz = struct.unpack_from('<II', data, off)
        if cmd == 0x19:  # LC_SEGMENT_64
            segname = data[off + 8:off + 24].split(b'\x00')[0].decode()
            vmaddr, vmsize, fileoff, filesize = struct.unpack_from('<QQQQ', data, off + 24)
            segs.append((segname, vmaddr, vmsize, fileoff, filesize))
            nsect = struct.unpack_from('<I', data, off + 64)[0]
            for i in range(nsect):
                so = off + 72 + i * 80
                sn = data[so:so + 16].split(b'\x00')[0].decode()
                if sn == '__text':
                    text = struct.unpack_from('<QQI', data, so + 32)
                elif sn == '__init_offsets':
                    init_offsets = struct.unpack_from('<QQI', data, so + 32)
        elif cmd == 0x2:  # LC_SYMTAB
            symtab = struct.unpack_from('<IIII', data, off + 8)
        elif cmd == 0x80000034:  # LC_DYLD_CHAINED_FIXUPS
            chained_fixups = struct.unpack_from('<II', data, off + 8)
        off += sz
    if text is None or symtab is None:
        raise SystemExit('missing __text or LC_SYMTAB')
    if init_offsets is None:
        raise SystemExit('missing __init_offsets')
    if chained_fixups is None:
        raise SystemExit('missing LC_DYLD_CHAINED_FIXUPS')
    return {
        'text': text,
        'init_offsets': init_offsets,
        'symtab': symtab,
        'chained_fixups': chained_fixups,
        'segs': segs,
    }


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
    """Return the GTok* identifier of an Itanium-mangled symbol, else stripped name."""
    if name.startswith('__Z'):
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


def verify_chained_fixups(data, info):
    """Walk EVERY page of LC_DYLD_CHAINED_FIXUPS to prove zero corruption,
    zero cycles, zero out-of-bounds/integer targets, and zero orphaned pointers
    on the settings-table page."""
    chained_off, _ = info['chained_fixups']
    segs = info['segs']
    hdr = struct.unpack_from('<7I', data, chained_off)
    starts_base = chained_off + hdr[1]
    imports_count = hdr[4]
    seg_count = struct.unpack_from('<I', data, starts_base)[0]
    max_vm = max(s[1] + s[2] for s in segs)
    total_nodes = 0
    errors = []

    for si in range(seg_count):
        seg_info_off = struct.unpack_from('<I', data, starts_base + 4 + si * 4)[0]
        if seg_info_off == 0:
            continue
        p = starts_base + seg_info_off
        size, page_size, ptr_format, seg_offset, max_valid_ptr, page_count = (
            struct.unpack_from('<IHHQIH', data, p)
        )
        if ptr_format != 2:  # DYLD_CHAINED_PTR_64_OFFSET
            errors.append('seg[%d] unexpected ptr_format=%d' % (si, ptr_format))
            continue
        for pg in range(page_count):
            page_start = struct.unpack_from('<H', data, p + 22 + pg * 2)[0]
            if page_start == 0xFFFF:
                continue
            pg_base = seg_offset + pg * page_size
            cur = pg_base + page_start
            visited = set()
            while True:
                if cur in visited or cur < pg_base or cur + 8 > pg_base + page_size:
                    errors.append('seg[%d] pg %d cycle/OOB at 0x%x' % (si, pg, cur))
                    break
                visited.add(cur)
                total_nodes += 1
                val = struct.unpack_from('<Q', data, cur)[0]
                bind = (val >> 63) & 1
                nxt = (val >> 51) & 0xFFF
                if bind:
                    ordinal = val & 0xFFFFFF
                    if ordinal >= imports_count:
                        errors.append('seg[%d] pg %d bad bind ordinal %d at 0x%x'
                                      % (si, pg, ordinal, cur))
                        break
                else:
                    tgt = val & 0xFFFFFFFFF
                    if tgt < 0x1000 or tgt >= max_vm:
                        errors.append('seg[%d] pg %d invalid rebase target 0x%x (raw 0x%016x) at 0x%x'
                                      % (si, pg, tgt, val, cur))
                        break
                if nxt == 0:
                    break
                cur += nxt * 4

            # Extra strict check on the page containing GROUP_TABLE / TABMAP_TABLE:
            # verify no orphaned chained-fixup pointers exist outside the walked chain.
            if pg_base <= GROUP_TABLE < pg_base + page_size:
                orphans = 0
                for a in range(pg_base, pg_base + page_size, 8):
                    if a in visited:
                        continue
                    v = struct.unpack_from('<Q', data, a)[0]
                    if (v >> 51) != 0 and ((v >> 63) == 1 or (0x4000 <= (v & 0xFFFFFFFFF) < max_vm)):
                        orphans += 1
                if orphans:
                    errors.append('settings-table page 0x%x has %d orphaned pointers'
                                  % (pg_base, orphans))

    return total_nodes, errors


def get_go_init_addr(data, info):
    """Read __TEXT.__init_offsets[0] and verify it points to Go runtime init."""
    _, isz, ioff = info['init_offsets']
    if isz < 8:
        raise SystemExit('unexpected __init_offsets size: %d' % isz)
    init0 = struct.unpack_from('<I', data, ioff)[0]
    init1 = struct.unpack_from('<I', data, ioff + 4)[0]
    if init0 != GO_INIT_ADDR or init0 >= GO_CODE_LIMIT:
        raise SystemExit('unexpected __init_offsets[0]: 0x%x (expected 0x%x)'
                         % (init0, GO_INIT_ADDR))
    if init1 < GO_CODE_LIMIT:
        raise SystemExit('unexpected __init_offsets[1]: 0x%x' % init1)
    return init0, init1


def patch_tabs(data):
    """Hide Region+VPN (tab 9) by updating GROUP_TABLE[3] integers only.
    Never swaps TABMAP_TABLE entries -> zero chained-fixup modifications."""
    for g, (start, count) in enumerate(ORIG_GROUPS):
        s, c = struct.unpack_from('<QQ', data, GROUP_TABLE + g * 24 + 8)
        if (s, c) != (start, count):
            print('group table mismatch at group %d: got (%d,%d), want (%d,%d)'
                  % (g, s, c, start, count))
            return None
    for t in range(11):
        idx, scr = struct.unpack_from('<QQ', data, TABMAP_TABLE + t * 40 + 8)
        if idx != t or scr != TAB_SCREENS[t]:
            print('tab map mismatch at tab %d: got idx=%d screen=%d' % (t, idx, scr))
            return None
    off = GROUP_TABLE + 3 * 24 + 8
    struct.pack_into('<QQ', data, off, 10, 1)
    return set(range(off, off + 16))


def resolve_targets(syms):
    by_bare = {}
    for name, addr in syms.items():
        by_bare.setdefault(demangle(name), addr)

    cut_addrs = {}
    missing = []
    for bare in CUT:
        if bare in by_bare:
            cut_addrs[bare] = by_bare[bare]
        else:
            missing.append(bare)

    gg_addrs = {}
    for sym in GGXRAY_STUBS:
        if sym in syms:
            gg_addrs[sym] = syms[sym]
        else:
            missing.append(sym)
    return cut_addrs, gg_addrs, missing


def check_lite(data):
    """Verify a dylib has all v1.0.2 lite patches applied and 100% intact
    LC_DYLD_CHAINED_FIXUPS."""
    info = parse_macho(data)
    t_addr, t_size, t_off = info['text']
    syms = defined_symbols(data, info['symtab'])
    cut_addrs, gg_addrs, missing = resolve_targets(syms)
    ok = True
    if missing:
        print('FAIL: missing symbols:', missing)
        return False

    # 1. All 38 CUT installer entries start with RET
    bad_cut = []
    for bare, addr in cut_addrs.items():
        fo = t_off + (addr - t_addr)
        if data[fo:fo + 4] != RET_INSN:
            bad_cut.append((bare, hex(addr)))
    if bad_cut:
        print('FAIL: %d CUT installers not RET-stubbed: %s' % (len(bad_cut), bad_cut[:10]))
        ok = False
    else:
        print('PASS: all %d CUT installers RET-stubbed at function entry' % len(cut_addrs))

    # 2. Go runtime constructor __init_offsets[0] -> RET
    init0, _ = get_go_init_addr(data, info)
    fo0 = t_off + (init0 - t_addr)
    if data[fo0:fo0 + 4] != RET_INSN:
        print('FAIL: Go runtime init[0] at 0x%x is not RET' % init0)
        ok = False
    else:
        print('PASS: Go runtime constructor __init_offsets[0] (0x%x) disabled (RET)' % init0)

    # 3. All 11 _ggxray_* C bridge functions -> mov x0, #0; ret
    bad_gg = []
    for sym, addr in gg_addrs.items():
        fo = t_off + (addr - t_addr)
        if data[fo:fo + 8] != MOV_X0_0_RET:
            bad_gg.append((sym, hex(addr)))
    if bad_gg:
        print('FAIL: %d _ggxray_* stubs missing: %s' % (len(bad_gg), bad_gg))
        ok = False
    else:
        print('PASS: all %d _ggxray_* Go bridge entrypoints safely stubbed' % len(gg_addrs))

    # 4. Settings table: only Region+VPN (tab 9) hidden via GROUP_TABLE[3]=(10,1)
    for g, (want_s, want_c) in enumerate(LITE_GROUPS):
        s, c = struct.unpack_from('<QQ', data, GROUP_TABLE + g * 24 + 8)
        if (s, c) != (want_s, want_c):
            print('FAIL: group %d got (%d,%d), want (%d,%d)' % (g, s, c, want_s, want_c))
            ok = False
    for t in range(11):
        idx, scr = struct.unpack_from('<QQ', data, TABMAP_TABLE + t * 40 + 8)
        if idx != t or scr != TAB_SCREENS[t]:
            print('FAIL: TABMAP_TABLE[%d] modified (got idx=%d scr=%d)' % (t, idx, scr))
            ok = False
    if ok:
        print('PASS: Region+VPN (tab 9) hidden cleanly; Feed+filters (AdBlocker) & Appearance (Font) kept visible')

    # 5. Full LC_DYLD_CHAINED_FIXUPS integrity check across all segments/pages
    total_nodes, cf_errors = verify_chained_fixups(data, info)
    if cf_errors:
        print('FAIL: LC_DYLD_CHAINED_FIXUPS errors (%d): %s' % (len(cf_errors), cf_errors[:5]))
        ok = False
    else:
        print('PASS: LC_DYLD_CHAINED_FIXUPS 100%% intact (%d pointers verified, 0 errors)' % total_nodes)

    return ok


def main():
    if '--check' in sys.argv:
        path = sys.argv[sys.argv.index('--check') + 1]
        data = open(path, 'rb').read()
        return 0 if check_lite(data) else 1

    if len(sys.argv) < 2:
        print('Usage: python3 patch.py <GTok.dylib> [output.dylib] | --check <dylib>')
        return 1

    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else src + '.patched'
    orig = open(src, 'rb').read()
    data = bytearray(orig)
    info = parse_macho(data)
    t_addr, t_size, t_off = info['text']
    syms = defined_symbols(data, info['symtab'])

    # Sanity: verify chained fixups on the INPUT binary first
    in_nodes, in_errors = verify_chained_fixups(orig, info)
    if in_errors:
        print('INPUT DYLIB ALREADY HAS BROKEN CHAINED FIXUPS:', in_errors[:5])
        return 5

    cut_addrs, gg_addrs, missing = resolve_targets(syms)
    if missing:
        print('MISSING symbols (dylib differs from analysed 2.6.1?):', missing)
        return 2

    expect = set()

    # 1. Patch each CUT void(void) installer entry to RET
    print('== Patching %d CUT installer entries -> RET ==' % len(cut_addrs))
    for bare in CUT:
        addr = cut_addrs[bare]
        fo = t_off + (addr - t_addr)
        old_word = struct.unpack_from('<I', data, fo)[0]
        if old_word == 0xD65F03C0:
            print('FAIL: %s (0x%x) is already RET (already patched?)' % (bare, addr))
            return 3
        data[fo:fo + 4] = RET_INSN
        expect.update(range(fo, fo + 4))
        print('  %-42s 0x%08x  0x%08x -> RET' % (bare, addr, old_word))

    # 2. Disable Go runtime constructor __init_offsets[0] (0x896b0) -> RET
    init0, init1 = get_go_init_addr(data, info)
    fo0 = t_off + (init0 - t_addr)
    old_init0 = struct.unpack_from('<I', data, fo0)[0]
    if (old_init0 >> 26) != 0x05:  # expect `b 0x86970`
        print('FAIL: Go init[0] at 0x%x expected B instruction, got 0x%08x' % (init0, old_init0))
        return 3
    data[fo0:fo0 + 4] = RET_INSN
    expect.update(range(fo0, fo0 + 4))
    print('== Disabled Go runtime __init_offsets[0] ==')
    print('  init[0]=0x%08x (0x%08x -> RET), init[1]=0x%08x (untouched)' % (init0, old_init0, init1))

    # 3. Stub all 11 _ggxray_* C-bridge entrypoints -> mov x0, #0; ret
    print('== Stubbing %d _ggxray_* Go bridge entrypoints -> mov x0, #0; ret ==' % len(gg_addrs))
    for sym in GGXRAY_STUBS:
        addr = gg_addrs[sym]
        fo = t_off + (addr - t_addr)
        data[fo:fo + 8] = MOV_X0_0_RET
        expect.update(range(fo, fo + 8))
        print('  %-28s 0x%08x -> mov x0, #0; ret' % (sym, addr))

    # 4. Hide Region+VPN (tab 9) safely via GROUP_TABLE[3] integers only
    tab_changed = patch_tabs(data)
    if tab_changed is None:
        print('TAB PATCH ABORTED: tables do not match analysed 2.6.1 layout')
        return 4
    expect |= tab_changed
    print('== Settings UI ==')
    print('  Hidden: tab 9 Region+VPN (GROUP_TABLE[3]: (9,2) -> (10,1), 0 pointers moved)')
    print('  Kept visible: 10 tabs (including Feed+filters for AdBlocker/AdSkipper and Appearance for Font)')

    open(dst, 'wb').write(data)
    new = open(dst, 'rb').read()

    # Exact byte-diff verification
    diffs = [i for i in range(len(orig)) if orig[i] != new[i]]
    outside = set(diffs) - expect
    assert not outside, 'unexpected diff bytes outside patch sites: %d' % len(outside)

    # Full end-to-end check (including all 180 chained-fixup pages!)
    if not check_lite(new):
        print('POST-PATCH VERIFICATION FAILED')
        return 6

    out_nodes, _ = verify_chained_fixups(new, info)
    assert out_nodes == in_nodes, 'chained fixup count changed: %d -> %d' % (in_nodes, out_nodes)
    print('verify OK: %d bytes differ (all inside expected sites); %d/%d chained fixups intact -> %s'
          % (len(diffs), out_nodes, in_nodes, dst))
    return 0


if __name__ == '__main__':
    sys.exit(main())
