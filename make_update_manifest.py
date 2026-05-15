#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
发布小工具：生成共享更新目录的 update.json

用途：
- 选择一个 ZIP 更新包
- 自动计算 SHA256
- 生成/覆盖 update.json（latest_version / zip / sha256 / notes）

不依赖第三方库，适合内网环境。
"""

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="生成 update.json（用于客户端“检查更新”）"
    )
    ap.add_argument("--zip", dest="zip_path", required=True, help="更新包 ZIP 路径（可本地或共享路径）")
    ap.add_argument("--version", dest="version", required=True, help="版本号，例如 1.0.1")
    ap.add_argument("--notes", dest="notes", default="", help="更新说明（可留空）")
    ap.add_argument(
        "--outdir",
        dest="outdir",
        default="",
        help="输出目录（默认使用 ZIP 所在目录；建议指向共享更新目录）",
    )
    ap.add_argument(
        "--zip-name",
        dest="zip_name",
        default="",
        help="写入 manifest 的 zip 字段（默认使用 ZIP 文件名）",
    )
    args = ap.parse_args(argv)

    zip_path = os.path.abspath(args.zip_path)
    if not os.path.isfile(zip_path):
        print(f"[ERROR] ZIP 不存在: {zip_path}")
        return 2

    outdir = args.outdir.strip() or os.path.dirname(zip_path)
    outdir = os.path.abspath(outdir)
    os.makedirs(outdir, exist_ok=True)

    zip_name = (args.zip_name or "").strip() or os.path.basename(zip_path)
    sha = sha256_file(zip_path)

    manifest = {
        "latest_version": str(args.version).strip(),
        "zip": zip_name,
        "sha256": sha,
        "notes": str(args.notes or "").strip(),
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }

    manifest_path = os.path.join(outdir, "update.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    print("[OK] 已生成 update.json")
    print(f"     路径: {manifest_path}")
    print(f"     版本: {manifest['latest_version']}")
    print(f"     ZIP : {manifest['zip']}")
    print(f"     SHA : {manifest['sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

