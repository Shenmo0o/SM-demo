#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
查询当前管理密钥脚本（仅供管理员使用）

用途：快速查询当前有效的管理密钥

使用方法：
1. 直接运行此脚本：python 查询当前管理密钥.py
2. 脚本会显示当前的管理密钥
"""

from datetime import datetime

def get_management_key():
    """生成当前的管理密钥（基于当前年月）"""
    now = datetime.now()
    year_month = now.strftime("%Y%m")
    return f"GM{year_month}"

if __name__ == "__main__":
    print("=" * 60)
    print("当前管理密钥查询")
    print("=" * 60)
    print()
    
    # 获取当前日期信息
    now = datetime.now()
    current_date = now.strftime("%Y年%m月%d日")
    current_year_month = now.strftime("%Y年%m月")
    
    # 生成管理密钥
    management_key = get_management_key()
    
    print(f"当前日期: {current_date}")
    print(f"当前年月: {current_year_month}")
    print()
    print(f"当前管理密钥: {management_key}")
    print()
    print("=" * 60)
    print("说明：")
    print("- 管理密钥基于当前年月动态生成，每月自动更新")
    print("- 用于关闭软件验证和其他需要管理员权限的操作")
    print("=" * 60)
    print()
    print("按 Enter 键退出...")
    input()
