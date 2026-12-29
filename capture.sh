#!/bin/bash
set -o pipefail
cd "$(dirname "$0")" || exit 1
PY="$PWD/.depth/bin/python"
SRC="$PWD/depth_camera.py"
echo 'D435 · 请使用网页「停止采集」，Ctrl+C 会退出整个控制台'
echo '仅本地相机采集进程请求管理员权限，密码请在此终端输入，输入时不回显。'
/usr/bin/sudo -k "$PY" -I -B -u "$SRC" --send | "$PY" -I -B -u "$SRC" --serve
if [ "${PIPESTATUS[1]}" -ne 0 ]; then [ "$1" = "--panel" ] && exit 1; echo '请保留上方错误，按回车退出'; read -r _; fi
