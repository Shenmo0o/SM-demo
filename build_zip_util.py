#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""发布目录打成单个 zip，便于拷贝分发。"""

import os
import shutil


def make_release_zip(release_dir: str, zip_base_path: str) -> str:
    """
    将 release_dir 打成 zip；压缩包内保留一层文件夹名（与 release_dir 同名）。

    :param release_dir: 例如 .../发布包_32位_20260517
    :param zip_base_path: 不含 .zip，例如 .../data_transfer_x86_20260517
    :return: 生成的 zip 完整路径
    """
    release_dir = os.path.abspath(release_dir)
    if not os.path.isdir(release_dir):
        raise FileNotFoundError(release_dir)

    zip_file = zip_base_path + ".zip"
    if os.path.isfile(zip_file):
        os.remove(zip_file)

    parent = os.path.dirname(release_dir)
    base = os.path.basename(release_dir)
    out = shutil.make_archive(zip_base_path, "zip", root_dir=parent, base_dir=base)
    return out
