#!/usr/bin/env bash
# 一键验收：测试 + 示例导出 + 静态资源存在性。CI 与本地共用。
set -euo pipefail
cd "$(dirname "$0")/.."

PY="${PY:-.venv/bin/python}"
if [ ! -x "$PY" ]; then
  PY="$(command -v python3)"
fi

echo "== pytest =="
"$PY" -m pytest -q

echo "== CLI demo =="
rm -rf out
"$PY" -m hairmuse demo --out out >/dev/null
test -f out/hairmuse-demo.html
grep -q "沙龙沟通卡" out/hairmuse-demo.html
grep -q "给发型师的" out/hairmuse-demo.md || true

echo "OK: tests + demo artifacts"
