#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""构建 Windows 单文件发行版。

用法：
    python scripts/build_exe.py             # 单文件（数据库、网页、元数据全部内嵌）
    python scripts/build_exe.py --onedir    # 目录版（启动更快，适合开发机分发）

依赖：Python 3.12 + PyInstaller + zstandard。构建时嵌入已用 zstd 压缩的数据库（约 367 MiB）。
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_NAME = "优书遗存"
WEB_DIR = ROOT / "app" / "web"
DB_ZST = ROOT / "data" / "yousuu_reader.sqlite.zst"
META_FILE = ROOT / "data" / "archive_meta.json"
ICON_FILE = ROOT / "assets" / "app.ico"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_medium_integrity(target: Path) -> None:
    """让产物可在受限目录里正常运行：低完整性进程无法可靠唤起默认浏览器。"""
    icacls = shutil.which("icacls")
    if not icacls:
        return
    result = subprocess.run(
        [icacls, str(target), "/setintegritylevel", "Medium"],
        capture_output=True,
    )
    if result.returncode == 0:
        print("已设置 EXE 完整性级别: Medium", flush=True)
    else:
        detail = (result.stderr or result.stdout).decode("gbk", errors="replace").strip()
        print(f"提示: 未能调整 EXE 完整性级别（不影响常规目录运行）: {detail}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--onedir", action="store_true", help="产出目录版而非单文件")
    args = parser.parse_args()

    for required in (WEB_DIR / "index.html", DB_ZST, META_FILE, ICON_FILE):
        if not required.exists():
            print(f"缺少构建输入: {required}", file=sys.stderr)
            return 1
    if not shutil.which("pyinstaller") and not importlib.util.find_spec("PyInstaller"):
        print("未找到 PyInstaller，请先运行: python -m pip install pyinstaller", file=sys.stderr)
        return 1

    dist_dir = ROOT / "dist" / ("onedir" if args.onedir else "onefile")
    work_dir = ROOT / "build" / "pyinstaller"
    spec_dir = ROOT / "build" / "spec"
    if dist_dir.exists():
        shutil.rmtree(dist_dir)
    dist_dir.mkdir(parents=True, exist_ok=True)

    cmd = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--name", APP_NAME,
        "--windowed",
        "--icon", str(ICON_FILE),
        "--add-data", f"{WEB_DIR}{';'}web",
        "--add-data", f"{DB_ZST}{';'}data",
        "--add-data", f"{META_FILE}{';'}data",
        "--distpath", str(dist_dir),
        "--workpath", str(work_dir),
        "--specpath", str(spec_dir),
        "--exclude-module", "PIL",
        "--exclude-module", "numpy",
        "--exclude-module", "pandas",
        "--exclude-module", "tkinter",
        "--exclude-module", "unittest",
        "--exclude-module", "pydoc",
        "--noupx",
        str(ROOT / "app" / "server.py"),
    ]
    cmd.insert(cmd.index("--name"), "--onedir" if args.onedir else "--onefile")
    if not args.onedir:
        # 默认运行时解压目录依赖系统 TEMP；某些受限环境下 PyInstaller 无法在其中创建私有目录。
        # 改用启动时的工作目录（资源管理器双击时即 exe 所在目录），仍会在退出后自动清理。
        cmd.extend(["--runtime-tmpdir", "."])

    print("执行:", " ".join(cmd), flush=True)
    started = time.time()
    env = dict(**__import__("os").environ)
    env["PYTHONIOENCODING"] = "utf-8"
    subprocess.run(cmd, check=True, cwd=str(ROOT), env=env)
    print(f"构建完成，用时 {time.time() - started:.1f}s", flush=True)

    if args.onedir:
        target = dist_dir / APP_NAME / f"{APP_NAME}.exe"
    else:
        target = dist_dir / f"{APP_NAME}.exe"
    if not target.exists():
        print(f"未找到预期产物: {target}", file=sys.stderr)
        return 1
    ensure_medium_integrity(target)
    size_mb = target.stat().st_size / 1024 / 1024
    print(f"产物: {target}\n大小: {size_mb:.1f} MiB\nSHA256: {sha256_file(target)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
