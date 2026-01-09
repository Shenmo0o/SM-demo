import sqlite3
import hashlib

# 连接数据库
conn = sqlite3.connect('data_transfer.db')
cursor = conn.cursor()

# 添加普通用户，不需要密码
username = "user"
password = ""  # 空密码
role = "user"

# 计算密码哈希（即使是空密码也要计算哈希）
password_hash = hashlib.sha256(password.encode()).hexdigest()

try:
    # 插入新用户
    cursor.execute("INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                   (username, password_hash, role))
    conn.commit()
    print(f"成功添加普通用户: {username}")
    print("用户名: user")
    print("密码: (空)")
    print("角色: user (普通用户)")
except sqlite3.IntegrityError:
    print(f"用户 '{username}' 已存在")
except Exception as e:
    print(f"添加用户时出错: {e}")

# 关闭连接
conn.close()