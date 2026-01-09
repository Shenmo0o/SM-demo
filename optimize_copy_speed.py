#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
文件复制速度优化测试
比较不同复制方法的性能
"""

import os
import shutil
import time
from pathlib import Path

def create_test_file(size_mb=100, filename="test_file.dat"):
    """创建指定大小的测试文件"""
    print(f"创建 {size_mb}MB 测试文件: {filename}")
    with open(filename, 'wb') as f:
        f.write(os.urandom(size_mb * 1024 * 1024))
    return filename

def copy_with_shutil_copy2(source, dest):
    """使用shutil.copy2复制文件"""
    start_time = time.time()
    shutil.copy2(source, dest)
    elapsed = time.time() - start_time
    return elapsed

def copy_with_shutil_copy(source, dest):
    """使用shutil.copy复制文件（不保留元数据）"""
    start_time = time.time()
    shutil.copy(source, dest)
    elapsed = time.time() - start_time
    return elapsed

def copy_with_custom_buffer(source, dest, buffer_size=1024*1024):
    """使用自定义大缓冲区复制文件"""
    start_time = time.time()
    with open(source, 'rb') as f_src, open(dest, 'wb') as f_dest:
        while True:
            buffer = f_src.read(buffer_size)
            if not buffer:
                break
            f_dest.write(buffer)
    elapsed = time.time() - start_time
    return elapsed

def copy_with_sendfile(source, dest):
    """使用os.sendfile进行零拷贝（Linux系统）"""
    try:
        start_time = time.time()
        with open(source, 'rb') as f_src, open(dest, 'wb') as f_dest:
            # 获取文件大小
            f_src.seek(0, os.SEEK_END)
            file_size = f_src.tell()
            f_src.seek(0)
            
            # 使用sendfile进行零拷贝传输
            offset = 0
            sent = 0
            while offset < file_size:
                sent = os.sendfile(f_dest.fileno(), f_src.fileno(), offset, file_size - offset)
                if sent == 0:
                    break
                offset += sent
        
        elapsed = time.time() - start_time
        return elapsed
    except (AttributeError, OSError):
        # Windows系统或旧版Python不支持sendfile
        print("sendfile方法不可用，跳过此测试")
        return None

def benchmark_copy_methods(file_size_mb=10):
    """比较不同复制方法的性能"""
    source_file = create_test_file(file_size_mb)
    
    print(f"\n=== 文件复制性能比较 (文件大小: {file_size_mb}MB) ===")
    
    # 测试shutil.copy2（当前软件使用的方法）
    dest1 = f"test_copy2_{file_size_mb}.dat"
    time1 = copy_with_shutil_copy2(source_file, dest1)
    print(f"shutil.copy2 (保留元数据): {time1:.2f}秒")
    os.remove(dest1)
    
    # 测试shutil.copy（不保留元数据）
    dest2 = f"test_copy_{file_size_mb}.dat"
    time2 = copy_with_shutil_copy(source_file, dest2)
    print(f"shutil.copy (不保留元数据): {time2:.2f}秒")
    os.remove(dest2)
    
    # 测试自定义缓冲区
    dest3 = f"test_custom_{file_size_mb}.dat"
    time3 = copy_with_custom_buffer(source_file, dest3, buffer_size=1024*1024)
    print(f"自定义缓冲区 (1MB): {time3:.2f}秒")
    os.remove(dest3)
    
    # 测试更大的缓冲区
    dest4 = f"test_custom_big_{file_size_mb}.dat"
    time4 = copy_with_custom_buffer(source_file, dest4, buffer_size=8*1024*1024)
    print(f"自定义缓冲区 (8MB): {time4:.2f}秒")
    os.remove(dest4)
    
    # 测试sendfile（如果可用）
    dest5 = f"test_sendfile_{file_size_mb}.dat"
    time5 = copy_with_sendfile(source_file, dest5)
    if time5 is not None:
        print(f"os.sendfile (零拷贝): {time5:.2f}秒")
        os.remove(dest5)
    
    # 计算相对速度
    fastest = min(t for t in [time1, time2, time3, time4] if t is not None)
    print(f"\n最快方法耗时: {fastest:.2f}秒")
    print(f"shutil.copy2 相对速度: {time1/fastest:.1f}x")
    print(f"shutil.copy 相对速度: {time2/fastest:.1f}x")
    print(f"自定义缓冲区(1MB) 相对速度: {time3/fastest:.1f}x")
    print(f"自定义缓冲区(8MB) 相对速度: {time4/fastest:.1f}x")
    
    # 清理
    os.remove(source_file)

if __name__ == "__main__":
    # 测试不同大小的文件
    for size in [1, 10, 50, 100]:
        benchmark_copy_methods(size)
        print("\n" + "="*50 + "\n")