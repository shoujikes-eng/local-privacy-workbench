#!/bin/zsh
set -euo pipefail

APP_DIR=${0:A:h}
cd "$APP_DIR"

if [[ -n "${LPW_PYTHON:-}" ]]; then
  BOOTSTRAP_PYTHON="$LPW_PYTHON"
elif command -v python3 >/dev/null 2>&1; then
  BOOTSTRAP_PYTHON="$(command -v python3)"
else
  echo "未找到 Python 3。请先安装 Python 3.10 或更高版本。"
  exit 1
fi

if ! "$BOOTSTRAP_PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
  echo "需要 Python 3.10 或更高版本。"
  exit 1
fi

"$BOOTSTRAP_PYTHON" -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
"$APP_DIR/scripts/build_ocr.command"

if ! command -v pdftoppm >/dev/null 2>&1; then
  echo "提示：如需处理 PDF，请另行安装 Poppler：brew install poppler"
fi

if ! command -v soffice >/dev/null 2>&1 && [[ ! -x "/Applications/LibreOffice.app/Contents/MacOS/soffice" ]]; then
  echo "提示：如需处理旧版 DOC/XLS，请另行安装 LibreOffice：brew install --cask libreoffice"
fi

echo "安装完成。运行 ./run.command，然后打开 http://127.0.0.1:4180"
