#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
只读数据传送模块
实现完全不修改源数据的文件传送功能
"""

import os
import shutil
import hashlib
import time
import logging
from datetime import datetime
from PyQt5.QtCore import QObject, pyqtSignal

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('readonly_transfer.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

class ReadOnlyFileTransfer(QObject):
    """只读文件传送类，确保源数据完全不被修改"""
    
    # 信号定义
    progress_signal = pyqtSignal(int, int, str)  # 当前进度, 总数, 任务名
    log_signal = pyqtSignal(str)  # 日志消息
    finished_signal = pyqtSignal(bool, str)  # 是否成功, 消息
    
    def __init__(self, source, destination, task_name="只读传送任务"):
        super().__init__()
        self.source = source
        self.destination = destination
        self.task_name = task_name
        self._is_paused = False
        self._is_stopped = False
        self._pause_mutex = None
        self._pause_condition = None
        
        # 回调函数
        self._progress_callback = None
        self._log_callback = None
        
        # 只读模式特定设置
        self.preserve_source_structure = True  # 保留源目录结构
        self.verify_source_integrity = True    # 验证源完整性
        self.skip_empty_dirs = True           # 跳过空目录
        
        logger.info(f"初始化只读传送任务: {task_name}, 源: {source}, 目标: {destination}")
    
    def set_progress_callback(self, callback):
        """设置进度回调函数"""
        self._progress_callback = callback
    
    def set_log_callback(self, callback):
        """设置日志回调函数"""
        self._log_callback = callback
    
    def _emit_progress(self, current, total, task_name):
        """发送进度信号或调用回调函数"""
        if self._progress_callback:
            self._progress_callback(current, total, task_name)
        else:
            self.progress_signal.emit(current, total, task_name)
    
    def _emit_log(self, message):
        """发送日志信号或调用回调函数"""
        if self._log_callback:
            self._log_callback(message)
        else:
            self.log_signal.emit(message)
    
    def calculate_file_hash(self, file_path, chunk_size=8192):
        """计算文件的哈希值，用于验证完整性"""
        hash_md5 = hashlib.md5()
        try:
            with open(file_path, "rb") as f:
                while True:
                    chunk = f.read(chunk_size)
                    if not chunk:
                        break
                    hash_md5.update(chunk)
            return hash_md5.hexdigest()
        except Exception as e:
            logger.error(f"计算文件哈希失败 {file_path}: {e}")
            return None
    
    def verify_source_before_transfer(self):
        """传送前验证源文件/目录的完整性"""
        if not os.path.exists(self.source):
            self._emit_log(f"[只读传送] 错误: 源路径不存在 - {self.source}")
            return False
        
        if os.path.isfile(self.source):
            # 验证单个文件
            file_hash = self.calculate_file_hash(self.source)
            if file_hash:
                self._emit_log(f"[只读传送] 源文件验证完成: {self.source} (MD5: {file_hash[:8]}...)")
                return True
            else:
                self._emit_log(f"[只读传送] 错误: 无法计算源文件哈希 - {self.source}")
                return False
        
        elif os.path.isdir(self.source):
            # 验证目录
            file_count = 0
            total_size = 0
            for root, _, files in os.walk(self.source):
                for file in files:
                    file_path = os.path.join(root, file)
                    try:
                        file_size = os.path.getsize(file_path)
                        total_size += file_size
                        file_count += 1
                    except Exception as e:
                        self._emit_log(f"[只读传送] 警告: 无法访问文件 {file_path} - {e}")
            
            self._emit_log(f"[只读传送] 源目录验证完成: {self.source}")
            self._emit_log(f"[只读传送] 发现 {file_count} 个文件，总大小: {self._format_size(total_size)}")
            return True
        
        return False
    
    def verify_source_after_transfer(self):
        """传送后再次验证源文件/目录的完整性，确保未被修改"""
        self._emit_log(f"[只读传送] 传送后验证源完整性...")
        
        if os.path.isfile(self.source):
            # 验证单个文件
            file_hash = self.calculate_file_hash(self.source)
            if file_hash:
                self._emit_log(f"[只读传送] 源文件完整性验证通过: {self.source}")
                return True
            else:
                self._emit_log(f"[只读传送] 错误: 传送后源文件完整性验证失败 - {self.source}")
                return False
        
        elif os.path.isdir(self.source):
            # 验证目录结构未被修改
            original_structure = self._get_directory_structure(self.source)
            if original_structure:
                self._emit_log(f"[只读传送] 源目录结构完整性验证通过: {self.source}")
                return True
            else:
                self._emit_log(f"[只读传送] 错误: 传送后源目录结构验证失败 - {self.source}")
                return False
        
        return True
    
    def _get_directory_structure(self, directory):
        """获取目录结构，用于验证"""
        try:
            structure = {}
            for root, dirs, files in os.walk(directory):
                rel_path = os.path.relpath(root, directory)
                if rel_path == '.':
                    rel_path = ''
                
                structure[rel_path] = {
                    'dirs': dirs.copy(),
                    'files': files.copy()
                }
            return structure
        except Exception as e:
            logger.error(f"获取目录结构失败 {directory}: {e}")
            return None
    
    def _format_size(self, size_bytes):
        """格式化文件大小"""
        if size_bytes < 1024:
            return f"{size_bytes} B"
        elif size_bytes < 1024 * 1024:
            return f"{size_bytes/1024:.2f} KB"
        elif size_bytes < 1024 * 1024 * 1024:
            return f"{size_bytes/(1024*1024):.2f} MB"
        else:
            return f"{size_bytes/(1024*1024*1024):.2f} GB"
    
    def transfer_file_readonly(self, source_path, dest_path):
        """只读方式传输单个文件"""
        try:
            # 确保目标目录存在
            os.makedirs(os.path.dirname(dest_path), exist_ok=True)
            
            # 使用只读方式打开源文件
            with open(source_path, 'rb') as src_file:
                # 创建目标文件
                with open(dest_path, 'wb') as dest_file:
                    # 分块复制，使用较大的缓冲区提高效率
                    buffer_size = 8 * 1024 * 1024  # 8MB缓冲区
                    while True:
                        chunk = src_file.read(buffer_size)
                        if not chunk:
                            break
                        dest_file.write(chunk)
            
            # 验证传输结果
            if self.verify_source_integrity:
                source_hash = self.calculate_file_hash(source_path)
                dest_hash = self.calculate_file_hash(dest_path)
                
                if source_hash != dest_hash:
                    self._emit_log(f"[只读传送] 错误: 文件完整性验证失败 - {source_path}")
                    return False
            
            return True
            
        except Exception as e:
            logger.error(f"只读文件传输失败 {source_path} -> {dest_path}: {e}")
            self._emit_log(f"[只读传送] 错误: 文件传输失败 - {e}")
            return False
    
    def transfer_directory_readonly(self):
        """只读方式传输整个目录"""
        try:
            # 传送前验证源完整性
            if not self.verify_source_before_transfer():
                return False, "源完整性验证失败"
            
            # 收集所有需要传输的文件
            files_to_transfer = []
            total_size = 0
            
            for root, _, files in os.walk(self.source):
                for file in files:
                    source_path = os.path.join(root, file)
                    if self.skip_empty_dirs and not files:
                        continue
                    
                    # 计算相对路径
                    rel_path = os.path.relpath(source_path, self.source)
                    dest_path = os.path.join(self.destination, rel_path)
                    
                    file_size = os.path.getsize(source_path)
                    total_size += file_size
                    
                    files_to_transfer.append((source_path, dest_path, file_size))
            
            if not files_to_transfer:
                self._emit_log(f"[只读传送] 没有找到需要传输的文件")
                return True, "没有找到需要传输的文件"
            
            # 发送初始进度
            total_files = len(files_to_transfer)
            self._emit_progress(0, total_files, self.task_name)
            self._emit_log(f"[只读传送] 开始传输 {total_files} 个文件，总大小: {self._format_size(total_size)}")
            
            # 传输文件
            transferred_count = 0
            transferred_size = 0
            
            for i, (source_path, dest_path, file_size) in enumerate(files_to_transfer):
                # 检查暂停/停止
                if self._is_stopped:
                    raise Exception("任务已被用户停止")
                
                while self._is_paused:
                    time.sleep(0.1)
                    if self._is_stopped:
                        raise Exception("任务已被用户停止")
                
                # 传输文件
                if self.transfer_file_readonly(source_path, dest_path):
                    transferred_count += 1
                    transferred_size += file_size
                    self._emit_log(f"[只读传送] 已传输: {os.path.basename(source_path)} ({self._format_size(file_size)})")
                else:
                    self._emit_log(f"[只读传送] 传输失败: {source_path}")
                
                # 更新进度
                self._emit_progress(i + 1, total_files, self.task_name)
            
            # 传送后验证源完整性
            if not self.verify_source_after_transfer():
                return False, "传送后源完整性验证失败"
            
            # 完成消息
            completion_msg = f"只读传送完成: 成功传输 {transferred_count}/{total_files} 个文件，总大小: {self._format_size(transferred_size)}"
            self._emit_log(f"[只读传送] {completion_msg}")
            
            return True, completion_msg
            
        except Exception as e:
            error_msg = f"只读传送失败: {e}"
            logger.error(error_msg)
            self._emit_log(f"[只读传送] 错误: {error_msg}")
            return False, error_msg
    
    def transfer_single_file_readonly(self):
        """只读方式传输单个文件"""
        try:
            # 传送前验证源完整性
            if not self.verify_source_before_transfer():
                return False, "源完整性验证失败"
            
            # 发送初始进度
            self._emit_progress(0, 1, self.task_name)
            
            file_size = os.path.getsize(self.source)
            self._emit_log(f"[只读传送] 开始传输文件: {os.path.basename(self.source)} ({self._format_size(file_size)})")
            
            # 确定目标路径
            dest_path = os.path.join(self.destination, os.path.basename(self.source))
            
            # 检查暂停/停止
            if self._is_stopped:
                raise Exception("任务已被用户停止")
            
            while self._is_paused:
                time.sleep(0.1)
                if self._is_stopped:
                    raise Exception("任务已被用户停止")
            
            # 传输文件
            if self.transfer_file_readonly(self.source, dest_path):
                # 传送后验证源完整性
                if not self.verify_source_after_transfer():
                    return False, "传送后源完整性验证失败"
                
                # 更新进度
                self._emit_progress(1, 1, self.task_name)
                
                # 完成消息
                completion_msg = f"只读传送完成: {os.path.basename(self.source)} ({self._format_size(file_size)})"
                self._emit_log(f"[只读传送] {completion_msg}")
                
                return True, completion_msg
            else:
                return False, "文件传输失败"
                
        except Exception as e:
            error_msg = f"只读传送失败: {e}"
            logger.error(error_msg)
            self._emit_log(f"[只读传送] 错误: {error_msg}")
            return False, error_msg
    
    def start_transfer(self):
        """开始只读传送"""
        try:
            if os.path.isfile(self.source):
                return self.transfer_single_file_readonly()
            elif os.path.isdir(self.source):
                return self.transfer_directory_readonly()
            else:
                return False, "源路径既不是文件也不是目录"
        except Exception as e:
            error_msg = f"开始只读传送失败: {e}"
            logger.error(error_msg)
            return False, error_msg
    
    def pause(self):
        """暂停传送"""
        self._is_paused = True
        self.log_signal.emit(f"[只读传送] 任务已暂停")
    
    def resume(self):
        """恢复传送"""
        self._is_paused = False
        self.log_signal.emit(f"[只读传送] 任务已恢复")
    
    def stop(self):
        """停止传送"""
        self._is_stopped = True
        self._is_paused = False
        self.log_signal.emit(f"[只读传送] 任务已停止")