#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
离线生成「管理密钥」（与主程序算法一致）。

前提：
1) 在**部署/维护端**准备密钥文件（不要随客户端分发）：
   - management_key_secret.bin（推荐，任意二进制内容）
   - 或 management_key_secret.txt（文本，首尾空白会去掉）

2) 将同一份密钥文件放到**运行中的程序目录**（与 exe 或脚本同级），
   客户端才能校验带动态码的管理密钥。

用法示例：
  python generate_management_key.py
  python generate_management_key.py --minute 202604271130
"""

import argparse
import hashlib
import hmac
import os
import sys
from datetime import datetime
from typing import Optional

MGMT_SECRET_FILENAMES = (
    "management_key_secret.bin",
    "management_key_secret.txt",
)


def _app_base_dir():
    return os.path.dirname(os.path.abspath(__file__))


def _load_secret_bytes() -> Optional[bytes]:
    base = _app_base_dir()
    for name in MGMT_SECRET_FILENAMES:
        p = os.path.join(base, name)
        if not os.path.isfile(p):
            continue
        with open(p, "rb") as f:
            data = f.read().strip()
        if data:
            return data
    return None


def _otp8(minute_str: str, secret: bytes) -> int:
    digest = hmac.new(secret, minute_str.encode("utf-8"), hashlib.sha256).digest()
    return int.from_bytes(digest[-4:], "big") % 100000000


def main():
    ap = argparse.ArgumentParser(description="生成管理密钥（GM + 分钟 + 可选动态码）")
    ap.add_argument(
        "--minute",
        help="指定分钟 YYYYMMDDHHmm；默认使用本机当前时间（到分钟）",
        default=None,
    )
    args = ap.parse_args()

    secret = _load_secret_bytes()
    if args.minute:
        minute_str = args.minute.strip()
        if len(minute_str) != 12 or not minute_str.isdigit():
            print("错误：--minute 必须是 12 位数字 YYYYMMDDHHmm", file=sys.stderr)
            sys.exit(2)
    else:
        minute_str = datetime.now().strftime("%Y%m%d%H%M")

    if secret:
        code = _otp8(minute_str, secret)
        print(f"GM{minute_str}{code:08d}")
    else:
        print(f"GM{minute_str}")
        print(
            "提示：未找到密钥文件，仅输出时间码（与主程序无密钥文件时行为一致）。",
            file=sys.stderr,
        )


if __name__ == "__main__":
    main()
