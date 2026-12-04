#!/usr/bin/env bash
# Compila o APK release.
#
# Por que a cópia? Este projeto fica em "D:\Códigos\..." e, no Windows, o
# compilador AOT do Dart (gen_snapshot) e o cache incremental do Kotlin não
# conseguem ler caminhos com acento. O script copia o projeto para um caminho
# ASCII, compila lá e traz o APK de volta.
#
# Uso:
#   ./build_apk.sh            # APK release completo
#   ./build_apk.sh --debug    # APK debug (mais rápido)
set -euo pipefail

if [ -f /d/yt_toolchain/env.sh ]; then
  # shellcheck disable=SC1091
  source /d/yt_toolchain/env.sh
fi

SRC="$(cd "$(dirname "$0")" && pwd)"
WORK="/d/yt_mobile_build"
MODE="${1:---release}"

echo "==> fonte: $SRC"
echo "==> build: $WORK ($MODE)"

rm -rf "$WORK"
mkdir -p "$WORK"
cp -r \
  "$SRC/android" \
  "$SRC/lib" \
  "$SRC/test" \
  "$SRC/pubspec.yaml" \
  "$SRC/analysis_options.yaml" \
  "$WORK"/
[ -f "$SRC/.metadata" ] && cp "$SRC/.metadata" "$WORK"/

cd "$WORK"
flutter pub get

if [ "$MODE" = "--debug" ]; then
  flutter build apk --debug
  APK="$WORK/build/app/outputs/flutter-apk/app-debug.apk"
else
  flutter build apk --release
  APK="$WORK/build/app/outputs/flutter-apk/app-release.apk"
fi

mkdir -p "$SRC/build/app/outputs/flutter-apk"
cp "$APK" "$SRC/build/app/outputs/flutter-apk/"

echo
echo "APK pronto: $SRC/build/app/outputs/flutter-apk/$(basename "$APK")"
