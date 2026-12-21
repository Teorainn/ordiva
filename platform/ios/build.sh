#!/bin/bash
# Developer build for a physical arm64 device. Provisioning stays with the owner.
set -euo pipefail
cd "$(dirname "$0")/../.."
sdk=$(xcrun --sdk iphoneos --show-sdk-path)
dest="$PWD/out/ios"
bundle="$dest/Ordiva.app"
mkdir -p "$bundle"
flags=(-isysroot "$sdk" -arch arm64 -miphoneos-version-min=16.0)
export CC="$(xcrun --sdk iphoneos --find clang)"
export CGO_CFLAGS="-isysroot \"$sdk\" -arch arm64 -miphoneos-version-min=16.0"
export CGO_LDFLAGS="$CGO_CFLAGS"
GOOS=ios GOARCH=arm64 CGO_ENABLED=1 go build -buildmode=c-archive -trimpath -buildvcs=false \
    -o "$dest/Host.a" ./cmd/ios
"$CC" "${flags[@]}" -I "$dest" -fobjc-arc -fmodules -O2 platform/ios/App.m "$dest/Host.a" \
    -framework UIKit -framework WebKit -framework Foundation -framework CoreFoundation \
    -framework Security -framework SystemConfiguration -framework CoreGraphics -lresolv \
    -o "$bundle/Ordiva"
cp platform/ios/Info.plist LICENSE "$dest/Third-Party-Notices.txt" "$bundle/"
plutil -lint "$bundle/Info.plist"
xcrun lipo -verify_arch arm64 "$bundle/Ordiva"
echo "Unsigned iOS device build: $bundle"
