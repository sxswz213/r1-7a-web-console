#!/bin/bash
set -eu
cd "$(dirname "$0")"
PY="${PYTHON:-/usr/bin/python3}"
[ -x .depth/bin/python ] || "$PY" -m venv .depth
.depth/bin/python -m pip install --only-binary=:all: -r requirements-camera.txt
.depth/bin/python -I -c 'import pyrealsense2, numpy, PIL; print("相机依赖已就绪，请重新启动控制台")'
