#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
独立更新器（内网共享 ZIP 整包更新）

设计目标：稳定优先
- 主程序退出后再替换（避免 Windows 占用导致失败）
- 先校验 SHA256，再备份当前版本目录，再解压覆盖
- 失败尽量回滚（至少保留备份）
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_mkdir(p: str):
    os.makedirs(p, exist_ok=True)


def _copytree_overwrite(src: str, dst: str, ignore_names=None):
    ignore_names = set(ignore_names or [])
    for root, dirs, files in os.walk(src):
        rel = os.path.relpath(root, src)
        out_dir = dst if rel == "." else os.path.join(dst, rel)
        _safe_mkdir(out_dir)
        # 过滤目录
        dirs[:] = [d for d in dirs if d not in ignore_names]
        for fn in files:
            if fn in ignore_names:
                continue
            sp = os.path.join(root, fn)
            dp = os.path.join(out_dir, fn)
            _safe_mkdir(os.path.dirname(dp))
            shutil.copy2(sp, dp)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", dest="zip_path", required=True)
    ap.add_argument("--sha256", dest="sha256_hex", default="")
    ap.add_argument("--target", dest="target_dir", required=True)
    ap.add_argument("--restart", dest="restart_json", required=True)
    args = ap.parse_args()

    zip_path = args.zip_path
    sha256_hex = (args.sha256_hex or "").strip().lower()
    target_dir = args.target_dir
    restart_cmd = json.loads(args.restart_json)

    # 等待主程序退出（简单等待，避免占用）
    time.sleep(1.2)

    if not os.path.isfile(zip_path):
        raise SystemExit(f"ZIP 不存在: {zip_path}")

    if sha256_hex:
        got = _sha256_file(zip_path)
        if got.lower() != sha256_hex:
            raise SystemExit(f"SHA256 校验失败: expected={sha256_hex} got={got}")

    # 解压到临时目录
    work = tempfile.mkdtemp(prefix="data_transfer_update_")
    extract_dir = os.path.join(work, "extract")
    _safe_mkdir(extract_dir)
    with zipfile.ZipFile(zip_path, "r") as z:
        z.extractall(extract_dir)

    # ZIP 内可能包含一个顶层目录（常见打包方式）
    top_entries = [os.path.join(extract_dir, x) for x in os.listdir(extract_dir)]
    top_dirs = [p for p in top_entries if os.path.isdir(p)]
    payload_dir = top_dirs[0] if len(top_dirs) == 1 else extract_dir

    # 备份当前版本目录
    backup_root = os.path.join(target_dir, "backup")
    _safe_mkdir(backup_root)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    backup_dir = os.path.join(backup_root, f"app_backup_{stamp}")
    _safe_mkdir(backup_dir)

    # 不备份/不覆盖的数据文件（长期运行数据）
    ignore = {
        "data_transfer.db",
        "data_transfer_app.log",
        "watchdog.log",
        "backup",
        "__pycache__",
    }
    # 备份：只备份程序文件（忽略 db/log/backup）
    _copytree_overwrite(target_dir, backup_dir, ignore_names=ignore)

    # 覆盖更新：同样忽略 db/log/backup
    _copytree_overwrite(payload_dir, target_dir, ignore_names=ignore)

    # 重启主程序
    try:
        subprocess.Popen(restart_cmd, cwd=target_dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        subprocess.Popen(restart_cmd, cwd=target_dir)


if __name__ == "__main__":
    main()

