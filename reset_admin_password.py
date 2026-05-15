#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
管理员密码重置脚本

用途：当管理员忘记密码时，可以通过此脚本重置管理员密码

使用方法：
1. 直接运行此脚本：python reset_admin_password.py
2. 按照提示输入新的管理员密码
3. 密码将被重置为新的密码

注意：
- 此脚本会重置所有管理员账户的密码
- 如果存在多个管理员账户，所有账户的密码都会被重置
- 建议在重置后立即登录并修改密码
"""

import sqlite3
import hashlib
import os
import sys

# 数据库文件名
db_name = 'data_transfer.db'

def reset_admin_password():
    """重置管理员密码"""
    # 检查数据库文件是否存在
    if not os.path.exists(db_name):
        print(f"错误：数据库文件 '{db_name}' 不存在。")
        print("请确保在程序目录下运行此脚本。")
        return False
    
    try:
        # 连接数据库
        conn = sqlite3.connect(db_name)
        cursor = conn.cursor()
        
        # 检查是否存在管理员账户
        cursor.execute("SELECT username FROM users WHERE role = 'admin'")
        admin_users = cursor.fetchall()
        
        if not admin_users:
            print("警告：未找到管理员账户。")
            print("是否要创建新的管理员账户？(y/n): ", end='')
            choice = input().strip().lower()
            
            if choice == 'y':
                username = input("请输入管理员用户名: ").strip()
                if not username:
                    print("错误：用户名不能为空。")
                    return False
            else:
                print("操作已取消。")
                return False
        else:
            print(f"找到 {len(admin_users)} 个管理员账户：")
            for user in admin_users:
                print(f"  - {user[0]}")
            username = admin_users[0][0]  # 使用第一个管理员账户
            print(f"\n将重置管理员账户 '{username}' 的密码。")
        
        # 输入新密码
        print("\n请输入新的管理员密码: ", end='')
        new_password = input().strip()
        
        if not new_password:
            print("错误：密码不能为空。")
            return False
        
        # 确认密码
        print("请再次输入新密码以确认: ", end='')
        confirm_password = input().strip()
        
        if new_password != confirm_password:
            print("错误：两次输入的密码不一致。")
            return False
        
        # 计算密码哈希
        password_hash = hashlib.sha256(new_password.encode()).hexdigest()
        
        # 更新密码
        if len(admin_users) > 0:
            # 更新现有管理员密码
            cursor.execute("UPDATE users SET password_hash = ? WHERE username = ?",
                          (password_hash, username))
            print(f"\n成功重置管理员账户 '{username}' 的密码。")
        else:
            # 创建新的管理员账户
            cursor.execute("INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                          (username, password_hash, 'admin'))
            print(f"\n成功创建管理员账户 '{username}'。")
        
        # 提交更改
        conn.commit()
        conn.close()
        
        print("\n密码重置完成！")
        print(f"用户名: {username}")
        print("请使用新密码登录程序。")
        return True
        
    except sqlite3.Error as e:
        print(f"数据库错误: {e}")
        return False
    except Exception as e:
        print(f"发生错误: {e}")
        return False

if __name__ == "__main__":
    print("=" * 60)
    print("管理员密码重置工具")
    print("=" * 60)
    print()
    
    success = reset_admin_password()
    
    if success:
        print("\n操作成功完成。")
    else:
        print("\n操作失败，请检查错误信息。")
    
    print("\n按 Enter 键退出...")
    input()
