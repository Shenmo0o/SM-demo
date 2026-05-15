#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
授权方：根据「部署锚码」签发管理员改密授权码（≤10位明文，30分钟有效）。

密钥文件（仅授权方机器持有，勿放入客户端安装包）：
  issuer_authorization_master.secret

用法：
  方式1（推荐，最简单）：直接运行后按提示输入锚码
    python issue_admin_authorization.py

  方式2：命令行传参
    python issue_admin_authorization.py --anchor ABCD1234

算法与主程序内 issue_authorization_code_plain 保持一致。
"""

import argparse
import hashlib
import hmac
import os
import sys
from datetime import datetime

_DEPLOY_ANCHOR_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def _load_issuer_secret():
    base = os.path.dirname(os.path.abspath(__file__))
    p = os.path.join(base, "issuer_authorization_master.secret")
    if not os.path.isfile(p):
        print("错误：未找到 issuer_authorization_master.secret", file=sys.stderr)
        sys.exit(2)
    with open(p, "rb") as f:
        data = f.read().strip()
    if not data:
        print("错误：issuer_authorization_master.secret 为空", file=sys.stderr)
        sys.exit(2)
    return data


def issue_authorization_code_plain(deploy_anchor_plain: str, issuer_secret: bytes, dt=None):
    anchor = (deploy_anchor_plain or "").strip().upper()
    if len(anchor) != 8 or any(c not in _DEPLOY_ANCHOR_ALPHABET for c in anchor):
        raise ValueError("deploy_anchor 必须为 8 位且字符集合法")
    if dt is None:
        dt = datetime.now()
    slot = int(dt.timestamp() // 1800)  # 30 分钟时间片
    msg = f"{anchor}|{slot}".encode("utf-8")
    digest = hmac.new(issuer_secret, msg, hashlib.sha256).digest()
    val = int.from_bytes(digest[:6], "big")
    out = []
    for _ in range(10):
        out.append(_DEPLOY_ANCHOR_ALPHABET[val % 32])
        val //= 32
    return "".join(out)


def main():
    ap = argparse.ArgumentParser(description="签发 30 分钟有效的管理员改密授权码（≤10位）")
    ap.add_argument("--anchor", required=False, help="部署端提供的 8 位锚码（不传则交互输入）")
    args = ap.parse_args()

    sec = _load_issuer_secret()
    anchor = (args.anchor or "").strip()
    if not anchor:
        try:
            anchor = input("请输入部署端 8 位锚码（例如 ABCD1234）：").strip()
        except KeyboardInterrupt:
            print("\n已取消。", file=sys.stderr)
            sys.exit(1)
    try:
        code = issue_authorization_code_plain(anchor, sec)
        print(code)
    except Exception as e:
        print(f"错误：{e}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
