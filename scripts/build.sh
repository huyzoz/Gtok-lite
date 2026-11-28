#!/bin/bash
# gtok-lite v1.0.2 build: patch the ORIGINAL gtok 2.6.1 dylib at build time
# and inject it into the ORIGINAL base IPA. The repo holds NO binary and
# NO pre-patched dylib -- the base is downloaded, hash-gated, patched,
# re-signed with Procursus ldid, TrollStore-simulated, and repacked every run.
#
# Hard guarantees:
#  - The base IPA is NEVER modified in place: its SHA-256 is asserted
#    before anything else; a tweaked base fails the job instead of shipping.
#  - The main TikTok binary is NEVER modified: its SHA-256 is asserted
#    identical before patching and after repacking; any difference fails.
#  - patch.py v1.0.2 uses function-entry RET patching (zero tail-call B
#    fallthrough crashes), kills Go runtime __init_offsets[0] + stubs all 11
#    _ggxray_* bridges, cuts ABActivatorHooks, hides only Region+VPN via
#    GROUP_TABLE[3] integers (zero TABMAP_TABLE swaps), and verifies every
#    single page of LC_DYLD_CHAINED_FIXUPS (106,815 pointers, 0 errors).
#  - GTok.dylib is stripped cleanly and re-signed with ProcursusTeam/ldid
#    (the exact ldid fork bundled in TrollStore), then verified by running
#    `ldid -s` on a copy of the whole .app bundle (simulating TrollStore's
#    exact bundle-signing step).
#  - The final IPA is re-checked end to end (patch.py --check on the
#    dylib inside the finished IPA + main-binary hash) before release.
set -euo pipefail

LITE_VERSION="v1.0.3"

BASE_URL="https://drive.usercontent.google.com/download?id=1Vu1lUuyCegA3uJc5Bx8IRhEdiFn1-Xuu&export=download&confirm=t"
BASE_SHA="ffc093540364efed367e99875794013d8273308bf585e122fb6f63c3c426e3cb"
BASE_SIZE=505731257
IPA_NAME="GTok-lite-2.6.1.ipa"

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
  echo "::error::Base IPA SHA-256 mismatch: got $ACTUAL_SHA, expected $BASE_SHA (if the download returned an HTML page, the Drive file is not shared publicly)"
  exit 1
fi
echo "Base IPA verified: $BASE_SIZE bytes, SHA-256 $BASE_SHA"

