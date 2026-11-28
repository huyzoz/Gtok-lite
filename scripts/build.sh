#!/bin/bash
# gtok-lite v1.0.1 build: patch the ORIGINAL gtok 2.6.1 dylib at build time
# and inject it into the ORIGINAL base IPA. The repo holds NO binary and
# NO pre-patched dylib -- the base is downloaded, hash-gated, patched,
# re-signed and repacked here, every run.
#
# Hard guarantees:
#  - The base IPA is NEVER modified in place: its SHA-256 is asserted
#    before anything else; a tweaked base fails the job instead of shipping.
#  - The main TikTok binary is NEVER modified: its SHA-256 is asserted
#    identical before patching and after repacking; any difference fails.
#  - patch.py verifies its own work (69 NOP sites + 3 hidden tabs) and
#    fails the job if the dylib differs from the analysed 2.6.1.
#  - The patched dylib ships UNSIGNED (codesign --remove-signature).
#    v1.0.0 used macOS ldid -S, which writes a 3-blob ad-hoc signature
#    that TrollStore's ldid chokes on during install (Error 175,
#    ldid.cpp _assert target.sputn == writ). An unsigned dylib lets
#    TrollStore's ldid sign it fresh, which is its normal path.
#  - The final IPA is re-checked end to end (patch.py --check on the
#    dylib inside the finished IPA + main-binary hash) before release.
set -euo pipefail

LITE_VERSION="v1.0.1"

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

echo "== Patch GTok.dylib (patch.py) =="
python3 -m pip install --break-system-packages capstone
python3 -c "import capstone; print('capstone', capstone.__version__)"
python3 patch.py "work/$APP/Frameworks/GTok.dylib" GTok-lite.dylib
cp GTok-lite.dylib "work/$APP/Frameworks/GTok.dylib"
echo "Patched dylib installed."

echo "== Assert main binary unchanged =="
shasum -a 256 "work/$APP/$EXE" | awk '{print $1}' > main-after.txt
diff main-before.txt main-after.txt || {
  echo "::error::Main TikTok binary changed during the build -- refusing to ship."
  exit 1
}
echo "Main binary unchanged."

echo "== Strip code signature from patched dylib (ship UNSIGNED) =="
# TrollStore's ldid signs the whole bundle on install. A macOS ldid -S
# signature (v1.0.0) breaks its bundle sign with Error 175, so the dylib
# ships with NO signature and TrollStore signs it fresh.
codesign --remove-signature "work/$APP/Frameworks/GTok.dylib"
if otool -l "work/$APP/Frameworks/GTok.dylib" | grep -q "LC_CODE_SIGNATURE"; then
  echo "::error::Dylib still has LC_CODE_SIGNATURE after strip -- refusing to ship."
  exit 1
fi
echo "Dylib signature stripped (unsigned)."

echo "== Repack IPA =="
cd work
zip -r -y "../$IPA_NAME" Payload >/dev/null
cd ..
shasum -a 256 "$IPA_NAME" | tee "$IPA_NAME.sha256"
ls -la "$IPA_NAME"

echo "== Final check on the finished IPA =="
rm -rf /tmp/final-check && mkdir -p /tmp/final-check
unzip -q "$IPA_NAME" -d /tmp/final-check
python3 patch.py --check "/tmp/final-check/$APP/Frameworks/GTok.dylib" || {
  echo "::error::Final IPA failed the lite check -- refusing to ship."
  exit 1
}
shasum -a 256 "/tmp/final-check/$APP/$EXE" | awk '{print $1}' > main-final.txt
diff main-before.txt main-final.txt || {
  echo "::error::Main TikTok binary in the final IPA differs -- refusing to ship."
  exit 1
}
echo "Final IPA verified: lite patch present, main binary untouched."

echo "== Publish release (this repo) =="
if gh release view "$LITE_VERSION" >/dev/null 2>&1; then
  gh release upload "$LITE_VERSION" --clobber "$IPA_NAME" "$IPA_NAME.sha256"
else
  gh release create "$LITE_VERSION" \
    --title "gtok-lite $LITE_VERSION (TikTok 47.6.0)" \
    --notes-file RELEASE-NOTES.md \
    "$IPA_NAME" "$IPA_NAME.sha256"
fi
gh release view "$LITE_VERSION" --json tagName,url,assets --jq '{url, assets: [.assets[] | .name]}'
