#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
授权码生成器（授权方使用）

用途：
- 将部署端提供的「8位锚码」粘贴进来，一键生成「10位以内授权码」（30分钟有效）
- 自动读取/初始化 issuer_authorization_master.secret（仅授权方持有，勿放入客户端安装包）
"""

import hashlib
import hmac
import os
import sys
import time
from datetime import datetime

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QGuiApplication
from PyQt5.QtWidgets import (
    QApplication,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

_DEPLOY_ANCHOR_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
_ISSUER_SECRET_FILENAME = "issuer_authorization_master.secret"


def _base_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def _secret_path():
    return os.path.join(_base_dir(), _ISSUER_SECRET_FILENAME)


def _load_issuer_secret():
    p = _secret_path()
    if not os.path.isfile(p):
        return None
    try:
        with open(p, "rb") as f:
            data = f.read().strip()
        return data or None
    except Exception:
        return None


def _init_issuer_secret_if_missing():
    p = _secret_path()
    if os.path.isfile(p):
        return True
    try:
        secret = os.urandom(32)
        with open(p, "wb") as f:
            f.write(secret)
        return True
    except Exception:
        return False


def issue_authorization_code_plain(deploy_anchor_plain: str, issuer_secret: bytes, dt=None):
    """输出 10 位明文授权码（30 分钟时间片）。"""
    anchor = (deploy_anchor_plain or "").strip().upper()
    if len(anchor) != 8 or any(c not in _DEPLOY_ANCHOR_ALPHABET for c in anchor):
        raise ValueError("锚码必须为 8 位，且只包含 23456789ABCDEFGHJKLMNPQRSTUVWXYZ")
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


class IssuerTool(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("授权码生成器")
        self.setModal(False)
        self.resize(560, 260)

        root = QVBoxLayout(self)

        tip = QLabel(
            "使用方法：把部署端的 8 位锚码粘贴到下方，点击“生成授权码”。\n"
            "授权码 30 分钟有效（按本机时间片）。授权方密钥文件仅保留在本机。"
        )
        tip.setWordWrap(True)
        tip.setStyleSheet("QLabel { color:#333; }")
        root.addWidget(tip)

        secret_box = QGroupBox("授权方密钥文件")
        secret_form = QFormLayout(secret_box)
        self.secret_path_edit = QLineEdit(_secret_path())
        self.secret_path_edit.setReadOnly(True)
        self.secret_status = QLabel("")
        self.secret_status.setWordWrap(True)
        secret_form.addRow("路径:", self.secret_path_edit)
        secret_form.addRow("状态:", self.secret_status)

        sec_btns = QHBoxLayout()
        self.init_secret_btn = QPushButton("初始化/修复密钥文件")
        self.reload_secret_btn = QPushButton("重新加载")
        sec_btns.addWidget(self.init_secret_btn)
        sec_btns.addWidget(self.reload_secret_btn)
        sec_btns.addStretch()
        secw = QWidget()
        secw.setLayout(sec_btns)
        secret_form.addRow(secw)

        root.addWidget(secret_box)

        gen_box = QGroupBox("生成授权码")
        gen_form = QFormLayout(gen_box)
        self.anchor_edit = QLineEdit()
        self.anchor_edit.setPlaceholderText("部署端锚码（8位）")
        self.code_edit = QLineEdit()
        self.code_edit.setReadOnly(True)
        self.code_edit.setPlaceholderText("授权码（10位）")

        btns = QHBoxLayout()
        self.gen_btn = QPushButton("生成授权码")
        self.copy_btn = QPushButton("复制")
        self.copy_btn.setEnabled(False)
        btns.addWidget(self.gen_btn)
        btns.addWidget(self.copy_btn)
        btns.addStretch()

        gen_form.addRow("锚码:", self.anchor_edit)
        btnw = QWidget()
        btnw.setLayout(btns)
        gen_form.addRow(btnw)
        gen_form.addRow("授权码:", self.code_edit)
        root.addWidget(gen_box)

        self.init_secret_btn.clicked.connect(self._on_init_secret)
        self.reload_secret_btn.clicked.connect(self._reload_secret_status)
        self.gen_btn.clicked.connect(self._on_generate)
        self.copy_btn.clicked.connect(self._on_copy)

        self._reload_secret_status()

    def _reload_secret_status(self):
        sec = _load_issuer_secret()
        if sec:
            self.secret_status.setText(f"已加载（{len(sec)} bytes）。请备份该文件，丢失会导致历史授权码不可复现。")
            self.secret_status.setStyleSheet("QLabel { color:#1b5e20; }")
        else:
            self.secret_status.setText("未找到或为空：issuer_authorization_master.secret（请先初始化）。")
            self.secret_status.setStyleSheet("QLabel { color:#b71c1c; }")

    def _on_init_secret(self):
        ok = _init_issuer_secret_if_missing()
        if not ok:
            QMessageBox.critical(self, "失败", "无法创建密钥文件，请检查目录权限。")
            return
        QMessageBox.information(
            self,
            "完成",
            "密钥文件已就绪。\n\n重要：请把 issuer_authorization_master.secret 备份到安全位置，且不要放入客户端安装包。",
        )
        self._reload_secret_status()

    def _on_generate(self):
        sec = _load_issuer_secret()
        if not sec:
            QMessageBox.warning(self, "提示", "请先初始化密钥文件。")
            return
        anchor = (self.anchor_edit.text() or "").strip().upper()
        try:
            code = issue_authorization_code_plain(anchor, sec, datetime.now())
        except Exception as e:
            QMessageBox.warning(self, "输入错误", str(e))
            return
        self.code_edit.setText(code)
        self.copy_btn.setEnabled(True)

        # 小提示：剩余有效时间
        remain = 1800 - (int(time.time()) % 1800)
        self.setWindowTitle(f"授权码生成器（剩余约 {remain}s）")

    def _on_copy(self):
        t = (self.code_edit.text() or "").strip()
        if not t:
            return
        try:
            QGuiApplication.clipboard().setText(t)
        except Exception:
            pass


def main():
    app = QApplication(sys.argv)
    w = IssuerTool()
    w.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()

