# R1-7a 网页控制台 · macOS 配置说明

本项目基于[宇树 R1-7a 图形化控制台（带夹爪）](https://support.unitree.com/home/zh/R1-7a/Graphical%20Console%20%28with%20Gripper%29) 的 macOS 1.1.0 版修改，默认配置为右臂。

宇树原版安装包已经包含网页和控制后端。我们在原版网页上保留了三维模型、关节点动和夹爪控制，增加了双机位预览、画面放大和 RealSense D435 相机服务。连接真机时，修改后的网页仍通过原有 HTTP 接口调用宇树后端。

仓库另附轻量预览程序 preview.py，方便没有原版安装包的用户试用界面。使用宇树原版模拟器或真机时，请按第 3 节配置后端。

## 1. 克隆后直接预览

需要 Python 3.9 或更新版本。无需机械臂、相机、管理员权限或 pip 安装。

```bash
git clone https://github.com/sxswz213/r1-7a-web-console.git
cd r1-7a-web-console
python3 preview.py
```

浏览器打开 http://127.0.0.1:8420/ 。端口占用可用 `python3 preview.py --port 8422`。按 Ctrl+C 退出。

预览可试七关节滑块、点动、目标姿态、夹爪和普通摄像头。角度按速度插值，夹爪直接更新开口。预览拒绝真机连接，无动力学、力反馈和碰撞检测，不能用于验证真机动作安全。即使已经安装原版后端，直接运行 preview.py 也只会进入预览。

## 2. 可选的 D435 深度相机

在仓库根目录运行下面两条命令，也可以依次双击同名文件。

```bash
bash 安装相机.command
bash 启动模拟臂.command --port 8422
```

- 安装器默认使用 /usr/bin/python3 创建 .depth 虚拟环境。已验证的本机环境是 Apple Silicon、Python 3.9.6，版本见 requirements-camera.txt。其他环境若找不到兼容的 wheel，首次安装时可指定 `PYTHON=/你的/python3路径 bash 安装相机.command`。
- 启动模拟臂会优先使用原版模拟器，缺少原版时自动使用轻量预览。单独运行 preview.py 不会启动 D435 管理服务。
- 在网页点击「开启全部画面」。先检查 capture.sh、depth_camera.py 和本机依赖来源。此版本通过 sudo 运行采集进程，只在原终端输入本机密码，网页服务以普通用户运行。无需相机时跳过授权。
- 采集 640×480 深度、RGB、左右红外，点云由深度计算。先试 30 fps，再试 15 fps，缺帧时逐步减少流。离线通道有占位提示。XYZ 单位为米，坐标系相对于深度相机，尚未转换到机械臂底座。
- 控制台端口可选 8420 至 8423。18436 管理启动，18435 提供相机数据。只开一个带相机的控制台。若超时，关闭其他占用 D435 的程序，检查 USB 连接并查看终端缺帧提示。退出前先点「停止采集」。

## 3. 接入原版模拟器和真机

打开[宇树官方文档 · R1-7a 图形化控制台（带夹爪）](https://support.unitree.com/home/zh/R1-7a/Graphical%20Console%20%28with%20Gripper%29)，下载并解压 macOS 版控制台。本项目使用的版本为 `r1_7a_web_console-1.1.0-macos`。

**只复制原版 bin 目录中的两个后端程序，保留本仓库的 web 目录和启动脚本。** 如果用原版网页覆盖 web，新增的相机界面就会消失。无需另行编译底层 SDK。

在仓库根目录运行以下命令，第一行改为实际解压路径。

```bash
SRC="$HOME/Downloads/r1_7a_web_console-1.1.0-macos"
mkdir -p bin
cp "$SRC/bin/r1_7a_web-arm64" "$SRC/bin/r1_7a_web-x64" bin/
chmod +x bin/r1_7a_web-*
bash 启动模拟臂.command --port 8422 --end-effector gripper
```

先核对终端显示 sim。Apple Silicon 使用 arm64，Intel 使用 x64。若 macOS 拦截，先确认来源，按系统提示单独批准可信文件。不要覆盖仓库的 web 或启动脚本。

真机另需 [FTDI D2XX 1.4.36](https://ftdichip.com/drivers/d2xx-drivers/)。将下载包内 release/build/libftd2xx.1.4.36.dylib 放入仓库的 lib 目录，再执行以下命令。已有系统安装时按原版说明检查库路径。

```bash
ln -sfn libftd2xx.1.4.36.dylib lib/libftd2xx.dylib
bash 启动控制台.command --port 8423 --end-effector gripper
```

该入口使用 config/joint_calib_right.txt，连接前请核对右臂、标定和夹爪配置。web/gripper.json 中的 0.03 N·m 是本机配置，后端可能限幅，以控制台实际值为准。其他设备请使用对应原厂配置。真机操作遵循随设备提供的操作指南。请勿把本地控制接口暴露到公网。

## 文件说明

- web/ 包含页面、Three.js、模型和关节限制。
- preview.py 提供纯 Python 预览，camera_launcher.py 管理控制台和相机启动请求。
- capture.sh 将采集数据传给普通用户进程，depth_camera.py 负责图像、深度和点云处理。
- bin/、lib/、.depth/ 和本地备份不会提交到 Git。
