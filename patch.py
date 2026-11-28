#!/usr/bin/env python3
"""gtok-lite v1.0.4 patcher: standalone dylib builder with 100% native
Vietnamese UI localization, Go/VLESS kill, and cross-version stability patches
for GTok.dylib (gtok 2.6.1).

What v1.0.4 adds on top of v1.0.2/v1.0.3:
  1. 100% Native Vietnamese UI by default (Vietnamese only, zero Google Translate):
     - Embeds 1,261 UTF-16LE Vietnamese strings (all 1,253 Russian UI CFStrings +
       8 English language-UI CFStrings from vi_locale.json) into the dead Go
       __TEXT.__text region (0x10000.., 82 KB out of 6.6 MB dead code).
     - Rewrites each CFString's flags -> 0x7d0 (UTF-16LE), length -> UTF-16 code
       units, and data_ptr target -> Vietnamese string offset while preserving
       the top 28 LC_DYLD_CHAINED_FIXUPS bits (bind/high8/next stride intact!).
     - Patches GTokLocalize(NSString*) -> `B _objc_retainAutoreleaseReturnValue`
       (exact ARM64 ARC fast-path tail call, zero dictionary/network overhead).
     - Locks GTokCurrentLanguage() -> 0, GTokLanguageWasChosen() -> 1,
       GTokSelectedCustomLanguageCode() -> nil (ignores any old Google Translate
       preference in NSUserDefaults), and stubs GTokSetLanguage /
       GTokSelectCustomLanguage -> RET.
     - Asserts 100% printf/ObjC format-specifier parity on every single string
       and 0 remaining untranslated Cyrillic UI CFStrings.
  2. Additional cross-version & low-RAM stability cuts (38 CUT installers total):
     - GTokInstallFeedActionSideHooks (leftover from already-cut InterfaceCustomization).
     - GTokInstallRecordSettingsHooks (disables VEAdaptivePerfManager thermal/RAM
       throttling on A10 devices and hooks version-sensitive camera internals).
  3. Kept from v1.0.2/v1.0.3:
     - Function-entry RET patching on all 38 void(void) CUT installers (zero
       tail-call B fallthrough crashes).
     - Go runtime constructor __init_offsets[0] (0x896b0) -> RET + all 11
       _ggxray_* C-bridge entrypoints -> `mov x0, #0; ret` (0 Go threads).
     - GTokInstallAppIdentityHooks + AtLaunch KEPT (sideload/login compatibility).
     - Region+VPN (tab 9) hidden via GROUP_TABLE[3] integers (9,2) -> (10,1)
       only (zero TABMAP_TABLE pointer swaps; Feed+filters & Appearance visible).
     - End-to-end LC_DYLD_CHAINED_FIXUPS verification across all 106,815 pointers.

Usage:
  python3 patch.py <GTok.dylib> [output.dylib]
  python3 patch.py --check <GTok-lite.dylib>
"""
import json
import os
import re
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
    'GTokInstallFeedActionSideHooks',
    'GTokInstallRecordSettingsHooks',
]
# NOTE (v1.0.3+): GTokInstallAppIdentityHooks + GTokInstallAppIdentityHooksAtLaunch
# are KEPT for login stability across both sideloaded and TrollFools-injected installs.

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

# Dead Go __TEXT.__text space reused for the native UTF-16LE Vietnamese string pool.
# Go code spans 0x4000..0x6597a0 and is completely unreachable once __init_offsets[0]
# (0x896b0) and all 11 _ggxray_* C entrypoints are stubbed. Pool is ~84 KB
# (0x10000..0x25000), safely below GO_INIT_ADDR (0x896b0).
VI_POOL_START = 0x10000
VI_POOL_LIMIT = GO_INIT_ADDR - 0x1000

# Language functions patched to lock native Vietnamese 100% (zero Google Translate).
LANG_SYM_LOCALIZE = '__Z12GTokLocalizeP8NSString'
LANG_SYM_CURRENT = '__Z19GTokCurrentLanguagev'
LANG_SYM_WAS_CHOSEN = '__Z21GTokLanguageWasChosenv'
LANG_SYM_CUSTOM_CODE = '__Z30GTokSelectedCustomLanguageCodev'
LANG_SYM_SET_LANG = '__Z15GTokSetLanguage12GTokLanguage'
LANG_SYM_SELECT_CUSTOM = '__Z24GTokSelectCustomLanguageP8NSString'

