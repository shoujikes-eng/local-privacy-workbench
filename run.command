#!/bin/zsh
set -euo pipefail

APP_DIR=${0:A:h}
if [[ -n "${LPW_PYTHON:-}" ]]; then
  PYTHON_BIN="$LPW_PYTHON"
elif [[ -x "$APP_DIR/.venv/bin/python" ]]; then
  PYTHON_BIN="$APP_DIR/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="$(command -v python3)"
else
  echo "未找到 Python 3。请先安装 Python 3.10+，再运行 setup.command。"
  exit 1
fi

if ! "$PYTHON_BIN" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
  echo "需要 Python 3.10 或更高版本。请按 README 创建 .venv。"
  exit 1
fi

if [[ ! -x "$APP_DIR/runtime/local_ocr" ]]; then
  "$APP_DIR/scripts/build_ocr.command"
fi

cd "$APP_DIR"
export PYTHONPYCACHEPREFIX="${TMPDIR:-/tmp}/local-privacy-workbench-pycache"
"$PYTHON_BIN" app.py
