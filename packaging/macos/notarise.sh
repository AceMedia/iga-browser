#!/usr/bin/env bash
set -euo pipefail
umask 077

case "${1:-}" in
    macos-arm64|macos-x64) target=$1 ;;
    *) printf 'Specify macos-arm64 or macos-x64.\n' >&2; exit 2 ;;
esac
: "${IGA_MAC_CERTIFICATE:?Developer ID application certificate is required}"
: "${IGA_MAC_CERTIFICATE_PASSWORD:?Certificate password is required}"
: "${IGA_MAC_SIGNING_IDENTITY:?Developer ID application identity is required}"
: "${IGA_NOTARY_KEY:?App Store Connect Notary API private key is required}"
: "${IGA_NOTARY_KEY_ID:?Notary API key ID is required}"
: "${IGA_NOTARY_ISSUER:?Notary API issuer ID is required}"
case "$IGA_MAC_SIGNING_IDENTITY" in
    'Developer ID Application: '*) ;;
    *) printf 'Use a Developer ID Application signing identity.\n' >&2; exit 2 ;;
esac

temporary=$(mktemp -d)
keychain="$temporary/iga.keychain-db"
trap 'security delete-keychain "$keychain" >/dev/null 2>&1 || :; rm -rf "$temporary"' EXIT
password=$(openssl rand -hex 32)
printf '%s' "$IGA_MAC_CERTIFICATE" | openssl base64 -d -A > "$temporary/certificate.p12"
printf '%s' "$IGA_NOTARY_KEY" | openssl base64 -d -A > "$temporary/notary.p8"
unset IGA_MAC_CERTIFICATE IGA_NOTARY_KEY
security create-keychain -p "$password" "$keychain"
security set-keychain-settings -lut 3600 "$keychain"
security unlock-keychain -p "$password" "$keychain"
security import "$temporary/certificate.p12" -k "$keychain" -P "$IGA_MAC_CERTIFICATE_PASSWORD" -T /usr/bin/codesign
unset IGA_MAC_CERTIFICATE_PASSWORD
security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$password" "$keychain"
security list-keychains -d user -s "$keychain" "$HOME/Library/Keychains/login.keychain-db"

python -m pip install ".[bundle]"
python -m PyInstaller --noconfirm --onedir --windowed --icon iga_browser/art/iga-icon.icns --collect-data iga_browser --name IGA \
    --osx-bundle-identifier ninja.acemedia.iga --codesign-identity "$IGA_MAC_SIGNING_IDENTITY" \
    --osx-entitlements-file packaging/macos/webengine-entitlements.plist launcher.py

app=dist/IGA.app
codesign --verify --deep --strict "$app"
"$app/Contents/MacOS/IGA" --smoke-test
ditto -c -k --keepParent "$app" "$temporary/submission.zip"
xcrun notarytool submit "$temporary/submission.zip" --key "$temporary/notary.p8" \
    --key-id "$IGA_NOTARY_KEY_ID" --issuer "$IGA_NOTARY_ISSUER" --wait \
    --output-format json > "$temporary/notary-result.json"
python - "$temporary/notary-result.json" <<'PY'
import json
import sys
from pathlib import Path

result = json.loads(Path(sys.argv[1]).read_text())
print(f"Apple notarisation {result['status']} ({result['id']})")
if result["status"] != "Accepted":
    raise SystemExit("Apple did not notarise the build.")
PY
xcrun stapler staple "$app"
xcrun stapler validate "$app"
codesign --verify --deep --strict "$app"
spctl --assess --type execute --verbose=2 "$app"
ditto -c -k --keepParent "$app" "dist/IGA-$target-notarised.zip"
