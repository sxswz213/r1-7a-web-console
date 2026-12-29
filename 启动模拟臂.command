#!/bin/bash
# R1-7a web console (simulated arm). Press Ctrl+C or close this window to stop.
cd "$(dirname "$0")" || exit 1
ARCH="$(uname -m)"
case "$ARCH" in
  arm64) BIN="bin/r1_7a_web-arm64" ;;
  x86_64) BIN="bin/r1_7a_web-x64" ;;
  *) echo "不支持的架构: $ARCH"; echo "按回车退出"; read -r _; exit 1 ;;
esac
PY="$PWD/.depth/bin/python"
[ -x "$PY" ] || PY="$(command -v python3)" || exit 1
if [ ! -f "$BIN" ]; then
  echo "请先运行一键安装增强版.command，再从宇树原版目录启动"; exit 1
fi
[ -x "$BIN" ] || chmod +x "$BIN" || exit 1
exec "$PY" -I -B "$PWD/camera_launcher.py" "$BIN" --web-dir "$PWD/web" --calib "$PWD/config/joint_calib_right.txt" --sim "$@"
