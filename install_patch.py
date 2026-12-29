"""Install only the macOS visual extension, leaving hardware settings untouched."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import tempfile

ROOT = Path(__file__).resolve().parent
FILES = ('web/index.html', '启动控制台.command', '启动模拟臂.command',
         '安装相机.command', 'camera_launcher.py', 'capture.sh',
         'depth_camera.py', 'requirements-camera.txt')
BACKENDS = {
    'bin/r1_7a_web-arm64': 'd498e3e6d798a432e5be81a61a188de30b93fc771c763d48ac469778c0310dcb',
    'bin/r1_7a_web-x64': '27574e71a5d7207ee5e44c376f927ea2ff8a6c4149753951a2c04333e36e150e',
}


def replace(src, dst):
    if not src.exists():
        if dst.exists():
            dst.unlink()
        return
    with tempfile.TemporaryDirectory(dir=dst.parent) as scratch:
        tmp = Path(scratch) / 'new'
        shutil.copy2(src, tmp)
        if dst.suffix in ('.command', '.sh'):
            tmp.chmod(tmp.stat().st_mode | 0o100)
        os.replace(tmp, dst)


def install(target, restore=False):
    target = target.resolve(strict=True)
    if target == ROOT:
        raise ValueError('补丁与原版请分开解压。请选择宇树原版目录。')
    backups = target / '.visual-backups'
    if backups.is_symlink() or (target/'web').is_symlink():
        raise ValueError('备份或 web 目录不能是符号链接')
    for name, digest in BACKENDS.items():
        path = target/name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError('未识别的后端，请选择原版 macOS 1.1.0 完整目录')
    for name in ('web/three.min.js','web/model3d.json','web/meshes.bin',
                 'web/limits.json','web/gripper.json','config/joint_calib_right.txt'):
        if not (target/name).is_file():
            raise ValueError('原版缺少 ' + name)
    source = ROOT
    if restore:
        history = sorted(p for p in backups.glob('*/complete') if p.is_file())
        if not history:
            raise ValueError('没有可用备份')
        source = history[-1].parent
        if source.is_symlink():
            raise ValueError('异常备份路径')
    changes = []
    for name in FILES:
        src, dst = source/name, target/name
        for path in (src,dst):
            if path.is_symlink() or (path.exists() and not path.is_file()):
                raise ValueError('文件路径异常 ' + str(path))
        if not restore and not src.is_file():
            raise ValueError('补丁缺少 ' + name)
        if restore and not src.exists() and not (source/(name+'.absent')).is_file():
            raise ValueError('备份不完整 ' + name)
        if src.exists() != dst.exists() or (src.exists() and
                (src.read_bytes() != dst.read_bytes() or
                 (dst.suffix in ('.sh','.command') and not os.access(dst,os.X_OK)))):
            changes.append(name)
    if not changes:
        print('文件已一致，无需覆盖。')
        return
    backups.mkdir(exist_ok=True)
    number = max([int(p.name) for p in backups.iterdir() if p.name.isdigit()] or [0])+1
    backup = backups / f'{number:08d}'
    backup.mkdir()
    (backup/'web').mkdir()
    for name in FILES:
        if (target/name).exists():
            shutil.copy2(target/name, backup/name)
        else:
            (backup/(name+'.absent')).touch()
    (backup/'complete').touch()
    print('备份位置', backup)
    done = []
    try:
        for name in changes:
            done.append(name)
            replace(source/name, target/name)
    except BaseException:
        for name in reversed(done):
            replace(backup/name, target/name)
        raise
    print('已恢复上一次备份' if restore else '安装完成', target)
    if not restore:
        if 'requirements-camera.txt' in changes:
            print('使用 D435 请在原版目录运行「安装相机.command」。')
        print('请在原版目录双击「启动模拟臂.command」。')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('target', type=Path)
    parser.add_argument('--restore', action='store_true')
    args = parser.parse_args()
    try:
        install(args.target, args.restore)
    except (OSError, ValueError) as exc:
        raise SystemExit('操作失败：' + str(exc))
