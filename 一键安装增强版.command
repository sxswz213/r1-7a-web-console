#!/bin/bash
cd "$(dirname "$0")" || exit 1
if [ "$#" -eq 0 ]; then
  target=$(osascript -e 'POSIX path of (choose folder with prompt "选择已解压的宇树控制台目录（内含 bin、web、config）")') || exit 1
  set -- "$target"
fi
python3 -I -B install_patch.py "$@"
status=$?
if [ -t 0 ]; then read -r -p "按回车退出"; fi
exit "$status"
