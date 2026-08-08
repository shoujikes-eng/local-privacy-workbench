#!/bin/zsh
set -euo pipefail

SCRIPT_DIR=${0:A:h}
APP_DIR=${SCRIPT_DIR:h}
mkdir -p "$APP_DIR/runtime"
mkdir -p "$APP_DIR/runtime/module-cache"
export CLANG_MODULE_CACHE_PATH="$APP_DIR/runtime/module-cache"
xcrun clang -fobjc-arc -fblocks "$SCRIPT_DIR/ocr.m" -o "$APP_DIR/runtime/local_ocr" \
  -framework Vision -framework AppKit -framework Foundation
chmod +x "$APP_DIR/runtime/local_ocr"
echo "本地OCR已构建：$APP_DIR/runtime/local_ocr"