# KEEP (never touched — core tweaks stay intact across TikTok versions):
# AppIdentity, downloads (feed / story / download button / audio comment download),
# offline video + offline entry, anti-recall (deleted messages), chat lock,
# app lock, ghost mode, inbox read-all, settings chrome, confirmation,
# crash guard, ad blocker + profile ad hooks + ad skipper, translation
# (comment auto-translate + DM translation), story auto-advance, font,
# open-in-safari, blocked profile, copyright sound, feed navigation,
# new tab bar, advanced features, audio comment, comment repost,
# photo/wallpaper, custom voice upload.

# ------------------------------------------------------- settings-tab hiding
# GTok settings index: 11 tabs in 4 groups (Content/Privacy/Appearance/More).
#   group table @0xef6240: 4 x 24B [title_ptr u64, start u64, count u64]
#     orig: g0=(0,4), g1=(4,3), g2=(7,2), g3=(9,2)
#   tab map     @0xef62a0: 11 x 40B [title_ptr, tab_idx, screen, fn1, fn2]
GROUP_TABLE = 0xef6240
TABMAP_TABLE = 0xef62a0
ORIG_GROUPS = [(0, 4), (4, 3), (7, 2), (9, 2)]
LITE_GROUPS = [(0, 4), (4, 3), (7, 2), (10, 1)]
TAB_SCREENS = [32, 1, 33, 34, 10, 35, 36, 37, 7, 38, 39]

RET_INSN = struct.pack('<I', 0xD65F03C0)                   # ret
MOV_X0_0_RET = struct.pack('<II', 0xD2800000, 0xD65F03C0)  # mov x0, #0; ret
MOV_W0_0_RET = struct.pack('<II', 0x52800000, 0xD65F03C0)  # mov w0, #0; ret
MOV_W0_1_RET = struct.pack('<II', 0x52800020, 0xD65F03C0)  # mov w0, #1; ret

CYR_RE = re.compile(r'[\u0400-\u04FF]')
FMT_RE = re.compile(
    r'%(?:%|(?:\d+\$)?[-+#0 ]*(?:\d+|\*)?(?:\.(?:\d+|\*))?(?:hh|h|ll|l|z|t|j)?[@dDuUxXoOfeEgGcCsSpaAF])'
)


def encode_arm64_b(src_pc, dst_pc):
    """Encode an unconditional ARM64 branch `B dst_pc` from src_pc."""
    delta = dst_pc - src_pc
    if delta % 4 != 0 or not (-0x8000000 <= delta < 0x8000000):
        raise SystemExit('ARM64 B target out of range: 0x%x -> 0x%x' % (src_pc, dst_pc))
    return struct.pack('<I', 0x14000000 | ((delta >> 2) & 0x3FFFFFF))


def load_vi_locale():
    locale_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'vi_locale.json')
    if not os.path.isfile(locale_path):
        raise SystemExit('missing vi_locale.json beside patch.py: %s' % locale_path)
    with open(locale_path, 'r', encoding='utf-8') as f:
        obj = json.load(f)
    entries = {int(k, 16): v for k, v in obj['entries'].items()}
    skip_offs = {int(x, 16) for x in obj.get('skip_offsets', [])}
    return entries, skip_offs


