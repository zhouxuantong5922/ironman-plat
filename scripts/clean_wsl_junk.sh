#!/bin/sh
set -eu
find . -maxdepth 5 -name '*:Zone.Identifier' -exec rm -f {} +
echo "[PASS] 已清理本地 Zone.Identifier 残留文件"
