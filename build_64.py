#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
单独打包 64 位（x64）

输出：
 - 发布包_64位_YYYYMMDD\  （单文件 exe）
 - data_transfer_x64_YYYYMMDD.zip  （推荐现场只拷贝此 zip）

打包依赖：py -3.7-64 可用，且安装了 PyInstaller/依赖
"""

import os
import shutil
import subprocess
from datetime import datetime

from build_zip_util import make_release_zip


PROJ_DIR = os.path.abspath(os.path.dirname(__file__))
MAIN_PY = os.path.join(PROJ_DIR, "数据传送软件 (带多选和Cron定时).py")
SPEC_64 = os.path.join(PROJ_DIR, "build_exe.spec")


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


def main() -> int:
    if not os.path.isfile(MAIN_PY):
        print("[ERROR] missing:", MAIN_PY)
        return 2
    if not os.path.isfile(SPEC_64):
        print("[ERROR] missing:", SPEC_64)
        return 2

    date = datetime.now().strftime("%Y%m%d")
    release_dir = os.path.join(PROJ_DIR, f"发布包_64位_{date}")

    work_root = r"C:\build_datatransfer_x64"
    _clean_dir(work_root)
    _ensure_dir(work_root)

    # copy inputs to short path
    shutil.copy2(MAIN_PY, os.path.join(work_root, os.path.basename(MAIN_PY)))
    shutil.copy2(SPEC_64, os.path.join(work_root, "build_exe.spec"))

    env = os.environ.copy()
    env["PYINSTALLER_BUILD"] = "1"

    print("[1/3] build x64 (onefile)")
    _run(
        ["py", "-3.7-64", "-m", "PyInstaller", "--clean", "build_exe.spec", "--noconfirm"],
        cwd=work_root,
        env=env,
    )

    # antivirus rename fix
    alt = os.path.join(work_root, "dist", "数据传送软件.exe.notanexecutable")
    exe = os.path.join(work_root, "dist", "数据传送软件.exe")
    if os.path.isfile(alt) and not os.path.isfile(exe):
        os.replace(alt, exe)

    print("[2/3] assemble release")
    _clean_dir(release_dir)
    _ensure_dir(release_dir)

    if not os.path.isfile(exe):
        print("[ERROR] x64 exe missing:", exe)
        return 3

    out_exe = os.path.join(release_dir, "data_transfer_x64.exe")
    shutil.copy2(exe, out_exe)

    with open(os.path.join(release_dir, "使用说明.txt"), "w", encoding="utf-8") as f:
        f.write("数据传送软件 - 64位发布包（x64）\n\n")
        f.write("推荐分发：上级目录中的 data_transfer_x64_日期.zip（只拷贝一个 zip 即可）\n\n")
        f.write("部署步骤：\n")
        f.write("1. 将 zip 复制到目标电脑\n")
        f.write("2. 解压后进入解压出的文件夹\n")
        f.write("3. 双击 data_transfer_x64.exe 运行\n\n")
        f.write("说明：本包为 64 位版本，仅支持 64 位 Windows\n\n")
        f.write("打包时间：" + datetime.now().strftime("%Y-%m-%d %H:%M:%S") + "\n")

    print("[3/3] create distribution zip")
    zip_base = os.path.join(PROJ_DIR, f"data_transfer_x64_{date}")
    zip_path = make_release_zip(release_dir, zip_base)

    print("[OK] release:", release_dir)
    print("[OK] zip:", zip_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

