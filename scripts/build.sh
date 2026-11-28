#!/bin/bash
# gtok-lite v1.0.4 build: DYLIB-ONLY standalone build with 100% native
# Vietnamese localization. Extracts ONLY the original GTok.dylib from the
# SHA-256-verified base IPA, patches it with patch.py + vi_locale.json,
# re-signs cleanly with Procursus ldid -S, verifies end-to-end, and
# publishes ONLY GTok-lite.dylib + GTok-lite.dylib.sha256 (no IPA repack).
#
# Hard guarantees:
#  - The base IPA is downloaded and SHA-256-gated before extracting GTok.dylib;
#    a modified base fails the job instead of shipping.
#  - patch.py v1.0.4 patches 38 CUT void(void) installers to RET, disables the
#    embedded Go runtime (__init_offsets[0] + 11 _ggxray_* stubs), embeds 1,261
#    native UTF-16LE Vietnamese UI strings into dead Go __text space, locks
#    GTokLocalize directly to ARC return (zero Google Translate), hides only
#    Region+VPN via GROUP_TABLE[3] integers, and verifies all 106,815
#    LC_DYLD_CHAINED_FIXUPS pointers (0 errors).
#  - GTok-lite.dylib is standalone (no CydiaSubstrate/ElleKit dependency),
#    compatible with TrollFools injection into App Store TikTok (retaining
#    Apple's increased-memory-limit & extended-virtual-addressing entitlements)
#    across TikTok versions.
set -euo pipefail

LITE_VERSION="v1.0.4"

BASE_URL="https://drive.usercontent.google.com/download?id=1Vu1lUuyCegA3uJc5Bx8IRhEdiFn1-Xuu&export=download&confirm=t"
BASE_SHA="ffc093540364efed367e99875794013d8273308bf585e122fb6f63c3c426e3cb"
BASE_SIZE=505731257
DYLIB_NAME="GTok-lite.dylib"

echo "== Download base IPA (Google Drive) =="
if ! curl -fL -o base.ipa "$BASE_URL"; then
  echo "::error::Base IPA download failed from $BASE_URL"
  exit 1
fi
ls -la base.ipa
ACTUAL_SIZE=$(stat -f%z base.ipa)
if [ "$ACTUAL_SIZE" != "$BASE_SIZE" ]; then
  echo "::error::Base IPA size mismatch: got $ACTUAL_SIZE, expected $BASE_SIZE"
  exit 1
fi
ACTUAL_SHA=$(shasum -a 256 base.ipa | awk '{print $1}')
if [ "$ACTUAL_SHA" != "$BASE_SHA" ]; then
  echo "::error::Base IPA SHA-256 mismatch: got $ACTUAL_SHA, expected $BASE_SHA"
  exit 1
fi
echo "Base IPA verified: $BASE_SIZE bytes, SHA-256 $BASE_SHA"

echo "== Extract ONLY GTok.dylib from base IPA =="
rm -rf work "$DYLIB_NAME" "$DYLIB_NAME.sha256"
mkdir -p work
unzip -j -q base.ipa "Payload/*.app/Frameworks/GTok.dylib" -d work
rm -f base.ipa
if [ ! -f work/GTok.dylib ]; then
  echo "::error::GTok.dylib not found inside base.ipa"
  exit 1
fi
echo "GTok.dylib before: $(shasum -a 256 work/GTok.dylib | awk '{print $1}')"

echo "== Patch GTok.dylib (patch.py v1.0.4 + 100% Vietnamese locale) =="
python3 patch.py work/GTok.dylib "$DYLIB_NAME"
chmod 755 "$DYLIB_NAME"

echo "== Install Procursus ldid and sign $DYLIB_NAME =="
if brew list ldid >/dev/null 2>&1; then
  brew unlink ldid
fi
brew install ldid-procursus
which ldid

# Strip the invalidated original signature first, then apply a clean
# Procursus ad-hoc signature so TrollFools / ChOma re-signs cleanly.
codesign --remove-signature "$DYLIB_NAME"
ldid -S "$DYLIB_NAME"
if ! otool -l "$DYLIB_NAME" | grep -q "LC_CODE_SIGNATURE"; then
  echo "::error::Dylib missing LC_CODE_SIGNATURE after Procursus ldid -S -- refusing to ship."
  exit 1
fi

echo "== Verify standalone linked libraries (no CydiaSubstrate/ElleKit) =="
otool -L "$DYLIB_NAME"
if otool -L "$DYLIB_NAME" | grep -Eqi "CydiaSubstrate|libsubstrate|ellekit"; then
  echo "::error::Unexpected jailbreak substrate dependency found!"
  exit 1
fi

echo "== Final post-sign check ($DYLIB_NAME) =="
python3 patch.py --check "$DYLIB_NAME" || {
  echo "::error::Final signed $DYLIB_NAME failed v1.0.4 verification -- refusing to ship."
  exit 1
}

shasum -a 256 "$DYLIB_NAME" | tee "$DYLIB_NAME.sha256"
ls -la "$DYLIB_NAME" "$DYLIB_NAME.sha256"
rm -rf work

echo "== Publish dylib-only release $LITE_VERSION =="
if gh release view "$LITE_VERSION" >/dev/null 2>&1; then
  gh release upload "$LITE_VERSION" --clobber "$DYLIB_NAME" "$DYLIB_NAME.sha256"
else
  gh release create "$LITE_VERSION" \
    --title "gtok-lite $LITE_VERSION (Standalone Dylib · 100% Tiếng Việt)" \
    --notes-file RELEASE-NOTES.md \
    "$DYLIB_NAME" "$DYLIB_NAME.sha256"
fi
gh release view "$LITE_VERSION" --json tagName,url,assets --jq '{url, assets: [.assets[] | .name]}'
