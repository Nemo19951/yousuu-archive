# -*- coding: utf-8 -*-
"""验证默认解压缓存落在主程序所在目录，而不是 C 盘用户目录。

用系统 Python 运行：
    python tests/test_default_cache.py

脚本会把当前打包产物复制到 tests/_default_cache_* 沙盒里运行（不改动 dist），
分别验证目录版与单文件版：未设置 YOUSHU_CACHE_DIR 时，解压缓存文件直接出现在
exe 同目录，C 盘 LOCALAPPDATA 下的旧 cache 目录不产生新文件；结束后清理沙盒。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app.server as server  # noqa: E402


def wait_http(url: str, proc: subprocess.Popen, timeout: float = 90.0):
    t0 = time.time()
    last = None
    while time.time() - t0 < timeout:
        if proc.poll() is not None:
            raise RuntimeError(f"exe 提前退出 code={proc.returncode}，等待 {url}")
        try:
            with urllib.request.urlopen(url, timeout=3) as resp:
                return resp.status, resp.read(), time.time() - t0
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(), time.time() - t0
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.15)
    raise RuntimeError(f"等待 {url} 超时: {last}")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_path_contract() -> None:
    """源码模式用项目根目录；冻结后（打包 exe）用 sys.executable 所在目录。"""
    old_override = os.environ.pop("YOUSHU_CACHE_DIR", None)
    old_frozen = getattr(sys, "frozen", None)
    had_frozen = hasattr(sys, "frozen")
    old_executable = sys.executable
    try:
        got = server._runtime_cache_dir()
        assert got == ROOT, f"源码模式缓存目录 {got} != {ROOT}"
        fake = ROOT / "tests" / "_default_cache_fake_exe_dir"
        fake.mkdir(parents=True, exist_ok=True)
        sys.frozen = True
        sys.executable = str(fake / "优书遗存.exe")
        got_frozen = server._runtime_cache_dir()
        assert got_frozen == fake.resolve(), f"冻结模式缓存目录 {got_frozen} != {fake.resolve()}"
        fake.rmdir()
    finally:
        if had_frozen:
            sys.frozen = old_frozen
        else:
            delattr(sys, "frozen")
        sys.executable = old_executable
        if old_override is not None:
            os.environ["YOUSHU_CACHE_DIR"] = old_override
    print(f"path contract PASS: source={ROOT}; frozen=exe 所在目录")


def c_cache_snapshot() -> tuple[Path, set[tuple[str, int]]]:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
    cdir = Path(base) / "优书遗存" / "cache"
    if not cdir.exists():
        return cdir, set()
    return cdir, {(p.name, p.stat().st_size) for p in cdir.iterdir() if p.is_file()}


def run_target(name: str, port: int) -> None:
    sandbox = ROOT / "tests" / f"_default_cache_{name}"
    if sandbox.exists():
        shutil.rmtree(sandbox)
    sandbox.mkdir(parents=True)
    exe_parent = sandbox / "优书遗存" if name == "onedir" else sandbox
    if name == "onedir":
        shutil.copytree(ROOT / "dist" / "onedir" / "优书遗存", exe_parent)
    else:
        shutil.copy2(ROOT / "dist" / "onefile" / "优书遗存.exe", exe_parent / "优书遗存.exe")
    exe = exe_parent / "优书遗存.exe"
    base = f"http://127.0.0.1:{port}"
    c_dir_before, c_before = c_cache_snapshot()
    env = dict(os.environ)
    env.pop("YOUSHU_CACHE_DIR", None)
    proc = subprocess.Popen([str(exe), "--no-browser", "--port", str(port)], cwd=str(exe_parent), env=env)
    print(f"[{name}] sandbox={sandbox} pid={proc.pid} exe_dir={exe_parent}")
    try:
        status, body, waited = wait_http(base + "/api/meta", proc)
        meta = json.loads(body)
        archive = meta.get("archive") or {}
        expected_bytes = int(archive["sqlite_bytes"])
        expected_sha = str(archive["sqlite_sha256"])
        print(f"[{name}] ready: http={status}, startup={waited:.2f}s, expected_sqlite={expected_bytes} bytes")
        caches = sorted(exe_parent.glob("yousuu_reader*.sqlite"))
        assert len(caches) == 1, f"[{name}] 期望 exe 同目录有 1 个解压缓存，实际: {caches}"
        cache = caches[0]
        assert cache.parent == exe_parent.resolve(), f"[{name}] 缓存不在 exe 目录: {cache}"
        assert cache.stat().st_size == expected_bytes, f"[{name}] 缓存大小不符: {cache.stat().st_size} != {expected_bytes}"
        with cache.open("rb") as fh:
            assert fh.read(16) == b"SQLite format 3\x00", f"[{name}] 缓存不是 SQLite"
        assert sha256_file(cache) == expected_sha, f"[{name}] 解压缓存 SHA256 与元数据不符"
        c_dir_after, c_after = c_cache_snapshot()
        assert c_after == c_before, f"[{name}] C 盘 cache 出现新变化: {c_dir_after} {c_after - c_before}"
        print(f"[{name}] default cache PASS: {cache.name} in {cache.parent}")
        print(f"[{name}] C-drive cache unchanged: {c_dir_after} (exists={c_dir_after.exists()})")

        req = urllib.request.Request(base + "/api/shutdown", data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=5) as resp:
            result = json.loads(resp.read())
        code = proc.wait(timeout=20)
        assert result.get("ok") is True and code == 0, f"[{name}] shutdown failed: result={result}, code={code}"
        print(f"[{name}] shutdown PASS code={code}")
    finally:
        if proc.poll() is None:
            proc.kill()
            try:
                proc.wait(timeout=8)
            except Exception:
                pass
        # 只清理本脚本创建的沙盒
        for _ in range(6):
            try:
                if sandbox.exists():
                    shutil.rmtree(sandbox)
                break
            except OSError:
                time.sleep(0.5)
        if sandbox.exists():
            print(f"[{name}] warning: sandbox cleanup incomplete: {sandbox}")
        else:
            print(f"[{name}] sandbox cleaned")


def main() -> int:
    check_path_contract()
    run_target("onedir", 8955)
    run_target("onefile", 8956)
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
