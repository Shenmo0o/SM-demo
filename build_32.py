#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
单独打包 32 位（x86）

输出：发布包_32位_YYYYMMDD\
 - data_transfer_x86.exe  （32 位可执行文件，纯英文名避免乱码）
 - （onedir 目录版的其它依赖文件）
 - 使用说明.txt

说明：
- 32 位用 onedir 更稳（onefile 在 32 位下容易内存峰值/杀软占用导致失败）
- 打包依赖：py -3.7-32 可用，且安装了 PyInstaller/依赖
"""

import os
import shutil
import subprocess
from datetime import datetime


PROJ_DIR = os.path.abspath(os.path.dirname(__file__))
MAIN_PY = os.path.join(PROJ_DIR, "数据传送软件 (带多选和Cron定时).py")
SPEC_32 = os.path.join(PROJ_DIR, "build_exe_32_onedir.spec")


def _ensure_dir(p: str):
    os.makedirs(p, exist_ok=True)


def _clean_dir(p: str):
    if os.path.isdir(p):
        shutil.rmtree(p, ignore_errors=True)


def _run(cmd, cwd, env):
    print(">>", " ".join(cmd))
    r = subprocess.run(cmd, cwd=cwd, env=env)
    if r.returncode != 0:
        raise SystemExit(r.returncode)


def _copytree_overwrite(src: str, dst: str):
    for root, dirs, files in os.walk(src):
        rel = os.path.relpath(root, src)
        out_dir = dst if rel == "." else os.path.join(dst, rel)
        os.makedirs(out_dir, exist_ok=True)
        for d in dirs:
            os.makedirs(os.path.join(out_dir, d), exist_ok=True)
        for fn in files:
            sp = os.path.join(root, fn)
            dp = os.path.join(out_dir, fn)
            os.makedirs(os.path.dirname(dp), exist_ok=True)
            shutil.copy2(sp, dp)


def main() -> int:
    if not os.path.isfile(MAIN_PY):
        print("[ERROR] missing:", MAIN_PY)
        return 2
    if not os.path.isfile(SPEC_32):
        print("[ERROR] missing:", SPEC_32)
        return 2

    date = datetime.now().strftime("%Y%m%d")
    release_dir = os.path.join(PROJ_DIR, f"发布包_32位_{date}")

    work_root = r"C:\build_datatransfer_x86"
    _clean_dir(work_root)
    _ensure_dir(work_root)

    # copy inputs to short path
    shutil.copy2(MAIN_PY, os.path.join(work_root, os.path.basename(MAIN_PY)))
    shutil.copy2(SPEC_32, os.path.join(work_root, "build_exe.spec"))

    env = os.environ.copy()
    env["PYINSTALLER_BUILD"] = "1"

    print("[1/2] build x86 (onedir)")
    _run(
        ["py", "-3.7-32", "-m", "PyInstaller", "--clean", "build_exe.spec", "--noconfirm"],
        cwd=work_root,
        env=env,
    )

    # assemble release
    print("[2/2] assemble release")
    _clean_dir(release_dir)
    _ensure_dir(release_dir)

    src_dist = os.path.join(work_root, "dist", "数据传送软件")
    src_exe = os.path.join(src_dist, "数据传送软件.exe")
    if not os.path.isfile(src_exe):
        print("[ERROR] x86 exe missing:", src_exe)
        return 3

    # copy all onedir contents into release root
    _copytree_overwrite(src_dist, release_dir)

    # rename exe to ascii
    try:
        if os.path.isfile(os.path.join(release_dir, "数据传送软件.exe")):
            os.replace(
                os.path.join(release_dir, "数据传送软件.exe"),
                os.path.join(release_dir, "data_transfer_x86.exe"),
            )
    except Exception as e:
        print("[WARN] rename exe failed:", e)

    # write readme
    with open(os.path.join(release_dir, "使用说明.txt"), "w", encoding="utf-8") as f:
        f.write("数据传送软件 - 32位发布包（x86）\\n\\n")
        f.write("运行：双击 data_transfer_x86.exe\\n\\n")
        f.write("说明：\\n")
        f.write("- 本包为 32 位版本，可在 32/64 位 Windows 上运行\\n")
        f.write("- 该版本为目录版（onedir），请保持同目录文件完整\\n\\n")
        f.write("打包时间：" + datetime.now().strftime("%Y-%m-%d %H:%M:%S") + "\\n")

    print("[OK] release:", release_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