def parse_macho(data):
    """Parse Mach-O 64-bit header: __text, __stubs, __init_offsets, __cfstring,
    LC_SYMTAB, LC_DYLD_CHAINED_FIXUPS, and segment list."""
    magic = struct.unpack_from('<I', data, 0)[0]
    if magic != 0xFEEDFACF:
        raise SystemExit('not a 64-bit little-endian Mach-O (magic=0x%x)' % magic)
    ncmds = struct.unpack_from('<I', data, 16)[0]
    off = 32
    text = None
    stubs = None
    init_offsets = None
    cfstring = None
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
                if segname == '__TEXT' and sn == '__text':
                    text = struct.unpack_from('<QQI', data, so + 32)
                elif segname == '__TEXT' and sn == '__stubs':
                    stubs = struct.unpack_from('<QQI', data, so + 32)
                elif segname == '__TEXT' and sn == '__init_offsets':
                    init_offsets = struct.unpack_from('<QQI', data, so + 32)
                elif segname == '__DATA_CONST' and sn == '__cfstring':
                    cfstring = struct.unpack_from('<QQI', data, so + 32)
        elif cmd == 0x2:  # LC_SYMTAB
            symtab = struct.unpack_from('<IIII', data, off + 8)
        elif cmd == 0x80000034:  # LC_DYLD_CHAINED_FIXUPS
            chained_fixups = struct.unpack_from('<II', data, off + 8)
        off += sz
    if text is None or symtab is None:
        raise SystemExit('missing __text or LC_SYMTAB')
    if stubs is None:
        raise SystemExit('missing __TEXT.__stubs')
    if init_offsets is None:
        raise SystemExit('missing __init_offsets')
    if cfstring is None:
        raise SystemExit('missing __DATA_CONST.__cfstring')
    if chained_fixups is None:
        raise SystemExit('missing LC_DYLD_CHAINED_FIXUPS')
    return {
        'text': text,
        'stubs': stubs,
        'init_offsets': init_offsets,
        'cfstring': cfstring,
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


def resolve_stub_addr(data, info, target_import):
    """Resolve the exact __TEXT.__stubs address for an imported symbol via
    LC_DYLD_CHAINED_FIXUPS."""
    coff, _ = info['chained_fixups']
    hdr = struct.unpack_from('<7I', data, coff)
    imp_off, sym_off, imp_cnt = coff + hdr[2], coff + hdr[3], hdr[4]
    imports = []
    for i in range(imp_cnt):
        val = struct.unpack_from('<I', data, imp_off + i * 4)[0]
        name_off = val >> 9
        end = data.index(b'\x00', sym_off + name_off)
        imports.append(data[sym_off + name_off:end].decode('utf-8', 'replace'))

    stubs_addr, stubs_size, stubs_off = info['stubs']
    for s in range(0, stubs_size, 12):
        pc = stubs_addr + s
        w0, w1, w2 = struct.unpack_from('<III', data, stubs_off + s)
        if (w0 & 0x9F00001F) == 0x90000010 and (w1 & 0xFFC003FF) == 0xF9400210 and w2 == 0xD61F0200:
            imm = (((w0 >> 5) & 0x7FFFF) << 2) | ((w0 >> 29) & 3)
            if imm & (1 << 20):
                imm -= (1 << 21)
            got_addr = (pc & ~0xFFF) + (imm << 12) + (((w1 >> 10) & 0xFFF) * 8)
            q = struct.unpack_from('<Q', data, got_addr)[0]
            if (q >> 63) & 1:
                ord_idx = q & 0xFFFFFF
                if ord_idx < len(imports) and imports[ord_idx] == target_import:
                    return pc
    raise SystemExit('could not resolve import stub: %s' % target_import)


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


def read_cfstring(data, cf_off):
    """Read and decode a 32-byte CFString struct at file offset cf_off."""
    isa, flags, dptr, length = struct.unpack_from('<QQQQ', data, cf_off)
    str_off = dptr & 0xFFFFFFFFF
    if flags == 0x7d0:
        s = data[str_off:str_off + length * 2].decode('utf-16-le')
    elif flags == 0x7c8:
        s = data[str_off:str_off + length].decode('utf-8')
    else:
        raise ValueError('unsupported CFString flags 0x%x at 0x%x' % (flags, cf_off))
    return flags, dptr, str_off, length, s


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


def patch_vietnamese_locale(data, info, syms, entries, gg_addrs):
    """Embed native UTF-16LE Vietnamese string pool in dead Go __text and
    repoint every UI CFString while preserving LC_DYLD_CHAINED_FIXUPS bits.
    Also lock language functions to 100% native Vietnamese (no Google Translate)."""
    t_addr, t_size, t_off = info['text']
    cf_addr, cf_size, cf_off = info['cfstring']
    cf_end = cf_off + cf_size

    # Verify dead Go pool region does not overlap any _ggxray_* stub or GO_INIT_ADDR
    for sym, addr in gg_addrs.items():
        if VI_POOL_START <= addr < VI_POOL_LIMIT:
            raise SystemExit('VI pool overlaps %s at 0x%x' % (sym, addr))

    expect = set()
    cursor = VI_POOL_START

    for a in sorted(entries.keys()):
        if not (cf_off <= a < cf_end and (a - cf_off) % 32 == 0):
            raise SystemExit('CFString offset 0x%x outside __cfstring' % a)
        item = entries[a]
        want_src = item['src']
        vi_str = item['vi']

        flags, old_dptr, old_str_off, old_len, got_src = read_cfstring(data, a)
        if got_src != want_src:
            raise SystemExit('CFString mismatch at 0x%x: got %r, want %r' % (a, got_src, want_src))
        if CYR_RE.search(vi_str):
            raise SystemExit('Cyrillic found in Vietnamese string at 0x%x: %r' % (a, vi_str))
        if FMT_RE.findall(want_src) != FMT_RE.findall(vi_str):
            raise SystemExit('format specifier mismatch at 0x%x: %r vs %r' % (a, want_src, vi_str))

        u16 = vi_str.encode('utf-16-le')
        code_units = len(u16) // 2
        blob = u16 + b'\x00\x00'
        if len(blob) % 4 != 0:
            blob += b'\x00\x00'
        if cursor + len(blob) > VI_POOL_LIMIT:
            raise SystemExit('Vietnamese pool overflow at 0x%x (limit 0x%x)' % (cursor, VI_POOL_LIMIT))

        fo_str = t_off + (cursor - t_addr)
        data[fo_str:fo_str + len(blob)] = blob
        expect.update(range(fo_str, fo_str + len(blob)))

        # Preserve top 28 bits of DYLD_CHAINED_PTR_64_OFFSET (bind=0, high8=0, next stride)
        new_dptr = (old_dptr & ~0xFFFFFFFFF) | cursor
        struct.pack_into('<QQQ', data, a + 8, 0x7d0, new_dptr, code_units)
        expect.update(range(a + 8, a + 32))
        cursor += len(blob)

    # Patch language functions so Vietnamese is 100% native default with zero Google Translate
    ret_stub = resolve_stub_addr(data, info, '_objc_retainAutoreleaseReturnValue')
    lang_patches = [
        (LANG_SYM_LOCALIZE, encode_arm64_b(syms[LANG_SYM_LOCALIZE], ret_stub)),
        (LANG_SYM_CURRENT, MOV_W0_0_RET),
        (LANG_SYM_WAS_CHOSEN, MOV_W0_1_RET),
        (LANG_SYM_CUSTOM_CODE, MOV_X0_0_RET),
        (LANG_SYM_SET_LANG, RET_INSN),
        (LANG_SYM_SELECT_CUSTOM, RET_INSN),
    ]
    for sym, patch_bytes in lang_patches:
        addr = syms[sym]
        fo = t_off + (addr - t_addr)
        data[fo:fo + len(patch_bytes)] = patch_bytes
        expect.update(range(fo, fo + len(patch_bytes)))

    return expect, cursor - VI_POOL_START, ret_stub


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

    for sym in (
        LANG_SYM_LOCALIZE,
        LANG_SYM_CURRENT,
        LANG_SYM_WAS_CHOSEN,
        LANG_SYM_CUSTOM_CODE,
        LANG_SYM_SET_LANG,
        LANG_SYM_SELECT_CUSTOM,
    ):
        if sym not in syms:
            missing.append(sym)

    return cut_addrs, gg_addrs, missing


def check_lite(data):
    """Verify a dylib has all v1.0.4 lite + native Vietnamese patches applied
    and 100% intact LC_DYLD_CHAINED_FIXUPS."""
    info = parse_macho(data)
    t_addr, t_size, t_off = info['text']
    cf_addr, cf_size, cf_off = info['cfstring']
    syms = defined_symbols(data, info['symtab'])
    cut_addrs, gg_addrs, missing = resolve_targets(syms)
    entries, skip_offs = load_vi_locale()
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
    tabs_ok = True
    for g, (want_s, want_c) in enumerate(LITE_GROUPS):
        s, c = struct.unpack_from('<QQ', data, GROUP_TABLE + g * 24 + 8)
        if (s, c) != (want_s, want_c):
            print('FAIL: group %d got (%d,%d), want (%d,%d)' % (g, s, c, want_s, want_c))
            tabs_ok = False
    for t in range(11):
        idx, scr = struct.unpack_from('<QQ', data, TABMAP_TABLE + t * 40 + 8)
        if idx != t or scr != TAB_SCREENS[t]:
            print('FAIL: TABMAP_TABLE[%d] modified (got idx=%d scr=%d)' % (t, idx, scr))
            tabs_ok = False
    if tabs_ok:
        print('PASS: Region+VPN (tab 9) hidden cleanly; Feed+filters (AdBlocker) & Appearance (Font) kept visible')
    else:
        ok = False

    # 5. Native Vietnamese localization & language lock
    ret_stub = resolve_stub_addr(data, info, '_objc_retainAutoreleaseReturnValue')
    want_lang = [
        (LANG_SYM_LOCALIZE, encode_arm64_b(syms[LANG_SYM_LOCALIZE], ret_stub)),
        (LANG_SYM_CURRENT, MOV_W0_0_RET),
        (LANG_SYM_WAS_CHOSEN, MOV_W0_1_RET),
        (LANG_SYM_CUSTOM_CODE, MOV_X0_0_RET),
        (LANG_SYM_SET_LANG, RET_INSN),
        (LANG_SYM_SELECT_CUSTOM, RET_INSN),
    ]
    bad_lang = []
    for sym, want_bytes in want_lang:
        fo = t_off + (syms[sym] - t_addr)
        if data[fo:fo + len(want_bytes)] != want_bytes:
            bad_lang.append(sym)
    if bad_lang:
        print('FAIL: language lock patches missing: %s' % bad_lang)
        ok = False
    else:
        print('PASS: 100%% Vietnamese language lock active (GTokLocalize -> B 0x%x, zero Google Translate)' % ret_stub)

    bad_vi = []
    for a, item in entries.items():
        flags, _, str_off, _, got = read_cfstring(data, a)
        if flags != 0x7d0 or not (VI_POOL_START <= str_off < VI_POOL_LIMIT) or got != item['vi']:
            bad_vi.append(hex(a))
    if bad_vi:
        print('FAIL: %d Vietnamese CFStrings failed readback: %s' % (len(bad_vi), bad_vi[:10]))
        ok = False
    else:
        print('PASS: all %d native Vietnamese UTF-16LE CFStrings verified in dead Go __text pool' % len(entries))

    leftover_cyr = []
    for i in range(0, cf_size, 32):
        a = cf_off + i
        if a in skip_offs:
            continue
        _, _, _, _, s = read_cfstring(data, a)
        if CYR_RE.search(s):
            leftover_cyr.append((hex(a), s))
    if leftover_cyr:
        print('FAIL: %d untranslated Cyrillic CFStrings remain: %s' % (len(leftover_cyr), leftover_cyr[:5]))
        ok = False
    else:
        print('PASS: 0 untranslated Cyrillic UI CFStrings remain across all %d CFStrings' % (cf_size // 32))

    # 6. Full LC_DYLD_CHAINED_FIXUPS integrity check across all segments/pages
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
    entries, _ = load_vi_locale()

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

    # 5. Embed 100% native Vietnamese UI localization (zero Google Translate)
    vi_changed, pool_bytes, ret_stub = patch_vietnamese_locale(data, info, syms, entries, gg_addrs)
    expect |= vi_changed
    print('== Native Vietnamese Localization (100% Tiếng Việt) ==')
    print('  Strings patched: %d CFStrings (%d bytes UTF-16LE @ 0x%x..0x%x)'
          % (len(entries), pool_bytes, VI_POOL_START, VI_POOL_START + pool_bytes))
    print('  GTokLocalize (0x%x) -> B _objc_retainAutoreleaseReturnValue (0x%x)'
          % (syms[LANG_SYM_LOCALIZE], ret_stub))
    print('  Language locked to native Vietnamese (zero Google Translate)')

    open(dst, 'wb').write(data)
    new = open(dst, 'rb').read()

    # Exact byte-diff verification
    diffs = [i for i in range(len(orig)) if orig[i] != new[i]]
    outside = set(diffs) - expect
    assert not outside, 'unexpected diff bytes outside patch sites: %d' % len(outside)

    # Full end-to-end check (including all 180 chained-fixup pages & all 1,261 VI strings!)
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