echo "== Unpack IPA =="
rm -rf work && mkdir -p work && cd work
unzip -q ../base.ipa
APP=$(ls -d Payload/*.app)
echo "APP=$APP"
PLIST_BUDDY=/usr/libexec/PlistBuddy
EXE=$($PLIST_BUDDY -c "Print :CFBundleExecutable" "$APP/Info.plist")
echo "EXE=$EXE"
shasum -a 256 "$APP/$EXE" | awk '{print $1}' > ../main-before.txt
shasum -a 256 "$APP/Frameworks/GTok.dylib" | awk '{print $1}' > ../gtok-before.txt
echo "Main binary before: $(cat ../main-before.txt)"
echo "GTok.dylib before:  $(cat ../gtok-before.txt)"
cd ..

echo "== Patch GTok.dylib (patch.py v1.0.2) =="
python3 patch.py "work/$APP/Frameworks/GTok.dylib" GTok-lite.dylib
cp GTok-lite.dylib "work/$APP/Frameworks/GTok.dylib"
echo "Patched dylib installed."

echo "== Ensure standard executable permissions on Mach-O binaries =="
chmod 755 "work/$APP/$EXE" "work/$APP/Frameworks/GTok.dylib"
for appex in "work/$APP"/PlugIns/*.appex; do
  [ -d "$appex" ] || continue
  ex=$(/usr/libexec/PlistBuddy -c "Print :CFBundleExecutable" "$appex/Info.plist" 2>/dev/null || true)
  [ -n "$ex" ] && [ -f "$appex/$ex" ] && chmod 755 "$appex/$ex"
done
for fw in "work/$APP"/Frameworks/*.framework; do
  [ -d "$fw" ] || continue
  name=$(basename "$fw" .framework)
  [ -f "$fw/$name" ] && chmod 755 "$fw/$name"
done

echo "== Assert main binary unchanged =="
shasum -a 256 "work/$APP/$EXE" | awk '{print $1}' > main-after.txt
diff main-before.txt main-after.txt || {
  echo "::error::Main TikTok binary changed during the build -- refusing to ship."
  exit 1
}
echo "Main binary unchanged."

echo "== Install Procursus ldid and sign patched GTok.dylib =="
if brew list ldid >/dev/null 2>&1; then
  brew unlink ldid
fi
brew install ldid-procursus
which ldid

# Strip the invalidated original certificate signature first, then apply a
# clean Procursus ad-hoc signature matching the patched dylib bytes.
codesign --remove-signature "work/$APP/Frameworks/GTok.dylib"
ldid -S "work/$APP/Frameworks/GTok.dylib"
if ! otool -l "work/$APP/Frameworks/GTok.dylib" | grep -q "LC_CODE_SIGNATURE"; then
  echo "::error::Dylib missing LC_CODE_SIGNATURE after Procursus ldid -S -- refusing to ship."
  exit 1
fi
cp "work/$APP/Frameworks/GTok.dylib" GTok-lite.dylib
echo "GTok.dylib cleanly signed with Procursus ldid -S."

echo "== Simulate TrollStore bundle signing (ldid -s) on temp copy =="
# TrollStore's trollstorehelper runs `ldid -s Payload/TikTok.app` on iOS.
# Run the exact same Procursus `ldid -s` on a copy here so CI proves the
# bundle signs cleanly with zero ldid assertions before shipping.
rm -rf /tmp/ts-ldid-check && mkdir -p /tmp/ts-ldid-check
cp -R "work/$APP" /tmp/ts-ldid-check/
APP_BASENAME=$(basename "$APP")
ldid -s "/tmp/ts-ldid-check/$APP_BASENAME"
rm -rf /tmp/ts-ldid-check
echo "TrollStore ldid -s simulation PASSED."

echo "== Repack IPA =="
rm -f "$IPA_NAME" "$IPA_NAME.sha256"
cd work
zip -r -y "../$IPA_NAME" Payload >/dev/null
cd ..
shasum -a 256 "$IPA_NAME" | tee "$IPA_NAME.sha256"
ls -la "$IPA_NAME"

echo "== Final check on the finished IPA =="
rm -rf /tmp/final-check && mkdir -p /tmp/final-check
unzip -q "$IPA_NAME" -d /tmp/final-check
python3 patch.py --check "/tmp/final-check/$APP/Frameworks/GTok.dylib" || {
  echo "::error::Final IPA failed the lite + chained-fixups check -- refusing to ship."
  exit 1
}
shasum -a 256 "/tmp/final-check/$APP/$EXE" | awk '{print $1}' > main-final.txt
diff main-before.txt main-final.txt || {
  echo "::error::Main TikTok binary in the final IPA differs -- refusing to ship."
  exit 1
}
rm -rf /tmp/final-check
echo "Final IPA verified: v1.0.2 patches + chained fixups intact, main binary untouched."

echo "== Publish release (this repo) =="
if gh release view "$LITE_VERSION" >/dev/null 2>&1; then
  gh release upload "$LITE_VERSION" --clobber "$IPA_NAME" "$IPA_NAME.sha256" GTok-lite.dylib
else
  gh release create "$LITE_VERSION" \
    --title "gtok-lite $LITE_VERSION (TikTok 47.6.0)" \
    --notes-file RELEASE-NOTES.md \
    "$IPA_NAME" "$IPA_NAME.sha256" GTok-lite.dylib
fi
gh release view "$LITE_VERSION" --json tagName,url,assets --jq '{url, assets: [.assets[] | .name]}'
