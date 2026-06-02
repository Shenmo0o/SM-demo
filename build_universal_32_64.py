#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
一键生成“通用发布包”（同时包含 32 位 + 64 位）

背景：
- Windows PowerShell 5.1 对“无 BOM 的 UTF-8 脚本文件”按 ANSI 解码，含中文时容易出现解析器误判。
- 为了稳定兼容中文路径/中文文件名，本脚本用 Python 驱动打包流程。

输出：
- 发布包_通用_YYYYMMDD/
  - x86/  (32 位 onedir 目录版)
  - x64/  (64 位 onefile 单文件版)
  - 启动程序_自动识别.bat
  - 使用说明.txt
  - updater.py / make_update_manifest.py（若存在）
"""

import os
import shutil
import subprocess
import sys
from datetime import datetime

from build_zip_util import make_release_zip


PROJ_DIR = os.path.abspath(os.path.dirname(__file__))
MAIN_PY = os.path.join(PROJ_DIR, "数据传送软件 (带多选和Cron定时).py")
SPEC_64 = os.path.join(PROJ_DIR, "build_exe.spec")
SPEC_32 = os.path.join(PROJ_DIR, "build_exe_32_onedir.spec")
LAUNCHER = os.path.join(PROJ_DIR, "启动程序_自动识别.bat")


def _run(cmd, cwd):
    print(">>", " ".join(cmd))
    p = subprocess.run(cmd, cwd=cwd)
    if p.returncode != 0:
        raise SystemExit(p.returncode)


def _ensure_dir(p):
    os.makedirs(p, exist_ok=True)


def _clean_dir(p):
    if os.path.isdir(p):
        shutil.rmtree(p, ignore_errors=True)

def _copytree_overwrite(src: str, dst: str):
    """
    Python 3.7 兼容：递归复制目录到目标目录（存在则覆盖）。
    不依赖 shutil.copytree(dirs_exist_ok=True)（该参数仅 3.8+ 支持）。
    """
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
    for p in (MAIN_PY, SPEC_64, SPEC_32):
        if not os.path.isfile(p):
            print("[ERROR] missing:", p)
            return 2

    date = datetime.now().strftime("%Y%m%d")
    release_dir = os.path.join(PROJ_DIR, f"发布包_通用_{date}")

    work_root = r"C:\build_datatransfer_universal_py"
    work32 = os.path.join(work_root, "x86")
    work64 = os.path.join(work_root, "x64")

    _clean_dir(work_root)
    _ensure_dir(work32)
    _ensure_dir(work64)

    print("[1/4] copy inputs to short paths")
    shutil.copy2(MAIN_PY, work32)
    shutil.copy2(SPEC_32, os.path.join(work32, "build_exe.spec"))
    shutil.copy2(MAIN_PY, work64)
    shutil.copy2(SPEC_64, os.path.join(work64, "build_exe.spec"))

    print("[2/4] build x86 (onedir)")
    env = os.environ.copy()
    env["PYINSTALLER_BUILD"] = "1"
    _run(["py", "-3.7-32", "-m", "PyInstaller", "--clean", "build_exe.spec", "--noconfirm"], cwd=work32)

    print("[3/4] build x64 (onefile)")
    _run(["py", "-3.7-64", "-m", "PyInstaller", "--clean", "build_exe.spec", "--noconfirm"], cwd=work64)

    # antivirus rename fix
    alt = os.path.join(work64, "dist", "数据传送软件.exe.notanexecutable")
    exe64 = os.path.join(work64, "dist", "数据传送软件.exe")
    if os.path.isfile(alt) and not os.path.isfile(exe64):
        os.replace(alt, exe64)

    print("[4/4] assemble release")
    _clean_dir(release_dir)
    _ensure_dir(release_dir)
    x86_out = os.path.join(release_dir, "x86")
    x64_out = os.path.join(release_dir, "x64")
    _ensure_dir(x86_out)
    _ensure_dir(x64_out)

    # x86 output: dist\\数据传送软件\\*  （拷贝后将 exe 改为纯英文名，避免 bat/cmd 乱码导致找不到中文文件名）
    src32 = os.path.join(work32, "dist", "数据传送软件")
    exe32 = os.path.join(src32, "数据传送软件.exe")
    if not os.path.isfile(exe32):
        print("[ERROR] x86 exe missing:", exe32)
        return 3
    for name in os.listdir(src32):
        sp = os.path.join(src32, name)
        dp = os.path.join(x86_out, name)
        if os.path.isdir(sp):
            _copytree_overwrite(sp, dp)
        else:
            shutil.copy2(sp, dp)

    # rename x86 exe to ascii
    try:
        src_exe32_in_release = os.path.join(x86_out, "数据传送软件.exe")
        if os.path.isfile(src_exe32_in_release):
            os.replace(src_exe32_in_release, os.path.join(x86_out, "data_transfer_x86.exe"))
    except Exception as e:
        print("[WARN] rename x86 exe failed:", e)

    if not os.path.isfile(exe64):
        print("[ERROR] x64 exe missing:", exe64)
        return 4
    # copy x64 exe to ascii name
    shutil.copy2(exe64, os.path.join(x64_out, "data_transfer_x64.exe"))

    if os.path.isfile(LAUNCHER):
        shutil.copy2(LAUNCHER, os.path.join(release_dir, os.path.basename(LAUNCHER)))

    for extra in ("updater.py", "make_update_manifest.py"):
        sp = os.path.join(PROJ_DIR, extra)
        if os.path.isfile(sp):
            shutil.copy2(sp, os.path.join(release_dir, extra))

    readme_path = os.path.join(release_dir, "使用说明.txt")
    with open(readme_path, "w", encoding="utf-8") as f:
        f.write("数据传送软件 - 通用发布包（32位 + 64位）\n\n")
        f.write("目录说明：\n")
        f.write("- x86 : 32 位版本（兼容 32 位系统；也可在 64 位系统运行）\n")
        f.write("- x64 : 64 位版本（仅 64 位系统可运行）\n\n")
        f.write("推荐启动方式：\n")
        f.write("- 双击 启动程序_自动识别.bat\n\n")
        f.write("可执行文件名（已使用纯英文，避免乱码问题）：\n")
        f.write("- x86\\data_transfer_x86.exe\n")
        f.write("- x64\\data_transfer_x64.exe\n\n")
        f.write("日志说明：\n")
        f.write("- watchdog.log：仅在看门狗模式/重启相关时生成\n")
        f.write("- data_transfer_app.log：默认关闭（需在 设置-其它设置 勾选后才会写入）\n\n")
        f.write("打包时间：" + datetime.now().strftime("%Y-%m-%d %H:%M:%S") + "\n")
        f.write("\n分发：也可使用同目录 data_transfer_universal_日期.zip（解压后按上文启动）\n")

    print("[5/5] create distribution zip")
    zip_base = os.path.join(PROJ_DIR, f"data_transfer_universal_{date}")
    zip_path = make_release_zip(release_dir, zip_base)

    print("[OK] release:", release_dir)
    print("[OK] zip:", zip_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

