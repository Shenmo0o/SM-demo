#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
数据传送软件 (支持多选、cron定时和权限管理)
作者: TDG-TE:Shen.GM
开发时间: 2024年
"""

import sys
import os
import sqlite3
import hashlib
import logging
from datetime import datetime, timedelta
import pandas as pd
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QVBoxLayout, QWidget, QPushButton, 
    QTableWidget, QTableWidgetItem, QFileDialog, QMessageBox, 
    QTabWidget, QLabel, QFormLayout, QLineEdit, QComboBox, 
    QDialog, QHBoxLayout, QHeaderView, QAbstractItemView, 
    QGroupBox, QTextEdit, QCheckBox, QDateEdit, QTimeEdit,
    QAction, QMenu, QProgressBar, QSplitter, QSizePolicy,
    QInputDialog, QSpinBox, QTextBrowser, QToolBar, QStatusBar,
    QFrame, QListWidget, QListWidgetItem, QStackedWidget, QRadioButton,
    QDialogButtonBox, QScrollArea
)
from PyQt5.QtPrintSupport import QPrinter, QPrintDialog
from PyQt5.QtCore import Qt, QTimer, QThread, pyqtSignal, QDate, QTime, QSize, QObject, QEvent
from PyQt5.QtGui import QFont, QColor, QIcon
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
import traceback

# 配置日志
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('data_transfer_app.log', encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

# 数据库名称
db_name = 'data_transfer.db'

def init_db():
    """初始化数据库"""
    logger.debug("initializing database...")
    try:
        conn = sqlite3.connect(db_name)
        cursor = conn.cursor()
        
        # 创建用户表
        cursor.execute('''CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user'
        )''')
        
        # 创建任务表，使用实际的表结构
        cursor.execute('''CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            source_path TEXT NOT NULL,
            destination_path TEXT NOT NULL,
            file_filter TEXT,
            date_filter INTEGER DEFAULT -1,
            start_date_filter TEXT,
            end_date_filter TEXT,
            schedule_interval INTEGER DEFAULT 0,
            cron_expression TEXT,
            is_enabled INTEGER DEFAULT 1,
            duplicate_handling TEXT DEFAULT 'skip',
            last_upload_time TEXT,
            upload_status INTEGER DEFAULT 0
        )''')
        
        # 创建传送日志表
        cursor.execute('''CREATE TABLE IF NOT EXISTS transfer_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER,
            file_path TEXT,
            status TEXT,
            timestamp TEXT,
            FOREIGN KEY (task_id) REFERENCES tasks (id)
        )''')
        
        # 创建传输进度表，用于支持断点续传
        cursor.execute('''CREATE TABLE IF NOT EXISTS transfer_progress (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER,
            file_path TEXT,
            dest_path TEXT,
            bytes_transferred INTEGER DEFAULT 0,
            total_bytes INTEGER DEFAULT 0
        )''')
        
        # 创建配置表，用于存储软件设置
        cursor.execute('''CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )''')
        
        # 创建配置文件表
        cursor.execute('''CREATE TABLE IF NOT EXISTS config_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            file_path TEXT UNIQUE NOT NULL,
            last_used TEXT
        )''')
        
        # 创建用户反馈表
        cursor.execute('''CREATE TABLE IF NOT EXISTS feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            content TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            is_read INTEGER DEFAULT 0
        )''')
        
        conn.commit()
        logger.debug("database initialized successfully.")
    except Exception as e:
        logger.error(f"database initialization failed: {e}")
        raise
    finally:
        # 确保数据库连接在异常情况下也能正确关闭
        if 'conn' in locals():
            try:
                conn.close()
            except Exception:
                pass

class TransferWorker(QThread):
    """文件传送工作线程"""
    progress = pyqtSignal(str, str, str, str)  # 文件路径, 状态, 详细信息, 任务ID
    finished_signal = pyqtSignal(str, str)  # 任务ID, 状态
    log_signal = pyqtSignal(str)  # 日志信号
    
    def __init__(self, task_id, source_path, destination_path, file_filter_str=None, 
                 date_filter_days=-1, start_date_str=None, end_date_str=None, 
                 repeat_handling='skip', parent=None):
        super().__init__(parent)
        self.task_id = task_id
        self.source_path = source_path
        self.destination_path = destination_path
        self.file_filter_str = file_filter_str
        self.date_filter_days = date_filter_days
        self.start_date_str = start_date_str
        self.end_date_str = end_date_str
        self.repeat_handling = repeat_handling
        self.is_paused = False
        self.is_stopped = False
        self._pause_condition = None
    
    def _compare_file_content(self, file1, file2):
        """比较两个文件的内容是否相同"""
        try:
            # 首先比较文件大小，不同则直接返回False
            file1_size = os.path.getsize(file1)
            file2_size = os.path.getsize(file2)
            
            if file1_size != file2_size:
                return False
            
            # 对于大文件，使用更大的缓冲区提高效率
            buffer_size = 65536  # 64KB缓冲区，比默认的4KB更快
            
            with open(file1, 'rb') as f1, open(file2, 'rb') as f2:
                while True:
                    # 读取固定大小的块
                    chunk1 = f1.read(buffer_size)
                    chunk2 = f2.read(buffer_size)
                    
                    # 如果块不相等，返回False
                    if chunk1 != chunk2:
                        return False
                    # 如果两个块都为空，说明文件比较完毕
                    elif not chunk1 and not chunk2:
                        return True
        except Exception as e:
            # 处理文件读取错误
            self.log_signal.emit(f"比较文件内容时出错: {str(e)}")
            return False
        
    def run(self):
        """执行文件传送任务"""
        # 确保os模块可用
        import os
        # 初始化变量，确保在所有分支中都可用
        transferred_files = 0
        total_files = 0
        
        try:
            self.log_signal.emit(f"开始执行任务 {self.task_id}: {self.source_path} -> {self.destination_path}")
            
            # 增强路径有效性检查
            # 1. 检查源路径是否存在
            if not os.path.exists(self.source_path):
                error_msg = f"源路径 '{self.source_path}' 不存在"
                self.log_signal.emit(f"任务 {self.task_id}: {error_msg}")
                self.progress.emit('', 'error', error_msg, str(self.task_id))
                self.finished_signal.emit(str(self.task_id), "error")
                return
            
            # 2. 检查源路径是否有读取权限
            try:
                os.access(self.source_path, os.R_OK)
            except Exception:
                error_msg = f"无法读取源路径 '{self.source_path}'，请检查权限"
                self.log_signal.emit(f"任务 {self.task_id}: {error_msg}")
                self.progress.emit('', 'error', error_msg, str(self.task_id))
                self.finished_signal.emit(str(self.task_id), "error")
                return
            
            # 3. 检查目标路径是否有写入权限
            try:
                # 检查是否为FTP路径
                is_ftp = self.destination_path.lower().startswith('ftp:') or self.destination_path.lower().startswith('ftps:')
                if not is_ftp:
                    # 确保目标目录存在（仅本地路径需要）
                    os.makedirs(self.destination_path, exist_ok=True)
                    # 测试写入权限
                    test_file = os.path.join(self.destination_path, ".write_test.tmp")
                    with open(test_file, 'w') as f:
                        f.write("test")
                    os.remove(test_file)
            except Exception as e:
                error_msg = f"无法写入目标路径 '{self.destination_path}'，请检查权限: {e}"
                self.log_signal.emit(f"任务 {self.task_id}: {error_msg}")
                self.progress.emit('', 'error', error_msg, str(self.task_id))
                self.finished_signal.emit(str(self.task_id), "error")
                return
            
            # 4. 检查源路径和目标路径是否为同一位置
            try:
                source_real = os.path.realpath(self.source_path)
                dest_real = os.path.realpath(self.destination_path)
                if source_real == dest_real:
                    error_msg = "源路径和目标路径不能相同"
                    self.log_signal.emit(f"任务 {self.task_id}: {error_msg}")
                    self.progress.emit('', 'error', error_msg, str(self.task_id))
                    self.finished_signal.emit(str(self.task_id), "error")
                    return
            except Exception:
                # 如果获取真实路径失败，跳过此检查
                pass
            
            # 获取要传送的文件列表
            files_to_transfer = self._get_files_to_transfer()
            
            total_files = len(files_to_transfer)
            transferred_files = 0
            
            # 任务开始时发送初始进度更新，显示0%进度条
            initial_progress = f"0/{total_files}"
            self.progress.emit('', 'progress', initial_progress, str(self.task_id))
            
            if not files_to_transfer:
                self.log_signal.emit(f"任务 {self.task_id}: 没有找到需要传送的文件")
                # 发送100%进度更新
                self.progress.emit('', 'progress', f"0/0", str(self.task_id))
                self.finished_signal.emit(str(self.task_id), "completed")
                return
            
            self.log_signal.emit(f"任务 {self.task_id}: 找到 {total_files} 个文件需要传送")
            
            # 确保目标目录存在（再次检查，防止并发修改，仅本地路径需要）
            is_ftp = self.destination_path.lower().startswith('ftp:') or self.destination_path.lower().startswith('ftps:')
            if not is_ftp:
                os.makedirs(self.destination_path, exist_ok=True)
            
            # 传送每个文件
            for file_path in files_to_transfer:
                if self.is_stopped:
                    self.log_signal.emit(f"任务 {self.task_id}: 任务被停止")
                    self.finished_signal.emit(str(self.task_id), "stopped")
                    return
                
                # 检查暂停
                while self.is_paused and not self.is_stopped:
                    self.msleep(100)  # 暂停100毫秒
                
                if self.is_stopped:
                    self.log_signal.emit(f"任务 {self.task_id}: 任务被停止")
                    self.finished_signal.emit(str(self.task_id), "stopped")
                    return
                
                # 1. 检查源文件是否存在（防止遍历后被删除）
                if not os.path.exists(file_path):
                    error_msg = '文件不存在，可能已被删除'
                    self.progress.emit(file_path, 'error', error_msg, str(self.task_id))
                    self.log_signal.emit(f"任务 {self.task_id}: 文件不存在，可能已被删除: {file_path}")
                    continue
                
                # 2. 检查源文件是否可读
                if not os.access(file_path, os.R_OK):
                    error_msg = '文件不可读，没有读取权限'
                    self.progress.emit(file_path, 'error', error_msg, str(self.task_id))
                    self.log_signal.emit(f"任务 {self.task_id}: 文件不可读，没有读取权限: {file_path}")
                    continue
                
                # 3. 检查目标文件是否已存在
                dest_file_path = os.path.join(self.destination_path, os.path.basename(file_path))
                if os.path.exists(dest_file_path):
                    # 获取源文件和目标文件的属性
                    source_stat = os.stat(file_path)
                    dest_stat = os.stat(dest_file_path)
                    
                    if self.repeat_handling == 'skip_by_size_date':
                        # 日期大小一致跳过
                        if source_stat.st_size == dest_stat.st_size and source_stat.st_mtime == dest_stat.st_mtime:
                            self.progress.emit(file_path, "skipped", "文件大小和日期相同，跳过", str(self.task_id))
                            self.log_signal.emit(f"任务 {self.task_id}: 文件大小和日期相同，跳过 {file_path}")
                            transferred_files += 1
                            continue
                        else:
                            # 大小或日期不同，执行覆盖
                            self.log_signal.emit(f"任务 {self.task_id}: 文件大小或日期不同，覆盖 {file_path}")
                    elif self.repeat_handling == 'overwrite_by_size_date':
                        # 日期大小不一致覆盖
                        if source_stat.st_size == dest_stat.st_size and source_stat.st_mtime == dest_stat.st_mtime:
                            self.progress.emit(file_path, "skipped", "文件大小和日期相同，跳过", str(self.task_id))
                            self.log_signal.emit(f"任务 {self.task_id}: 文件大小和日期相同，跳过 {file_path}")
                            transferred_files += 1
                            continue
                        else:
                            # 大小或日期不同，执行覆盖
                            self.log_signal.emit(f"任务 {self.task_id}: 文件大小或日期不同，覆盖 {file_path}")
                    elif self.repeat_handling == 'skip_by_content':
                        # 文件内容是否一致，如果一致则跳过不一致覆盖
                        if self._compare_file_content(file_path, dest_file_path):
                            self.progress.emit(file_path, "skipped", "文件内容相同，跳过", str(self.task_id))
                            self.log_signal.emit(f"任务 {self.task_id}: 文件内容相同，跳过 {file_path}")
                            transferred_files += 1
                            continue
                        else:
                            # 文件内容不同，执行覆盖
                            self.log_signal.emit(f"任务 {self.task_id}: 文件内容不同，覆盖 {file_path}")
                
                # 执行分块文件传送
                success, msg = self._transfer_file_chunked(file_path, dest_file_path)
                if success:
                    self.progress.emit(file_path, "success", msg, str(self.task_id))
                    transferred_files += 1
                else:
                    error_msg = f"传送失败: {msg}"
                    self.progress.emit(file_path, 'error', error_msg, str(self.task_id))
                    self.log_signal.emit(f"任务 {self.task_id}: 传送文件 {file_path} 时出错: {msg}")
                    # 记录详细错误堆栈
                    import traceback
                    self.log_signal.emit(f"任务 {self.task_id}: 详细错误信息: {traceback.format_exc()}")
                
                # 发送进度更新
                progress_text = f"{transferred_files}/{total_files}"
                self.progress.emit(file_path, "progress", progress_text, str(self.task_id))
            
            # 任务完成时发送100%进度更新
            final_progress = f"{transferred_files}/{total_files}"
            self.progress.emit('', 'progress', final_progress, str(self.task_id))
            
            self.log_signal.emit(f"任务 {self.task_id}: 传送完成，共处理 {transferred_files}/{total_files} 个文件")
            self.finished_signal.emit(str(self.task_id), "completed")
            
        except Exception as e:
            error_msg = f"任务执行出错: {str(e)}"
            self.log_signal.emit(f"任务 {self.task_id}: 执行出错: {e}")
            # 出错时发送当前进度更新
            self.progress.emit('', 'progress', f"{transferred_files}/{total_files}", str(self.task_id))
            self.finished_signal.emit(str(self.task_id), "error")
    
    def _get_files_to_transfer(self):
        """获取需要传送的文件列表，支持断点续传"""
        files_to_transfer = []
        
        # 检查源路径是否存在
        if not os.path.exists(self.source_path):
            self.log_signal.emit(f"源路径不存在: {self.source_path}")
            return files_to_transfer
        
        # 获取已传输文件的进度记录
        import sqlite3
        conn = sqlite3.connect(db_name)
        cursor = conn.cursor()
        cursor.execute('''SELECT file_path, bytes_transferred, total_bytes, status 
                          FROM transfer_progress 
                          WHERE task_id = ?''',
                        (self.task_id,))
        progress_records = cursor.fetchall()
        conn.close()
        
        # 构建已传输文件的字典
        transferred_files = {}
        for record in progress_records:
            file_path, bytes_transferred, total_bytes, status = record
            transferred_files[file_path] = {
                'bytes_transferred': bytes_transferred,
                'total_bytes': total_bytes,
                'status': status
            }
        
        # 如果是文件
        if os.path.isfile(self.source_path):
            if self._should_transfer_file(self.source_path):
                # 检查文件是否已完成传输
                if self.source_path in transferred_files:
                    if transferred_files[self.source_path]['status'] == 'completed':
                        self.log_signal.emit(f"文件 {self.source_path} 已传输完成，跳过")
                    else:
                        # 继续传输部分传输的文件
                        files_to_transfer.append(self.source_path)
                else:
                    # 新文件，添加到传输列表
                    files_to_transfer.append(self.source_path)
            return files_to_transfer
        
        # 如果是目录，遍历所有文件
        try:
            for root, dirs, files in os.walk(self.source_path):
                for file in files:
                    file_path = os.path.join(root, file)
                    if self._should_transfer_file(file_path):
                        # 检查文件是否已完成传输
                        if file_path in transferred_files:
                            if transferred_files[file_path]['status'] == 'completed':
                                self.log_signal.emit(f"文件 {file_path} 已传输完成，跳过")
                            else:
                                # 继续传输部分传输的文件
                                files_to_transfer.append(file_path)
                        else:
                            # 新文件，添加到传输列表
                            files_to_transfer.append(file_path)
        except Exception as e:
            self.log_signal.emit(f"遍历目录时出错: {e}")
        
        return files_to_transfer
    
    def _should_transfer_file(self, file_path):
        """判断文件是否应该被传送"""
        try:
            # 安全获取文件名
            try:
                file_name = os.path.basename(file_path)
            except Exception as e:
                self.log_signal.emit(f"获取文件名出错: {e}，跳过文件 {file_path}")
                return True
            
            # 文件过滤
            if self.file_filter_str:
                try:
                    if self.file_filter_str.startswith('*'):
                        # 通配符匹配
                        import fnmatch
                        if not fnmatch.fnmatch(file_name, self.file_filter_str):
                            return False
                    else:
                        # 包含匹配
                        if self.file_filter_str.lower() not in file_name.lower():
                            return False
                except Exception as e:
                    # 文件过滤出错，记录日志并默认允许传送
                    self.log_signal.emit(f"文件过滤出错: {e}，跳过文件 {file_path} 的过滤")
            
            # 日期过滤（根据天数）
            if self.date_filter_days > 0:
                try:
                    file_mtime = datetime.fromtimestamp(os.path.getmtime(file_path))
                    days_diff = (datetime.now() - file_mtime).days
                    if days_diff > self.date_filter_days:
                        return False
                except Exception as e:
                    # 日期过滤出错，记录日志并默认允许传送
                    self.log_signal.emit(f"日期过滤出错: {e}，跳过文件 {file_path} 的过滤")
            
            # 日期范围过滤
            if self.start_date_str and self.end_date_str:
                try:
                    # 处理日期字符串，移除可能存在的时间部分
                    def parse_date(date_str):
                        # 移除可能存在的时间部分
                        if ' ' in date_str:
                            date_str = date_str.split(' ')[0]
                        # 也可以使用更灵活的解析方式
                        return datetime.strptime(date_str, "%Y-%m-%d")
                    
                    start_date = parse_date(self.start_date_str)
                    end_date = parse_date(self.end_date_str)
                    file_mtime = datetime.fromtimestamp(os.path.getmtime(file_path))
                    if not (start_date <= file_mtime <= end_date):
                        return False
                except Exception as e:
                    # 日期范围过滤出错，记录日志并默认允许传送
                    self.log_signal.emit(f"日期范围过滤出错: {e}，跳过文件 {file_path} 的过滤")
        except Exception as e:
            # 其他未预期的错误，记录日志并默认允许传送
            self.log_signal.emit(f"文件过滤判断出错: {e}，默认允许传送文件 {file_path}")
        
        # 默认允许传送
        return True
    
    def pause(self):
        """暂停任务"""
        self.is_paused = True
    
    def resume(self):
        """恢复任务"""
        self.is_paused = False
    
    def stop(self):
        """停止任务"""
        self.is_stopped = True
    
    def _transfer_file_chunked(self, file_path, dest_file_path):
        """分块传输文件，支持断点续传"""
        try:
            # 确保os模块可用
            import os
            import sqlite3
            
            # 检查是否为FTP路径
            is_ftp = dest_file_path.lower().startswith('ftp:') or dest_file_path.lower().startswith('ftps:')
            
            # 获取数据库连接
            conn = sqlite3.connect(db_name)
            cursor = conn.cursor()
            
            # 获取源文件大小
            source_stat = os.stat(file_path)
            total_bytes = source_stat.st_size
            
            # 检查目标文件是否存在（仅本地路径需要）
            bytes_transferred = 0
            if not is_ftp and os.path.exists(dest_file_path):
                # 目标文件已存在，检查是否已完成传输
                dest_stat = os.stat(dest_file_path)
                bytes_transferred = dest_stat.st_size
                
                # 如果目标文件大小等于源文件大小，直接返回成功
                if bytes_transferred == total_bytes:
                    # 更新传输进度记录
                    cursor.execute('''UPDATE transfer_progress SET 
                                        bytes_transferred = ?, 
                                        total_bytes = ?, 
                                        status = 'completed',
                                        timestamp = ? 
                                      WHERE task_id = ? AND file_path = ?''',
                                      (bytes_transferred, total_bytes, 
                                       datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                       self.task_id, file_path))
                    conn.commit()
                    conn.close()
                    return True, "文件已传输完成，跳过"
                # 如果目标文件大小大于源文件大小，删除目标文件重新传输
                elif bytes_transferred > total_bytes:
                    os.remove(dest_file_path)
                    bytes_transferred = 0
            elif is_ftp:
                # FTP路径，跳过本地文件存在性检查
                bytes_transferred = 0
            
            # 创建或更新传输进度记录
            cursor.execute('''SELECT id FROM transfer_progress 
                              WHERE task_id = ? AND file_path = ?''',
                          (self.task_id, file_path))
            progress_id = cursor.fetchone()
            
            if progress_id:
                # 更新传输进度记录
                cursor.execute('''UPDATE transfer_progress SET 
                                    dest_path = ?, 
                                    bytes_transferred = ?, 
                                    total_bytes = ?, 
                                    status = 'in_progress',
                                    timestamp = ? 
                                  WHERE id = ?''',
                                  (dest_file_path, bytes_transferred, total_bytes, 
                                   datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                   progress_id[0]))
            else:
                # 创建传输进度记录
                cursor.execute('''INSERT INTO transfer_progress 
                                  (task_id, file_path, dest_path, bytes_transferred, 
                                   total_bytes, status, timestamp) 
                                  VALUES (?, ?, ?, ?, ?, ?, ?)''',
                                (self.task_id, file_path, dest_file_path, bytes_transferred, 
                                 total_bytes, 'in_progress', 
                                 datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
            conn.commit()
            conn.close()
            
            # 分块传输文件
            buffer_size = 65536  # 64KB
            
            # 检查是否为FTP路径
            is_ftp = dest_file_path.lower().startswith('ftp:') or dest_file_path.lower().startswith('ftps:')
            if is_ftp:
                # 目前不支持FTP文件传输，返回友好错误信息
                return False, "当前版本不支持FTP文件传输，请使用本地路径"
                
            with open(file_path, 'rb') as src, open(dest_file_path, 'ab') as dst:
                # 定位到上次中断的位置
                src.seek(bytes_transferred)
                dst.seek(bytes_transferred)
                
                while bytes_transferred < total_bytes:
                    # 检查停止信号
                    if self.is_stopped:
                        # 保存当前进度
                        conn = sqlite3.connect(db_name)
                        cursor = conn.cursor()
                        cursor.execute('''UPDATE transfer_progress SET 
                                            bytes_transferred = ?, 
                                            status = 'paused',
                                            timestamp = ? 
                                          WHERE task_id = ? AND file_path = ?''',
                                        (bytes_transferred, 
                                         datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                         self.task_id, file_path))
                        conn.commit()
                        conn.close()
                        return False, "任务被停止，已保存进度"
                    
                    # 检查暂停信号
                    while self.is_paused and not self.is_stopped:
                        self.msleep(100)
                    
                    # 读取文件块
                    chunk = src.read(buffer_size)
                    if not chunk:
                        break
                    
                    # 写入文件块
                    dst.write(chunk)
                    bytes_transferred += len(chunk)
                    
                    # 每传输1MB更新一次进度记录
                    if bytes_transferred % (1024 * 1024) == 0:
                        conn = sqlite3.connect(db_name)
                        cursor = conn.cursor()
                        cursor.execute('''UPDATE transfer_progress SET 
                                            bytes_transferred = ?, 
                                            timestamp = ? 
                                          WHERE task_id = ? AND file_path = ?''',
                                        (bytes_transferred, 
                                         datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                         self.task_id, file_path))
                        conn.commit()
                        conn.close()
                    
                    # 发送进度更新
                    progress_text = f"{bytes_transferred}/{total_bytes}"
                    self.progress.emit(file_path, "progress", progress_text, str(self.task_id))
            
            # 传输完成，更新进度记录
            conn = sqlite3.connect(db_name)
            cursor = conn.cursor()
            cursor.execute('''UPDATE transfer_progress SET 
                                bytes_transferred = ?, 
                                total_bytes = ?, 
                                status = 'completed',
                                timestamp = ? 
                              WHERE task_id = ? AND file_path = ?''',
                            (bytes_transferred, total_bytes, 
                             datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                             self.task_id, file_path))
            conn.commit()
            conn.close()
            
            # 手动复制修改时间，保持文件的时间戳（仅本地路径需要）
            is_ftp = dest_file_path.lower().startswith('ftp:') or dest_file_path.lower().startswith('ftps:')
            if not is_ftp:
                source_stat = os.stat(file_path)
                os.utime(dest_file_path, (source_stat.st_atime, source_stat.st_mtime))
            
            return True, "传送成功"
        except Exception as e:
            # 保存当前进度
            try:
                import sqlite3
                conn = sqlite3.connect(db_name)
                cursor = conn.cursor()
                cursor.execute('''UPDATE transfer_progress SET 
                                    status = 'error',
                                    timestamp = ? 
                                  WHERE task_id = ? AND file_path = ?''',
                                (datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                 self.task_id, file_path))
                conn.commit()
                conn.close()
            except Exception as save_e:
                self.log_signal.emit(f"保存传输进度出错: {save_e}")
            
            return False, f"传送失败: {str(e)}"

class SchedulerBridge(QObject):
    """调度器桥接类，用于在不同线程间传递信号"""
    run_task_signal = pyqtSignal(int)

# --- 批量编辑对话框类 ---
class BatchEditDialog(QDialog):
    """批量编辑对话框类，用于批量编辑任务属性"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("批量编辑任务")
        self.resize(500, 400)
        self.setMinimumSize(400, 300)
        
        # 保存要修改的属性和值
        self.modified_properties = {}
        
        # 初始化UI
        self.init_ui()
    
    def init_ui(self):
        """初始化批量编辑对话框UI"""
        main_layout = QVBoxLayout(self)
        
        # 创建滚动区域，支持大量属性
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_widget = QWidget()
        scroll_layout = QVBoxLayout(scroll_widget)
        
        # 批量编辑选项
        self.properties = {
            'file_filter': {
                'name': '文件筛选',
                'widget': QLineEdit(),
                'enabled': False,
                'checkbox': QCheckBox("文件筛选")
            },
            'date_filter_days': {
                'name': '日期筛选(天)',
                'widget': QSpinBox(),
                'enabled': False,
                'checkbox': QCheckBox("日期筛选(天)")
            },
            'schedule_interval': {
                'name': '定时(分钟)',
                'widget': QSpinBox(),
                'enabled': False,
                'checkbox': QCheckBox("定时(分钟)")
            },
            'cron_expression': {
                'name': 'cron表达式',
                'widget': QLineEdit(),
                'enabled': False,
                'checkbox': QCheckBox("cron表达式")
            },
            'duplicate_handling': {
                'name': '重复文件处理',
                'widget': QComboBox(),
                'enabled': False,
                'checkbox': QCheckBox("重复文件处理")
            },
            'is_enabled': {
                'name': '启用/禁用',
                'widget': QComboBox(),
                'enabled': False,
                'checkbox': QCheckBox("启用/禁用")
            }
        }
        
        # 设置重复文件处理选项
        self.properties['duplicate_handling']['widget'].addItems(['跳过', '覆盖', '重命名'])
        self.properties['duplicate_handling']['widget'].setCurrentIndex(0)
        
        # 设置启用/禁用选项
        self.properties['is_enabled']['widget'].addItems(['启用', '禁用'])
        self.properties['is_enabled']['widget'].setCurrentIndex(0)
        
        # 设置日期筛选(天)的范围
        self.properties['date_filter_days']['widget'].setRange(-1, 3650)
        self.properties['date_filter_days']['widget'].setSpecialValueText("无限制")
        self.properties['date_filter_days']['widget'].setValue(-1)
        
        # 设置定时(分钟)的范围
        self.properties['schedule_interval']['widget'].setRange(-1, 1440)
        self.properties['schedule_interval']['widget'].setSpecialValueText("无限制")
        self.properties['schedule_interval']['widget'].setValue(-1)
        
        # 添加属性选项到布局
        for prop_key, prop_info in self.properties.items():
            # 创建水平布局
            h_layout = QHBoxLayout()
            
            # 添加复选框
            prop_info['checkbox'].toggled.connect(lambda checked, key=prop_key: self.toggle_property(key, checked))
            h_layout.addWidget(prop_info['checkbox'])
            
            # 添加属性名称
            h_layout.addWidget(QLabel(f"{prop_info['name']}:"))
            
            # 添加属性控件
            prop_info['widget'].setEnabled(False)
            h_layout.addWidget(prop_info['widget'])
            
            # 添加到滚动布局
            scroll_layout.addLayout(h_layout)
        
        # 设置滚动区域
        scroll_area.setWidget(scroll_widget)
        main_layout.addWidget(scroll_area)
        
        # 添加按钮
        button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        main_layout.addWidget(button_box)
    
    def toggle_property(self, prop_key, checked):
        """切换属性的启用状态"""
        self.properties[prop_key]['enabled'] = checked
        self.properties[prop_key]['widget'].setEnabled(checked)
    
    def accept(self):
        """验证并接受批量编辑"""
        # 收集要修改的属性
        self.modified_properties = {}
        
        for prop_key, prop_info in self.properties.items():
            if prop_info['enabled']:
                widget = prop_info['widget']
                if isinstance(widget, QLineEdit):
                    self.modified_properties[prop_key] = widget.text()
                elif isinstance(widget, QSpinBox):
                    self.modified_properties[prop_key] = widget.value()
                elif isinstance(widget, QComboBox):
                    current_text = widget.currentText()
                    # 特殊处理重复文件处理和启用/禁用
                    if prop_key == 'duplicate_handling':
                        # 中文到英文的映射
                        duplicate_map = {
                            '跳过': 'skip',
                            '覆盖': 'overwrite',
                            '重命名': 'rename'
                        }
                        self.modified_properties[prop_key] = duplicate_map.get(current_text, 'skip')
                    elif prop_key == 'is_enabled':
                        self.modified_properties[prop_key] = 1 if current_text == '启用' else 0
                    else:
                        self.modified_properties[prop_key] = current_text
        
        # 如果没有选择任何属性，提示用户
        if not self.modified_properties:
            QMessageBox.warning(self, "警告", "请至少选择一个要修改的属性。")
            return
        
        # 调用父类的accept方法
        super().accept()
    
    def get_modified_properties(self):
        """获取要修改的属性和值"""
        return self.modified_properties

# --- 任务对话框类 ---
class TaskDialog(QDialog):
    """任务对话框类，用于创建和编辑任务"""
    def __init__(self, parent=None, task_data=None):
        super().__init__(parent)
        self.parent = parent
        self.task_data = task_data or {}
        self.setWindowTitle("编辑任务" if task_data else "添加任务")
        # 移除固定大小，允许窗口大小调节
        self.resize(600, 500)
        # 设置最小大小
        self.setMinimumSize(500, 400)
        
        # 创建表单布局
        self.form_layout = QFormLayout()
        
        # 创建控件
        self.task_name_edit = QLineEdit(self.task_data.get('task_name', ''))
        
        self.source_path_edit = QLineEdit(self.task_data.get('source_path', ''))
        self.source_browse_btn = QPushButton("浏览")
        self.source_browse_btn.clicked.connect(self.browse_source_path)
        
        self.dest_path_edit = QLineEdit(self.task_data.get('destination_path', ''))
        self.dest_browse_btn = QPushButton("浏览")
        self.dest_browse_btn.clicked.connect(self.browse_dest_path)
        
        self.file_filter_edit = QLineEdit(self.task_data.get('file_filter', ''))
        
        self.date_filter_days_spin = QSpinBox()
        self.date_filter_days_spin.setMinimum(-1)
        self.date_filter_days_spin.setValue(self.task_data.get('date_filter_days', -1))
        
        # 使用日期选择器控件，提供更好的用户体验和输入验证
        self.start_date_edit = QDateEdit()
        self.start_date_edit.setCalendarPopup(True)
        self.start_date_edit.setDisplayFormat("yyyy-MM-dd")
        # 设置默认值为今天
        self.start_date_edit.setDate(QDate.currentDate())
        
        self.end_date_edit = QDateEdit()
        self.end_date_edit.setCalendarPopup(True)
        self.end_date_edit.setDisplayFormat("yyyy-MM-dd")
        # 设置默认值为今天
        self.end_date_edit.setDate(QDate.currentDate())
        
        # 如果有任务数据，设置为任务数据中的日期
        if self.task_data:
            if self.task_data.get('start_date'):
                try:
                    # 处理可能包含时间的日期字符串
                    date_str = self.task_data.get('start_date')
                    if ' ' in date_str:
                        date_str = date_str.split(' ')[0]
                    qdate = QDate.fromString(date_str, "yyyy-MM-dd")
                    if qdate.isValid():
                        self.start_date_edit.setDate(qdate)
                except Exception:
                    pass
            
            if self.task_data.get('end_date'):
                try:
                    # 处理可能包含时间的日期字符串
                    date_str = self.task_data.get('end_date')
                    if ' ' in date_str:
                        date_str = date_str.split(' ')[0]
                    qdate = QDate.fromString(date_str, "yyyy-MM-dd")
                    if qdate.isValid():
                        self.end_date_edit.setDate(qdate)
                except Exception:
                    pass
        
        # 定时任务设置
        # 定时类型选择
        self.schedule_type_combo = QComboBox()
        self.schedule_type_combo.addItems(['不定时', '按分钟', '按小时', '按天', '按周', '按cron表达式'])
        
        # 间隔设置（分钟）
        self.schedule_interval_spin = QSpinBox()
        self.schedule_interval_spin.setMinimum(-1)
        self.schedule_interval_spin.setValue(self.task_data.get('schedule_interval', -1))
        
        # 高级定时设置组
        self.advanced_schedule_group = QGroupBox("高级定时设置")
        advanced_schedule_layout = QVBoxLayout(self.advanced_schedule_group)
        
        # 按小时设置
        self.hour_layout = QHBoxLayout()
        self.hour_layout.addWidget(QLabel("每天几点执行:"))
        self.hour_spin = QSpinBox()
        self.hour_spin.setRange(0, 23)
        self.hour_spin.setValue(14)  # 默认14点
        self.hour_layout.addWidget(self.hour_spin)
        self.minute_spin = QSpinBox()
        self.minute_spin.setRange(0, 59)
        self.minute_spin.setValue(19)  # 默认19分
        self.hour_layout.addWidget(QLabel(":"))
        self.hour_layout.addWidget(self.minute_spin)
        advanced_schedule_layout.addLayout(self.hour_layout)
        
        # 按周设置
        self.week_layout = QHBoxLayout()
        self.week_layout.addWidget(QLabel("每周几执行:"))
        self.week_combo = QComboBox()
        self.week_combo.addItems(['周一', '周二', '周三', '周四', '周五', '周六', '周日'])
        self.week_layout.addWidget(self.week_combo)
        self.week_hour_spin = QSpinBox()
        self.week_hour_spin.setRange(0, 23)
        self.week_hour_spin.setValue(14)
        self.week_layout.addWidget(QLabel("几点:"))
        self.week_layout.addWidget(self.week_hour_spin)
        self.week_minute_spin = QSpinBox()
        self.week_minute_spin.setRange(0, 59)
        self.week_minute_spin.setValue(19)
        self.week_layout.addWidget(QLabel(":"))
        self.week_layout.addWidget(self.week_minute_spin)
        advanced_schedule_layout.addLayout(self.week_layout)
        
        # Cron表达式输入（高级用户）
        self.cron_layout = QHBoxLayout()
        self.cron_layout.addWidget(QLabel("Cron表达式:"))
        self.cron_expression_edit = QLineEdit(self.task_data.get('cron_expression', ''))
        self.cron_layout.addWidget(self.cron_expression_edit)
        advanced_schedule_layout.addLayout(self.cron_layout)
        
        # 重复处理方式：中文显示，英文保存
        self.repeat_handling_combo = QComboBox()
        # 中文选项
        self.repeat_handling_combo.addItems(['日期大小一致跳过', '日期大小不一致覆盖', '文件内容一致跳过，不一致覆盖'])
        # 英文到中文的映射
        repeat_handling_map = {
            'skip_by_size_date': '日期大小一致跳过',
            'overwrite_by_size_date': '日期大小不一致覆盖',
            'skip_by_content': '文件内容一致跳过，不一致覆盖'
        }
        # 设置当前选择
        current_value = self.task_data.get('repeat_handling', 'skip_by_size_date')
        self.repeat_handling_combo.setCurrentText(repeat_handling_map.get(current_value, '日期大小一致跳过'))
        # 保存映射关系
        self.repeat_handling_map = repeat_handling_map
        # 反向映射：中文到英文
        self.repeat_handling_reverse_map = {v: k for k, v in repeat_handling_map.items()}
        
        # 添加控件到布局
        self.form_layout.addRow("任务名称:", self.task_name_edit)
        
        source_layout = QHBoxLayout()
        source_layout.addWidget(self.source_path_edit)
        source_layout.addWidget(self.source_browse_btn)
        self.form_layout.addRow("源路径:", source_layout)
        
        dest_layout = QHBoxLayout()
        dest_layout.addWidget(self.dest_path_edit)
        dest_layout.addWidget(self.dest_browse_btn)
        self.form_layout.addRow("目标路径:", dest_layout)
        
        self.form_layout.addRow("文件过滤:", self.file_filter_edit)
        self.form_layout.addRow("日期过滤天数:", self.date_filter_days_spin)
        self.form_layout.addRow("开始日期:", self.start_date_edit)
        self.form_layout.addRow("结束日期:", self.end_date_edit)
        
        # 添加定时类型选择
        self.form_layout.addRow("定时类型:", self.schedule_type_combo)
        
        # 添加间隔设置
        self.interval_layout = QHBoxLayout()
        self.interval_layout.addWidget(QLabel("执行间隔(分钟):"))
        self.interval_layout.addWidget(self.schedule_interval_spin)
        self.form_layout.addRow(self.interval_layout)
        
        # 添加高级定时设置组
        self.form_layout.addRow(self.advanced_schedule_group)
        
        # 添加重复处理方式
        self.form_layout.addRow("重复处理:", self.repeat_handling_combo)
        
        # 添加按钮
        button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        
        # 主布局
        main_layout = QVBoxLayout()
        main_layout.addLayout(self.form_layout)
        main_layout.addWidget(button_box)
        
        self.setLayout(main_layout)
        
        # 连接信号
        self.schedule_type_combo.currentIndexChanged.connect(self._update_schedule_visibility)
        
        # 初始化可见性
        self._update_schedule_visibility()
        
        # 根据现有数据设置定时类型
        self._init_schedule_type()
    
    def _init_schedule_type(self):
        """根据现有数据设置定时类型"""
        # 检查是否有cron表达式
        cron_expr = self.task_data.get('cron_expression', '')
        interval = self.task_data.get('schedule_interval', -1)
        
        if cron_expr:
            self.schedule_type_combo.setCurrentText('按cron表达式')
            self.cron_expression_edit.setText(cron_expr)
        elif interval > 0:
            self.schedule_type_combo.setCurrentText('按分钟')
        else:
            self.schedule_type_combo.setCurrentText('不定时')
    
    def _add_daily_time_slot(self, parent_layout):
        """添加一个每天执行的时段"""
        time_slot_layout = QHBoxLayout()
        time_slot_layout.addWidget(QLabel("时间:"))
        
        hour_spin = QSpinBox()
        hour_spin.setRange(0, 23)
        hour_spin.setValue(14)  # 默认14点
        time_slot_layout.addWidget(hour_spin)
        
        time_slot_layout.addWidget(QLabel(":"))
        
        minute_spin = QSpinBox()
        minute_spin.setRange(0, 59)
        minute_spin.setValue(19)  # 默认19分
        time_slot_layout.addWidget(minute_spin)
        
        parent_layout.addLayout(time_slot_layout)
        
        # 保存到列表中
        self.daily_time_list.append((hour_spin, minute_spin))
    
    def _remove_daily_time_slot(self, parent_layout):
        """删除最后一个每天执行的时段"""
        if len(self.daily_time_list) > 1:  # 至少保留一个
            # 从列表中移除最后一个
            hour_spin, minute_spin = self.daily_time_list.pop()
            
            # 从布局中移除控件
            hour_spin.deleteLater()
            minute_spin.deleteLater()
    
    def _add_weekly_time_slot(self, parent_layout):
        """添加一个每周执行的时段"""
        time_slot_layout = QHBoxLayout()
        
        # 星期选择
        week_combo = QComboBox()
        week_combo.addItems(['周一', '周二', '周三', '周四', '周五', '周六', '周日'])
        time_slot_layout.addWidget(week_combo)
        
        time_slot_layout.addWidget(QLabel("时间:"))
        
        hour_spin = QSpinBox()
        hour_spin.setRange(0, 23)
        hour_spin.setValue(14)  # 默认14点
        time_slot_layout.addWidget(hour_spin)
        
        time_slot_layout.addWidget(QLabel(":"))
        
        minute_spin = QSpinBox()
        minute_spin.setRange(0, 59)
        minute_spin.setValue(19)  # 默认19分
        time_slot_layout.addWidget(minute_spin)
        
        parent_layout.addLayout(time_slot_layout)
        
        # 保存到列表中
        self.weekly_time_list.append((week_combo, hour_spin, minute_spin))
    
    def _remove_weekly_time_slot(self, parent_layout):
        """删除最后一个每周执行的时段"""
        if len(self.weekly_time_list) > 1:  # 至少保留一个
            # 从列表中移除最后一个
            week_combo, hour_spin, minute_spin = self.weekly_time_list.pop()
            
            # 从布局中移除控件
            week_combo.deleteLater()
            hour_spin.deleteLater()
            minute_spin.deleteLater()
    
    def _update_schedule_visibility(self):
        """根据选择的定时类型显示/隐藏相应的控件"""
        schedule_type = self.schedule_type_combo.currentText()
        
        # 间隔设置可见性
        show_interval = schedule_type in ['按分钟', '按小时']
        self.interval_layout.itemAt(0).widget().setVisible(show_interval)
        self.schedule_interval_spin.setVisible(show_interval)
        
        # 高级定时设置组可见性
        show_advanced = schedule_type in ['按天', '按周', '按cron表达式']
        self.advanced_schedule_group.setVisible(show_advanced)
        
        # 高级定时设置内部控件可见性
        if hasattr(self, 'daily_schedule_group'):
            self.daily_schedule_group.setVisible(schedule_type == '按天')
        if hasattr(self, 'weekly_schedule_group'):
            self.weekly_schedule_group.setVisible(schedule_type == '按周')
        
        # 按天设置
        if hasattr(self, 'hour_layout'):
            show_daily = schedule_type == '按天'
            for i in range(self.hour_layout.count()):
                widget = self.hour_layout.itemAt(i).widget()
                if widget:
                    widget.setVisible(show_daily)
        
        # 按周设置
        if hasattr(self, 'week_layout'):
            show_weekly = schedule_type == '按周'
            for i in range(self.week_layout.count()):
                widget = self.week_layout.itemAt(i).widget()
                if widget:
                    widget.setVisible(show_weekly)
        
        # Cron表达式设置
        if hasattr(self, 'cron_layout'):
            show_cron = schedule_type == '按cron表达式'
            for i in range(self.cron_layout.count()):
                widget = self.cron_layout.itemAt(i).widget()
                if widget:
                    widget.setVisible(show_cron)
    
    def browse_source_path(self):
        """浏览源路径"""
        path = QFileDialog.getExistingDirectory(self, "选择源目录")
        if path:
            self.source_path_edit.setText(path)
    
    def browse_dest_path(self):
        """浏览目标路径"""
        path = QFileDialog.getExistingDirectory(self, "选择目标目录")
        if path:
            self.dest_path_edit.setText(path)
    
    def accept(self):
        """表单验证并接受"""
        # 任务名称不能为空
        task_name = self.task_name_edit.text().strip()
        if not task_name:
            QMessageBox.warning(self, "验证失败", "任务名称不能为空")
            self.task_name_edit.setFocus()
            return
        
        # 源路径不能为空
        source_path = self.source_path_edit.text().strip()
        if not source_path:
            QMessageBox.warning(self, "验证失败", "源路径不能为空")
            self.source_path_edit.setFocus()
            return
        
        # 源路径必须存在
        if not os.path.exists(source_path):
            QMessageBox.warning(self, "验证失败", f"源路径 '{source_path}' 不存在")
            self.source_path_edit.setFocus()
            return
        
        # 目标路径不能为空
        dest_path = self.dest_path_edit.text().strip()
        if not dest_path:
            QMessageBox.warning(self, "验证失败", "目标路径不能为空")
            self.dest_path_edit.setFocus()
            return
        
        # 检查是否为FTP路径
        is_ftp = dest_path.lower().startswith('ftp:') or dest_path.lower().startswith('ftps:')
        if not is_ftp:
            # 本地路径验证：必须存在
            if not os.path.exists(dest_path):
                reply = QMessageBox.question(self, "目标路径不存在", 
                                            f"目标路径 '{dest_path}' 不存在，是否创建？",
                                            QMessageBox.Yes | QMessageBox.No)
                if reply == QMessageBox.Yes:
                    try:
                        os.makedirs(dest_path, exist_ok=True)
                    except Exception as e:
                        QMessageBox.warning(self, "创建失败", f"无法创建目标路径: {e}")
                        self.dest_path_edit.setFocus()
                        return
                else:
                    self.dest_path_edit.setFocus()
                    return
        
        # 开始日期不能晚于结束日期
        start_date = self.start_date_edit.date()
        end_date = self.end_date_edit.date()
        if start_date > end_date:
            QMessageBox.warning(self, "验证失败", "开始日期不能晚于结束日期")
            self.start_date_edit.setFocus()
            return
        
        # 调度间隔验证：如果是正数，必须大于0
        schedule_interval = self.schedule_interval_spin.value()
        if schedule_interval > 0:
            if schedule_interval < 1:
                QMessageBox.warning(self, "验证失败", "调度间隔必须大于0")
                self.schedule_interval_spin.setFocus()
                return
        
        # 日期过滤天数验证：如果是正数，必须大于0
        date_filter_days = self.date_filter_days_spin.value()
        if date_filter_days > 0:
            if date_filter_days < 1:
                QMessageBox.warning(self, "验证失败", "日期过滤天数必须大于0")
                self.date_filter_days_spin.setFocus()
                return
        
        # 所有验证通过，调用父类的accept方法
        super().accept()
    
    def get_task_data(self):
        """获取任务数据"""
        schedule_type = self.schedule_type_combo.currentText()
        schedule_interval = -1
        cron_expression = ''
        
        if schedule_type == '不定时':
            schedule_interval = -1
            cron_expression = ''
        elif schedule_type == '按分钟':
            schedule_interval = self.schedule_interval_spin.value()
            cron_expression = ''
        elif schedule_type == '按小时':
            # 按小时转换为分钟
            schedule_interval = self.schedule_interval_spin.value() * 60
            cron_expression = ''
        elif schedule_type == '按天':
            # 每天固定时间执行 - 支持多个时段
            minutes = []
            hours = []
            
            # 收集所有每天时段
            for hour_spin, minute_spin in getattr(self, 'daily_time_list', []):
                hour = hour_spin.value()
                minute = minute_spin.value()
                minutes.append(minute)
                hours.append(hour)
            
            # 如果有自定义时段，使用它们
            if minutes and hours:
                # 生成cron表达式，支持多个时段
                minute_str = ','.join(map(str, minutes))
                hour_str = ','.join(map(str, hours))
                cron_expression = f"{minute_str} {hour_str} * * *"
            else:
                # 兼容旧的单一时段设置
                hour = self.hour_spin.value()
                minute = self.minute_spin.value()
                cron_expression = f"{minute} {hour} * * *"
            schedule_interval = -1
        elif schedule_type == '按周':
            # 每周固定时间执行 - 支持多个时段
            cron_parts = []
            
            # 收集所有周时段
            for week_combo, hour_spin, minute_spin in getattr(self, 'weekly_time_list', []):
                week_day = week_combo.currentIndex() + 1  # 1=周一, 7=周日
                hour = hour_spin.value()
                minute = minute_spin.value()
                cron_parts.append(f"{minute} {hour} * * {week_day}")
            
            # 如果有自定义周时段，使用它们
            if cron_parts:
                # 生成多个cron表达式，用分号分隔
                cron_expression = ';'.join(cron_parts)
            else:
                # 兼容旧的单一设置
                week_day = self.week_combo.currentIndex() + 1  # 1=周一, 7=周日
                hour = self.week_hour_spin.value()
                minute = self.week_minute_spin.value()
                cron_expression = f"{minute} {hour} * * {week_day}"
            schedule_interval = -1
        elif schedule_type == '按cron表达式':
            cron_expression = self.cron_expression_edit.text()
            schedule_interval = -1
        
        return {
            'task_name': self.task_name_edit.text(),
            'source_path': self.source_path_edit.text(),
            'destination_path': self.dest_path_edit.text(),
            'file_filter': self.file_filter_edit.text(),
            'date_filter_days': self.date_filter_days_spin.value(),
            'start_date': self.start_date_edit.date().toString("yyyy-MM-dd"),
            'end_date': self.end_date_edit.date().toString("yyyy-MM-dd"),
            'schedule_interval': schedule_interval,
            'cron_expression': cron_expression,
            'is_enabled': 1,
            'repeat_handling': self.repeat_handling_reverse_map.get(self.repeat_handling_combo.currentText(), 'skip_by_size_date')
        }

# --- 帮助文档窗口类 ---
class HelpDocumentationWindow(QMainWindow):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("帮助文档")
        self.setGeometry(150, 150, 1000, 700)
        
        # 创建中心部件和布局
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        layout = QVBoxLayout(central_widget)
        
        # 创建标签页控件
        self.tab_widget = QTabWidget()
        layout.addWidget(self.tab_widget)
        
        # 添加各个帮助文档标签页
        self._add_installation_guide_tab()
        self._add_quick_start_guide_tab()
        self._add_user_manual_tab()
        self._add_deployment_guide_tab()
        
        # 创建工具栏
        self._create_toolbar()
    
    def _add_installation_guide_tab(self):
        """添加安装说明标签页"""
        try:
            with open("安装说明.md", "r", encoding="utf-8") as f:
                content = f.read()
            
            # 创建文本浏览器
            text_browser = QTextBrowser()
            text_browser.setMarkdown(content)
            text_browser.setOpenExternalLinks(True)
            
            # 添加到标签页
            tab = QWidget()
            tab_layout = QVBoxLayout(tab)
            tab_layout.addWidget(text_browser)
            self.tab_widget.addTab(tab, "安装说明")
        except FileNotFoundError:
            self._add_missing_file_tab("安装说明.md")
        except Exception as e:
            self._add_error_tab("安装说明", str(e))
    
    def _add_quick_start_guide_tab(self):
        """添加快速入门指南标签页"""
        try:
            with open("快速入门指南.md", "r", encoding="utf-8") as f:
                content = f.read()
            
            # 创建文本浏览器
            text_browser = QTextBrowser()
            text_browser.setMarkdown(content)
            text_browser.setOpenExternalLinks(True)
            
            # 添加到标签页
            tab = QWidget()
            tab_layout = QVBoxLayout(tab)
            tab_layout.addWidget(text_browser)
            self.tab_widget.addTab(tab, "快速入门指南")
        except FileNotFoundError:
            self._add_missing_file_tab("快速入门指南.md")
        except Exception as e:
            self._add_error_tab("快速入门指南", str(e))
    
    def _add_user_manual_tab(self):
        """添加用户操作手册标签页"""
        try:
            with open("用户操作手册.md", "r", encoding="utf-8") as f:
                content = f.read()
            
            # 创建文本浏览器
            text_browser = QTextBrowser()
            text_browser.setMarkdown(content)
            text_browser.setOpenExternalLinks(True)
            
            # 添加到标签页
            tab = QWidget()
            tab_layout = QVBoxLayout(tab)
            tab_layout.addWidget(text_browser)
            self.tab_widget.addTab(tab, "用户操作手册")
        except FileNotFoundError:
            self._add_missing_file_tab("用户操作手册.md")
        except Exception as e:
            self._add_error_tab("用户操作手册", str(e))
    
    def _add_deployment_guide_tab(self):
        """添加跨语言环境部署指南标签页"""
        try:
            with open("跨语言环境部署指南.md", "r", encoding="utf-8") as f:
                content = f.read()
            
            # 创建文本浏览器
            text_browser = QTextBrowser()
            text_browser.setMarkdown(content)
            text_browser.setOpenExternalLinks(True)
            
            # 添加到标签页
            tab = QWidget()
            tab_layout = QVBoxLayout(tab)
            tab_layout.addWidget(text_browser)
            self.tab_widget.addTab(tab, "跨语言环境部署指南")
        except FileNotFoundError:
            self._add_missing_file_tab("跨语言环境部署指南.md")
        except Exception as e:
            self._add_error_tab("跨语言环境部署指南", str(e))
    
    def _add_missing_file_tab(self, filename):
        """添加文件缺失标签页"""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        
        label = QLabel(f"<h2>文件未找到</h2><p>无法找到帮助文档文件: {filename}</p>")
        label.setAlignment(Qt.AlignCenter)
        layout.addWidget(label)
        
        self.tab_widget.addTab(tab, "文件缺失")
    
    def _add_error_tab(self, tab_name, error_message):
        """添加错误标签页"""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        
        label = QLabel(f"<h2>加载错误</h2><p>加载 {tab_name} 时发生错误:</p><p>{error_message}</p>")
        label.setAlignment(Qt.AlignCenter)
        label.setWordWrap(True)
        layout.addWidget(label)
        
        self.tab_widget.addTab(tab, "加载错误")
    
    def _create_toolbar(self):
        """创建工具栏"""
        toolbar = self.addToolBar("帮助工具栏")
        
        # 添加刷新动作
        refresh_action = QAction("刷新", self)
        refresh_action.setStatusTip("刷新当前帮助文档")
        refresh_action.triggered.connect(self._refresh_current_tab)
        toolbar.addAction(refresh_action)
        
        # 添加打印动作
        print_action = QAction("打印", self)
        print_action.setStatusTip("打印当前帮助文档")
        print_action.triggered.connect(self._print_current_document)
        toolbar.addAction(print_action)
    
    def _refresh_current_tab(self):
        """刷新当前标签页"""
        current_index = self.tab_widget.currentIndex()
        tab_text = self.tab_widget.tabText(current_index)
        
        # 根据标签页标题重新加载对应内容
        if tab_text == "安装说明":
            self._refresh_specific_tab(current_index, "安装说明.md", "安装说明")
        elif tab_text == "快速入门指南":
            self._refresh_specific_tab(current_index, "快速入门指南.md", "快速入门指南")
        elif tab_text == "用户操作手册":
            self._refresh_specific_tab(current_index, "用户操作手册.md", "用户操作手册")
        elif tab_text == "跨语言环境部署指南":
            self._refresh_specific_tab(current_index, "跨语言环境部署指南.md", "跨语言环境部署指南")
    
    def _refresh_specific_tab(self, tab_index, filename, tab_name):
        """刷新指定标签页"""
        try:
            with open(filename, "r", encoding="utf-8") as f:
                content = f.read()
            
            # 清除原有内容
            tab = self.tab_widget.widget(tab_index)
            # 清除布局中的所有控件
            while tab.layout().count():
                child = tab.layout().takeAt(0)
                if child.widget():
                    child.widget().deleteLater()
            
            # 创建新的文本浏览器
            text_browser = QTextBrowser()
            text_browser.setMarkdown(content)
            text_browser.setOpenExternalLinks(True)
            
            # 添加到标签页
            tab.layout().addWidget(text_browser)
        except FileNotFoundError:
            # 清除布局中的所有控件
            tab = self.tab_widget.widget(tab_index)
            while tab.layout().count():
                child = tab.layout().takeAt(0)
                if child.widget():
                    child.widget().deleteLater()
                    
            label = QLabel(f"<h2>文件未找到</h2><p>无法找到帮助文档文件: {filename}</p>")
            label.setAlignment(Qt.AlignCenter)
            tab.layout().addWidget(label)
        except Exception as e:
            # 清除布局中的所有控件
            tab = self.tab_widget.widget(tab_index)
            while tab.layout().count():
                child = tab.layout().takeAt(0)
                if child.widget():
                    child.widget().deleteLater()
                    
            label = QLabel(f"<h2>加载错误</h2><p>加载 {tab_name} 时发生错误:</p><p>{e}</p>")
            label.setAlignment(Qt.AlignCenter)
            label.setWordWrap(True)
            tab.layout().addWidget(label)
    
    def _print_current_document(self):
        """打印当前文档"""
        # 获取当前标签页的文本浏览器
        current_widget = self.tab_widget.currentWidget()
        if current_widget and current_widget.layout().count() > 0:
            # 获取文本浏览器控件
            text_browser = current_widget.layout().itemAt(0).widget()
            if isinstance(text_browser, QTextBrowser):
                # 创建打印对话框
                printer = QPrinter(QPrinter.HighResolution)
                print_dialog = QPrintDialog(printer, self)
                
                if print_dialog.exec_() == QPrintDialog.Accepted:
                    text_browser.print(printer)

# --- 主应用程序类 ---
class DataTransferApp(QMainWindow):
    def __init__(self):
        super().__init__()
        logger.debug("DataTransferApp.__init__ called.")
        self.setWindowTitle("数据传送软件 (支持多选、cron定时和权限管理)")
        self.setGeometry(100, 100, 1100, 750)  # 调整宽度以适应新增列

        self.conn = None
        self.current_user = None
        self.current_user_role = None  # 新增：存储当前用户角色
        self.current_config_file = None  # 新增：存储当前配置文件路径
        self.task_table = None  # 初始化task_table为None
        
        # 管理员自动切换权限相关变量
        self.admin_timeout_timer = None  # 计时器
        self.last_activity_time = datetime.now()  # 上次活动时间
        self.ADMIN_TIMEOUT = 60  # 管理员超时时间（秒）

        # 创建一个列表来跟踪所有正在运行的worker，防止被垃圾回收
        self.running_workers = []

        # 初始化 APScheduler
        logger.debug("setting up apscheduler...")
        self.scheduler_bridge = SchedulerBridge()
        self.scheduler_bridge.run_task_signal.connect(self.run_task_by_id)
        self.scheduler = BackgroundScheduler()
        self.scheduler.start()
        logger.debug("apscheduler started.")

        # 检查是否需要初始化管理员账户
        logger.debug("checking for admin account...")
        self.check_and_create_admin()
        logger.debug("admin check/create completed.")

        # 初始化UI
        logger.debug("initializing ui...")
        self.init_ui()
        logger.debug("ui initialized.")
        
        # 默认以普通用户身份启动，不强制登录
        logger.debug("starting as default user...")
        # 初始化UI，默认普通用户权限
        self.setup_task_tab()
        self.setup_log_tab()
        self.load_tasks()
        self.setup_schedulers()
        
        logger.debug("default user interface initialized.")
        
        # 检查是否需要在开机启动时最小化到后台
        self.check_autostart_minimize()
    
    def _get_db_connection(self):
        """获取数据库连接，如果连接已关闭则重新连接"""
        try:
            # 检查连接是否有效：尝试执行一个简单的查询
            if self.conn is None:
                self.conn = sqlite3.connect(db_name)
                self.log("建立数据库连接成功")
            else:
                # 尝试执行一个简单查询来验证连接是否有效
                try:
                    self.conn.execute("SELECT 1").fetchone()
                except (sqlite3.ProgrammingError, sqlite3.OperationalError, AttributeError):
                    # 连接已关闭或无效，重新连接
                    try:
                        self.conn.close()
                    except Exception:
                        pass
                    self.conn = sqlite3.connect(db_name)
                    self.log("重新建立数据库连接成功")
            return self.conn
        except Exception as e:
            self.log(f"获取数据库连接失败: {e}")
            # 尝试重新连接
            try:
                if self.conn:
                    try:
                        self.conn.close()
                    except Exception:
                        pass
                self.conn = sqlite3.connect(db_name)
                self.log("重新建立数据库连接成功")
                return self.conn
            except Exception as ex:
                self.log(f"重新连接数据库失败: {ex}")
                QMessageBox.critical(self, "数据库错误", f"无法连接到数据库: {ex}")
                return None

    def show_login_dialog(self):
        """显示登录对话框"""
        dialog = QDialog(self)
        dialog.setWindowTitle("登录")
        dialog.setModal(True)
        dialog.resize(300, 200)
        layout = QFormLayout(dialog)
        
        # 用户名输入
        user_edit = QLineEdit()
        layout.addRow("用户名:", user_edit)
        
        # 密码输入
        pass_edit = QLineEdit()
        pass_edit.setEchoMode(QLineEdit.Password)
        layout.addRow("密码:", pass_edit)
        
        # 登录按钮
        button_layout = QHBoxLayout()
        ok_btn = QPushButton("登录")
        cancel_btn = QPushButton("取消")
        
        button_layout.addWidget(ok_btn)
        button_layout.addWidget(cancel_btn)
        layout.addRow(button_layout)
        
        # 连接信号
        ok_btn.clicked.connect(dialog.accept)
        cancel_btn.clicked.connect(dialog.reject)
        
        # 执行对话框
        if dialog.exec_() == QDialog.Accepted:
            username = user_edit.text().strip()
            password = pass_edit.text()
            
            # 验证登录
            is_valid, role = self.authenticate(username, password)
            if is_valid:
                self.current_user = username
                self.current_user_role = role
                # 动态设置任务标签页内容
                self.setup_task_tab()
                # 动态设置日志标签页内容
                self.setup_log_tab()
                # 动态设置设置标签页内容，修复管理员权限显示问题
                self.setup_settings_tab()
                # 加载任务
                self.load_tasks()
                # 设置调度器
                self.setup_schedulers()
                
                # 启动管理员超时计时器（如果是管理员）
                if role == 'admin':
                    self.start_admin_timeout_timer()
                
                self.log(f"用户 '{username}' 登录成功。")
                return True
            else:
                QMessageBox.warning(self, "登录失败", "用户名或密码错误。")
                return False
        return False
    
    def auto_login_as_default_user(self):
        """自动以普通用户身份登录"""
        username = "user"  # 默认普通用户名
        password = ""      # 空密码
        
        # 尝试自动登录
        is_valid, role = self.authenticate(username, password)
        if is_valid:
            # 直接更新用户状态
            self.current_user = username
            self.current_user_role = role
            # 动态设置任务标签页内容
            self.setup_task_tab()
            # 动态设置日志标签页内容
            self.setup_log_tab()
            # 动态设置设置标签页内容，修复管理员权限显示问题
            self.setup_settings_tab()
            # 加载任务
            self.load_tasks()
            # 设置调度器
            self.setup_schedulers()
            self.log(f"系统自动以普通用户 '{username}' 登录。")
        else:
            # 自动登录失败，显示登录对话框
            self.log("自动登录失败，显示登录对话框。")
            self.show_login_dialog()
            
        # 设置定时器，每30秒检查一次未读反馈（仅对管理员）
        # self.feedback_timer = QTimer(self)
        # self.feedback_timer.timeout.connect(self.check_unread_feedback)  # 该方法不存在，已注释
        # self.feedback_timer.start(30000)  # 30秒检查一次
        
        # 设置定时器，每1秒检查一次任务状态并更新暂停/停止按钮状态
        # self.button_status_timer = QTimer(self)
        # self.button_status_timer.timeout.connect(self.update_pause_stop_buttons_state)  # 该方法不存在，已注释
        # self.button_status_timer.start(1000)  # 1秒检查一次
    
    def _perform_user_switch(self, username, role):
        """执行用户切换"""
        self.current_user = username
        self.current_user_role = role
        # 动态设置任务标签页内容
        self.setup_task_tab()
        # 动态设置日志标签页内容
        self.setup_log_tab()
        # 动态设置设置标签页内容，修复管理员权限显示问题
        self.setup_settings_tab()
        # 加载任务
        self.load_tasks()
        # 设置调度器
        self.setup_schedulers()
        
        # 启动管理员超时计时器（如果是管理员）
        if role == 'admin':
            self.start_admin_timeout_timer()
        else:
            self.stop_admin_timeout_timer()
    
    def login_action(self):
        """处理登录按钮点击"""
        username = self.username_edit.text().strip()
        password = self.password_edit.text()
        
        if not username:
            QMessageBox.warning(self, "输入错误", "用户名不能为空。")
            return
            
        is_valid, role = self.authenticate(username, password)
        if is_valid:
            self._perform_user_switch(username, role)
            self.log(f"用户 '{username}' ({role}) 登录成功。")
            # 更新UI显示
            self.current_user_label.setText(f"{username} ({role})")
            self.login_group.setVisible(False)
            self.logout_btn.setVisible(True)
            self.user_info_widget.setVisible(True)
            
            # 管理员登录时显示登出管理员按钮
            if role == 'admin':
                self.admin_logout_btn.setVisible(True)
        else:
            QMessageBox.warning(self, "登录失败", "用户名或密码错误。")
    
    def logout_action(self):
        """处理登出按钮点击"""
        if self.current_user:
            self.log(f"用户 '{self.current_user}' ({self.current_user_role}) 已登出。")
        # 清除用户会话
        self.current_user = None
        self.current_user_role = None
        # 停止管理员超时计时器
        self.stop_admin_timeout_timer()
        # 更新UI显示
        self.current_user_label.setText("未登录")
        self.login_group.setVisible(True)
        self.logout_btn.setVisible(False)
        self.admin_logout_btn.setVisible(False)
        self.user_info_widget.setVisible(False)
        # 清空密码输入框
        self.password_edit.clear()
        # 动态更新标签页内容，确保权限正确
        self.setup_task_tab()
        self.setup_log_tab()
        self.setup_settings_tab()
        # 重新加载任务，显示默认任务列表
        self.load_tasks()
        # 重新设置调度器
        self.setup_schedulers()
        self.setup_log_tab()
    
    def start_admin_timeout_timer(self):
        """启动管理员超时计时器"""
        # 停止现有计时器（如果存在）
        self.stop_admin_timeout_timer()
        
        # 创建新的计时器
        self.admin_timeout_timer = QTimer(self)
        # 每秒检查一次
        self.admin_timeout_timer.timeout.connect(self.check_admin_timeout)
        self.admin_timeout_timer.start(1000)
        
        # 初始化上次活动时间
        self.last_activity_time = datetime.now()
        
        logger.debug("管理员超时计时器已启动")
    
    def stop_admin_timeout_timer(self):
        """停止管理员超时计时器"""
        if self.admin_timeout_timer:
            self.admin_timeout_timer.stop()
            self.admin_timeout_timer.deleteLater()
            self.admin_timeout_timer = None
            logger.debug("管理员超时计时器已停止")
    
    def check_admin_timeout(self):
        """检查管理员是否超时"""
        if self.current_user_role != 'admin':
            # 如果当前用户不是管理员，停止计时器
            self.stop_admin_timeout_timer()
            return
        
        # 计算时间差
        time_diff = (datetime.now() - self.last_activity_time).total_seconds()
        
        if time_diff >= self.ADMIN_TIMEOUT:
            # 管理员超时，切换到普通用户
            logger.info(f"管理员 '{self.current_user}' 超时 {self.ADMIN_TIMEOUT} 秒，自动切换到普通用户")
            self.switch_to_normal_user()
    
    def switch_to_normal_user(self):
        """切换到普通用户"""
        # 保存当前管理员用户信息，以便日志记录
        admin_user = self.current_user
        
        # 切换到普通用户
        self.current_user = None
        self.current_user_role = None
        
        # 停止管理员超时计时器
        self.stop_admin_timeout_timer()
        
        # 更新UI显示
        self.current_user_label.setText("未登录")
        self.login_group.setVisible(True)
        self.logout_btn.setVisible(False)
        self.user_info_widget.setVisible(False)
        # 清空密码输入框
        self.password_edit.clear()
        # 动态更新标签页内容，确保权限正确
        self.setup_task_tab()
        self.setup_log_tab()
        self.setup_settings_tab()
        # 重新加载任务，显示默认任务列表
        self.load_tasks()
        # 重新设置调度器
        self.setup_schedulers()
        
        # 记录日志
        self.log(f"管理员 '{admin_user}' 超时，自动切换到普通用户")
    
    def update_last_activity_time(self):
        """更新上次活动时间"""
        self.last_activity_time = datetime.now()
        logger.debug(f"上次活动时间已更新: {self.last_activity_time}")
    
    def eventFilter(self, obj, event):
        """事件过滤器，用于检测用户活动"""
        # 检测鼠标和键盘事件
        if event.type() in [QEvent.MouseMove, QEvent.MouseButtonPress, QEvent.MouseButtonRelease, 
                           QEvent.KeyPress, QEvent.KeyRelease, QEvent.Wheel]:
            # 如果当前是管理员，更新上次活动时间
            if self.current_user_role == 'admin':
                self.update_last_activity_time()
        return super().eventFilter(obj, event)
    
    def change_password(self):
        """修改用户密码"""
        if not self.current_user:
            QMessageBox.warning(self, "权限不足", "请先登录。")
            return
            
        old_pass = self.old_pass_edit.text()
        new_pass = self.new_pass_edit.text()
        confirm_pass = self.confirm_pass_edit.text()

        if not old_pass or not new_pass or not confirm_pass:
            QMessageBox.warning(self, "输入错误", "所有密码字段都必须填写。")
            return

        if new_pass != confirm_pass:
            QMessageBox.warning(self, "输入错误", "新密码和确认密码不一致。")
            return

        is_valid, _ = self.authenticate(self.current_user, old_pass)
        if not is_valid:
            QMessageBox.critical(self, "错误", "旧密码不正确。")
            return

        try:
            conn = sqlite3.connect(db_name)
            hashed_new_pass = hashlib.sha256(new_pass.encode()).hexdigest()
            cursor = conn.cursor()
            cursor.execute("UPDATE users SET password_hash = ? WHERE username = ?",
                           (hashed_new_pass, self.current_user))
            conn.commit()
            QMessageBox.information(self, "成功", "密码修改成功。")
            self.old_pass_edit.clear()
            self.new_pass_edit.clear()
            self.confirm_pass_edit.clear()
        except Exception as e:
            logger.error(f"修改密码时出错: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"修改密码时出错: {e}")
    
    def log(self, message):
        """记录日志"""
        logger.info(message)
        # 将日志显示到日志文本编辑框
        if hasattr(self, 'log_text_edit'):
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            log_entry = f"[{timestamp}] {message}\n"
            self.log_text_edit.append(log_entry)
            # 自动滚动到底部
            self.log_text_edit.ensureCursorVisible()
    
    def check_and_create_admin(self):
        """检查是否存在管理员账户，如果没有则创建"""
        if self._has_admin_accounts():
            return
            
        logger.info("no admin user found, prompting to create one.")
        QMessageBox.information(self, "初始设置", "未检测到管理员账户，即将引导您创建初始管理员账户。")
        
        self._create_admin_account_dialog()
    
    def _has_admin_accounts(self):
        """检查是否存在管理员账户"""
        if not self.conn:
            self.conn = sqlite3.connect(db_name)
        cursor = self.conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'")
        count = cursor.fetchone()[0]
        return count > 0
    
    def _create_admin_account_dialog(self):
        """创建管理员账户对话框"""
        dialog = QDialog(self)
        dialog.setWindowTitle("创建初始管理员账户")
        dialog.setModal(True)
        dialog.resize(300, 200)
        layout = QFormLayout(dialog)
        
        user_edit, pass_edit, confirm_pass_edit = self._create_admin_form_controls()
        layout.addRow("用户名:", user_edit)
        layout.addRow("密码:", pass_edit)
        layout.addRow("确认密码:", confirm_pass_edit)
        
        button_layout = self._create_admin_dialog_buttons(dialog, user_edit, pass_edit, confirm_pass_edit)
        layout.addRow(button_layout)
        
        dialog.exec_()
    
    def _create_admin_form_controls(self):
        """创建管理员账户表单控件"""
        user_edit = QLineEdit()
        pass_edit = QLineEdit()
        pass_edit.setEchoMode(QLineEdit.Password)
        confirm_pass_edit = QLineEdit()
        confirm_pass_edit.setEchoMode(QLineEdit.Password)
        return user_edit, pass_edit, confirm_pass_edit
    
    def _create_admin_dialog_buttons(self, dialog, user_edit, pass_edit, confirm_pass_edit):
        """创建管理员对话框按钮"""
        button_layout = QHBoxLayout()
        ok_btn = QPushButton("创建")
        cancel_btn = QPushButton("取消")
        
        ok_btn.clicked.connect(lambda: self._handle_admin_creation(dialog, user_edit, pass_edit, confirm_pass_edit))
        cancel_btn.clicked.connect(dialog.reject)
        
        button_layout.addWidget(ok_btn)
        button_layout.addWidget(cancel_btn)
        return button_layout
    
    def _handle_admin_creation(self, dialog, user_edit, pass_edit, confirm_pass_edit):
        """处理管理员账户创建"""
        username = user_edit.text().strip()
        password = pass_edit.text()
        confirm_password = confirm_pass_edit.text()
        
        if not self._validate_admin_input(username, password, confirm_password, dialog):
            return
            
        try:
            self._create_admin_account(username, password)
            QMessageBox.information(dialog, "成功", "初始管理员账户创建成功。请使用此账户登录。")
            dialog.accept()
        except sqlite3.IntegrityError:
            QMessageBox.critical(dialog, "错误", "用户名已存在。")
        except Exception as e:
            QMessageBox.critical(dialog, "错误", f"创建账户时发生错误: {e}")
    
    def _validate_admin_input(self, username, password, confirm_password, dialog):
        """验证管理员账户输入"""
        if not username or not password:
            QMessageBox.warning(dialog, "输入错误", "用户名和密码不能为空。")
            return False
        if password != confirm_password:
            QMessageBox.warning(dialog, "输入错误", "两次输入的密码不一致。")
            return False
        return True
    
    def _create_admin_account(self, username, password):
        """创建管理员账户"""
        hashed_pw = hashlib.sha256(password.encode()).hexdigest()
        cursor = self.conn.cursor()
        cursor.execute("INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                       (username, hashed_pw, 'admin'))
        self.conn.commit()

    def authenticate(self, username, password):
        """验证用户凭据"""
        # 确保数据库连接已建立
        if not self.conn:
            self.conn = sqlite3.connect(db_name)
        cursor = self.conn.cursor()
        # 修改：查询时也获取 role 字段
        cursor.execute("SELECT password_hash, role FROM users WHERE username = ?", (username,))
        result = cursor.fetchone()
        if result:
            stored_hash, role = result
            provided_hash = hashlib.sha256(password.encode()).hexdigest()
            if stored_hash == provided_hash:
                return True, role  # 返回验证结果和角色
        return False, None

    def create_menu_bar(self):
        """创建菜单栏"""
        menubar = self.menuBar()
        
        # 帮助菜单
        help_menu = menubar.addMenu('帮助(&H)')
        
        # 帮助文档动作
        help_doc_action = QAction('帮助文档(&D)', self)
        help_doc_action.setShortcut('F2')
        help_doc_action.setStatusTip('查看帮助文档')
        help_doc_action.triggered.connect(self.show_help_documentation)
        help_menu.addAction(help_doc_action)
        
        # 关于动作
        about_action = QAction('关于(&A)', self)
        about_action.setShortcut('F1')
        about_action.setStatusTip('关于本软件')
        about_action.triggered.connect(self.show_about_dialog)
        help_menu.addAction(about_action)
    
    def show_about_dialog(self):
        """显示关于对话框"""
        about_text = """
        <h2>数据传送软件</h2>
        <p>版本: 1.0</p>
        <p>功能特点:</p>
        <ul>
            <li>支持多选任务管理</li>
            <li>支持Cron定时任务</li>
            <li>支持权限管理</li>
            <li>支持FTP和本地文件传输</li>
            <li>支持任务进度监控</li>
            <li>支持失败文件重新上传</li>
        </ul>
        <p><b>编写人:</b> TDG-TE:Shen.GM</p>
        <p><b>开发时间:</b> 2024年</p>
        <p>本软件基于PyQt5框架开发，用于自动化文件传输任务。</p>
        <p>如有问题或建议，请联系技术支持团队。</p>
        """
        QMessageBox.about(self, "关于数据传送软件", about_text)
    
    def show_help_documentation(self):
        """显示帮助文档"""
        try:
            # 创建帮助文档窗口
            self.help_window = HelpDocumentationWindow(self)
            self.help_window.show()
        except Exception as e:
            QMessageBox.critical(self, "错误", f"无法打开帮助文档: {e}")

    def init_ui(self):
        """初始化用户界面"""
        # 创建菜单栏
        self.create_menu_bar()
        
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        
        # 设置主布局的间距和边距
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)

        # 标签页
        self.tabs = QTabWidget()
        # 设置标签页的大小策略，确保它能够随窗口调整大小
        self.tabs.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        main_layout.addWidget(self.tabs)

        # 任务管理标签页 (占位符)
        self.task_tab_placeholder = QWidget()
        self.task_tab_layout = QVBoxLayout(self.task_tab_placeholder)
        self.task_tab_layout.addWidget(QLabel("请先登录以管理任务。"))
        self.tabs.addTab(self.task_tab_placeholder, "任务管理")

        # 日志标签页 (占位符)
        self.log_tab_placeholder = QWidget()
        self.log_tab_layout = QVBoxLayout(self.log_tab_placeholder)
        self.log_tab_layout.addWidget(QLabel("请先登录以查看日志。"))
        self.tabs.addTab(self.log_tab_placeholder, "传送日志")

        # 设置标签页
        self.settings_tab = QWidget()
        self.tabs.addTab(self.settings_tab, "设置")
        self.setup_settings_tab()
        
        # 添加事件过滤器以检测用户活动
        self.installEventFilter(self)

    def setup_task_tab(self):
        """动态设置任务管理标签页内容"""
        self._clear_task_tab_content()
        self._setup_config_file_display()  # 添加配置文件显示
        self._setup_task_table()
        self._setup_task_buttons()
    
    def setup_log_tab(self):
        """动态设置日志标签页内容"""
        self._clear_log_tab_content()
        self._setup_log_text_edit()
        self._setup_log_buttons()
    
    def _clear_log_tab_content(self):
        """清理日志标签页的旧内容"""
        while self.log_tab_layout.count():
            item = self.log_tab_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
            else:
                sub_layout = item.layout()
                if sub_layout:
                    self._clear_layout_content(sub_layout)
    
    def _setup_log_text_edit(self):
        """设置日志文本编辑框"""
        self.log_text_edit = QTextEdit()
        self.log_text_edit.setReadOnly(True)
        self.log_tab_layout.addWidget(self.log_text_edit)
    
    def _setup_log_buttons(self):
        """设置日志相关按钮"""
        # 检查是否为管理员
        is_admin = self.current_user_role == 'admin'
        
        clear_button = QPushButton("清空日志")
        clear_button.clicked.connect(self.clear_log)
        clear_button.setEnabled(is_admin)  # 只有管理员可以清空日志
        self.log_tab_layout.addWidget(clear_button)
    
    def clear_log(self):
        """清空日志"""
        if hasattr(self, 'log_text_edit'):
            self.log_text_edit.clear()
    
    def _setup_config_file_display(self):
        """设置配置文件显示"""
        # 创建水平布局用于显示配置文件信息
        config_layout = QHBoxLayout()
        # 设置布局的间距和边距，使行间距更协调
        config_layout.setSpacing(8)  # 控件之间的间距 slightly increased
        config_layout.setContentsMargins(0, 4, 0, 4)  # 增加上下边距，使行间距更协调
        
        # 添加标签
        config_label = QLabel("当前配置文件:")
        config_label.setStyleSheet("QLabel { font-weight: bold; font-size: 10pt; }")
        config_layout.addWidget(config_label)
        
        # 添加配置文件路径显示标签
        self.config_file_display = QLabel("无")
        self.config_file_display.setWordWrap(False)  # 不换行
        self.config_file_display.setTextInteractionFlags(Qt.TextSelectableByMouse)  # 可选择文本
        self.config_file_display.setStyleSheet("""
            QLabel { 
                color: #0066cc; 
                background-color: #e6f3ff; 
                padding: 4px 8px; 
                border-radius: 4px;
                font-family: Consolas, 'Courier New', monospace;
                font-size: 10pt;
            }
        """)
        # 设置最小宽度以确保有足够的空间显示路径
        self.config_file_display.setMinimumWidth(300)
        # 设置尺寸策略以允许水平扩展
        self.config_file_display.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        config_layout.addWidget(self.config_file_display)
        
        # 添加刷新按钮
        refresh_btn = QPushButton("刷新")
        refresh_btn.setToolTip("刷新配置文件显示")
        refresh_btn.clicked.connect(self._update_config_file_display)
        refresh_btn.setMaximumWidth(60)
        refresh_btn.setStyleSheet("""
            QPushButton {
                padding: 3px 6px;
                font-size: 9pt;
            }
        """)
        config_layout.addWidget(refresh_btn)
        
        # 添加水平伸展以将控件推到左侧
        config_layout.addStretch()
        
        # 创建容器并设置布局
        config_widget = QWidget()
        config_widget.setLayout(config_layout)
        # 优化容器的间距，使整体布局更协调
        config_widget.setStyleSheet("""
            QWidget { 
                margin: 2px 0px 5px 0px;  /* 上、右、下、左 */
                padding: 0px;
            }
        """)
        
        # 将配置文件显示添加到任务标签页布局
        self.task_tab_layout.addWidget(config_widget)
        
        # 更新显示
        self._update_config_file_display()
    
    def _update_config_file_display(self):
        """更新配置文件显示"""
        if hasattr(self, 'config_file_display'):
            if self.current_config_file:
                # 显示配置文件路径和名称
                self.config_file_display.setText(self.current_config_file)
            else:
                # 显示默认文本
                self.config_file_display.setText("无")
    
    def _clear_task_tab_content(self):
        """清理任务标签页的旧内容"""
        while self.task_tab_layout.count():
            item = self.task_tab_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
            else:
                sub_layout = item.layout()
                if sub_layout:
                    self._clear_layout_content(sub_layout)
    
    def _clear_layout_content(self, layout):
        """清理布局中的所有内容"""
        while layout.count():
            sub_item = layout.takeAt(0)
            sub_widget = sub_item.widget()
            if sub_widget:
                sub_widget.deleteLater()
    
    def _setup_task_table(self):
        """设置任务表格"""
        # 添加上传状态筛选控件
        self._setup_upload_status_filter()
        
        self.task_table = QTableWidget(0, 13)  # 13列：ID, 任务名称, 源路径, 进度, 目标路径, 文件筛选, 日期筛选(天), 开始时间, 结束时间, 定时(分钟), cron表达式, 状态, 重复文件处理
        
        # 设置表头
        headers = [
            "ID", "任务名称", "源路径", "进度", "目标路径", "文件筛选",
            "日期筛选(天)", "开始时间", "结束时间", "定时(分钟)", "cron表达式", "状态", "重复文件处理"
        ]
        self.task_table.setHorizontalHeaderLabels(headers)
        
        # 设置列宽
        column_widths = [
            50,   # ID列
            150,  # 任务名称列
            200,  # 源路径列
            150,  # 进度列
            200,  # 目标路径列
            100,  # 文件筛选列
            100,  # 日期筛选列
            120,  # 开始时间列
            120,  # 结束时间列
            80,   # 定时列
            120,  # cron表达式列
            60,   # 状态列
            100   # 重复文件处理列
        ]
        for column_index, width in enumerate(column_widths):
            self.task_table.setColumnWidth(column_index, width)
        
        # 设置表格行为
        # 设置水平表头的调整模式，允许用户手动调整列宽
        self.task_table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        # 对于特定列使用自动调整宽度
        self.task_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)  # ID列自动调整宽度
        self.task_table.horizontalHeader().setSectionResizeMode(11, QHeaderView.ResizeToContents)  # 状态列自动调整宽度
        # 设置表格的选择行为
        self.task_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.task_table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        # 启用自定义上下文菜单
        self.task_table.setContextMenuPolicy(Qt.CustomContextMenu)
        # self.task_table.customContextMenuRequested.connect(self._show_task_context_menu)  # 该方法不存在，已注释
        # 设置表格的大小策略，确保它能够随父容器调整大小
        self.task_table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        # 设置行高固定，不随内容自动调整
        self.task_table.verticalHeader().setDefaultSectionSize(30)  # 设置默认行高为30像素
        self.task_table.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)  # 固定行高
        
        # 设置表格选择样式
        self.task_table.setStyleSheet("""
            QTableWidget::item:selected {
                background-color: #90EE90;  /* 浅绿色 */
                color: #000000;
            }
            QTableWidget::item:selected:!active {
                background-color: #90EE90;  /* 浅绿色 */
                color: #000000;
            }
        """)
        
        self.task_tab_layout.addWidget(self.task_table)
    
    def _setup_upload_status_filter(self):
        """设置上传状态筛选控件"""
        filter_layout = QHBoxLayout()
        # 设置布局的间距和边距，使行间距更协调
        filter_layout.setSpacing(8)  # 控件之间的间距
        filter_layout.setContentsMargins(0, 4, 0, 4)  # 增加上下边距，使行间距更协调
        
        # 添加筛选标签
        filter_label = QLabel("上传状态筛选:")
        filter_label.setStyleSheet("QLabel { font-weight: bold; font-size: 10pt; }")
        filter_layout.addWidget(filter_label)
        
        # 添加上传状态下拉框
        self.upload_status_filter = QComboBox()
        self.upload_status_filter.addItem("全部状态", -1)
        self.upload_status_filter.addItem("未上传", 0)
        self.upload_status_filter.addItem("上传中", 1)
        self.upload_status_filter.addItem("上传完成", 2)
        self.upload_status_filter.addItem("上传失败", 3)
        self.upload_status_filter.currentIndexChanged.connect(self._filter_tasks_by_upload_status)
        self.upload_status_filter.setStyleSheet("""
            QComboBox {
                padding: 4px 8px;
                font-size: 10pt;
            }
        """)
        filter_layout.addWidget(self.upload_status_filter)
        
        # 添加水平伸展以将控件推到左侧
        filter_layout.addStretch()
        
        # 创建容器并设置布局
        filter_widget = QWidget()
        filter_widget.setLayout(filter_layout)
        # 优化容器的间距，使整体布局更协调
        filter_widget.setStyleSheet("""
            QWidget { 
                margin: 2px 0px 5px 0px;  /* 上、右、下、左 */
                padding: 0px;
            }
        """)
        
        # 将筛选控件添加到任务标签页布局
        self.task_tab_layout.addWidget(filter_widget)
    
    def _filter_tasks_by_upload_status(self):
        """根据上传状态筛选任务"""
        try:
            # 获取选中的状态
            status_index = self.upload_status_filter.currentIndex()
            status_value = self.upload_status_filter.itemData(status_index)
            
            # 遍历所有行，根据状态显示或隐藏
            for row in range(self.task_table.rowCount()):
                # 获取进度单元格
                progress_item = self.task_table.cellWidget(row, 3)
                progress_text = ""
                
                if isinstance(progress_item, QProgressBar):
                    # 如果是进度条，获取进度值
                    progress_value = progress_item.value()
                    if progress_value == 100:
                        progress_text = "完成"
                    else:
                        progress_text = "运行中"
                else:
                    # 如果是文本，获取文本内容
                    progress_item = self.task_table.item(row, 3)
                    if progress_item:
                        progress_text = progress_item.text()
                
                # 根据筛选条件决定是否显示该行
                if status_value == -1:  # 全部状态
                    self.task_table.showRow(row)
                elif status_value == 0 and not progress_text:  # 未上传
                    self.task_table.showRow(row)
                elif status_value == 1 and "运行中" in progress_text:  # 上传中
                    self.task_table.showRow(row)
                elif status_value == 2 and "完成" in progress_text:  # 上传完成
                    self.task_table.showRow(row)
                elif status_value == 3 and "失败" in progress_text:  # 上传失败
                    self.task_table.showRow(row)
                else:
                    self.task_table.hideRow(row)
        except Exception as e:
            self.log(f"筛选任务时出错: {e}")
    
    def _setup_task_buttons(self):
        """设置任务按钮"""
        # 创建按钮布局
        button_layout = QHBoxLayout()
        
        # 检查是否为管理员
        is_admin = self.current_user_role == 'admin'
        
        # 添加任务按钮
        add_btn = QPushButton("添加任务")
        add_btn.clicked.connect(self.add_task)
        add_btn.setEnabled(is_admin)  # 只有管理员可以添加任务
        button_layout.addWidget(add_btn)
        
        # 编辑任务按钮
        edit_btn = QPushButton("编辑任务")
        edit_btn.clicked.connect(self.edit_task)
        edit_btn.setEnabled(is_admin)  # 只有管理员可以编辑任务
        button_layout.addWidget(edit_btn)
        
        # 删除任务按钮
        delete_btn = QPushButton("删除任务")
        delete_btn.clicked.connect(self.delete_task)
        delete_btn.setEnabled(is_admin)  # 只有管理员可以删除任务
        button_layout.addWidget(delete_btn)
        
        # 立即运行按钮 - 普通用户也可以运行任务
        run_btn = QPushButton("立即运行")
        run_btn.clicked.connect(self.run_selected_tasks)
        button_layout.addWidget(run_btn)
        
        # 暂停任务按钮 - 普通用户也可以暂停任务
        pause_btn = QPushButton("暂停任务")
        pause_btn.clicked.connect(self.pause_selected_tasks)
        button_layout.addWidget(pause_btn)
        
        # 停止任务按钮 - 普通用户也可以停止任务
        stop_btn = QPushButton("停止任务")
        stop_btn.clicked.connect(self.stop_selected_tasks)
        button_layout.addWidget(stop_btn)
        
        # 启用/禁用任务按钮
        toggle_btn = QPushButton("启用/禁用")
        toggle_btn.clicked.connect(self.toggle_tasks)
        toggle_btn.setEnabled(is_admin)  # 只有管理员可以启用/禁用任务
        button_layout.addWidget(toggle_btn)
        
        # 复制任务按钮
        copy_btn = QPushButton("复制任务")
        copy_btn.clicked.connect(self.copy_task)
        copy_btn.setEnabled(is_admin)  # 只有管理员可以复制任务
        button_layout.addWidget(copy_btn)
        
        # 批量编辑按钮 - 只有管理员可以使用
        batch_edit_btn = QPushButton("批量编辑")
        batch_edit_btn.clicked.connect(self.batch_edit_tasks)
        batch_edit_btn.setEnabled(is_admin)  # 只有管理员可以使用批量编辑功能
        button_layout.addWidget(batch_edit_btn)
        
        # 重新上传失败文件按钮 - 普通用户也可以重新上传
        retry_btn = QPushButton("重新上传失败文件")
        retry_btn.clicked.connect(self.retry_failed_files)
        button_layout.addWidget(retry_btn)
        
        # 添加水平伸展以将按钮推到左侧
        button_layout.addStretch()
        
        # 将按钮布局添加到任务标签页布局
        self.task_tab_layout.addLayout(button_layout)
    
    def setup_settings_tab(self):
        """设置设置标签页"""
        # 检查设置标签页布局是否已存在
        if not hasattr(self, 'settings_tab_layout') or self.settings_tab_layout is None:
            self._setup_settings_tab_layout()
            self._setup_login_section()
            self._setup_user_info_section()
            self._setup_password_section()
            self._setup_config_management_section()
        else:
            # 布局已存在，只更新配置管理部分的权限
            # 移除旧的配置管理部分
            self._remove_config_management_section()
            # 重新创建配置管理部分，使用最新的权限
            self._setup_config_management_section()
        
    def _remove_config_management_section(self):
        """移除配置管理部分"""
        # 遍历布局中的所有控件
        for i in reversed(range(self.settings_tab_layout.count())):
            widget = self.settings_tab_layout.itemAt(i).widget()
            if widget and isinstance(widget, QGroupBox):
                title = widget.title()
                if title == "配置文件管理" or title == "FTP设置" or title == "其他设置":
                    # 移除并删除控件
                    self.settings_tab_layout.removeWidget(widget)
                    widget.deleteLater()
    
    def _setup_settings_tab_layout(self):
        """设置设置标签页的主布局"""
        self.settings_tab_layout = QVBoxLayout(self.settings_tab)
        self.settings_tab_layout.setAlignment(Qt.AlignTop)
    
    def _setup_login_section(self):
        """设置用户登录/登出区域"""
        self.login_group = QGroupBox("用户登录")
        self.login_layout = QFormLayout(self.login_group)
        
        self._create_login_controls()
        self._connect_login_signals()
        
        self.settings_tab_layout.addWidget(self.login_group)
    
    def _create_login_controls(self):
        """创建登录相关控件"""
        self.username_edit = QLineEdit()
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.Password)
        self.password_edit.returnPressed.connect(self.login_action)
        
        self.login_btn = QPushButton("登录")
        self.logout_btn = QPushButton("登出")
        self.logout_btn.setVisible(False)
        
        self.login_layout.addRow("用户名:", self.username_edit)
        self.login_layout.addRow("密码:", self.password_edit)
        self.login_layout.addRow(self.login_btn)
        self.login_layout.addRow(self.logout_btn)
    
    def _connect_login_signals(self):
        """连接登录相关信号"""
        self.login_btn.clicked.connect(self.login_action)
        self.logout_btn.clicked.connect(self.logout_action)
    
    def _setup_user_info_section(self):
        """设置当前用户信息显示区域"""
        self.user_info_layout = QHBoxLayout()
        self.user_info_layout.addWidget(QLabel("当前登录用户: "))
        self.current_user_label = QLabel("未登录")
        self.user_info_layout.addWidget(self.current_user_label)
        self.user_info_layout.addStretch()
        
        # 添加管理员登出按钮
        self.admin_logout_btn = QPushButton("登出管理员")
        self.admin_logout_btn.clicked.connect(self.logout_action)
        self.admin_logout_btn.setVisible(False)
        self.user_info_layout.addWidget(self.admin_logout_btn)
        
        self.user_info_widget = QWidget()
        self.user_info_widget.setLayout(self.user_info_layout)
        self.user_info_widget.setVisible(True)
        
        self.settings_tab_layout.addWidget(self.user_info_widget)
    
    def _setup_password_section(self):
        """设置密码修改相关区域"""
        self.password_group = QGroupBox("密码修改")
        self.password_layout = QFormLayout(self.password_group)
        
        self.old_pass_edit = QLineEdit()
        self.old_pass_edit.setEchoMode(QLineEdit.Password)
        self.new_pass_edit = QLineEdit()
        self.new_pass_edit.setEchoMode(QLineEdit.Password)
        self.confirm_pass_edit = QLineEdit()
        self.confirm_pass_edit.setEchoMode(QLineEdit.Password)
        
        self.password_layout.addRow("旧密码:", self.old_pass_edit)
        self.password_layout.addRow("新密码:", self.new_pass_edit)
        self.password_layout.addRow("确认新密码:", self.confirm_pass_edit)
        
        self.change_pass_btn = QPushButton("修改密码")
        self.change_pass_btn.clicked.connect(self.change_password)
        self.password_layout.addRow(self.change_pass_btn)
        
        self.password_group.setVisible(False)
        self.settings_tab_layout.addWidget(self.password_group)
    
    def _setup_config_management_section(self):
        """设置配置文件管理部分"""
        config_group = QGroupBox("配置文件管理")
        config_layout = QVBoxLayout(config_group)
        
        # 配置文件列表
        self.config_list = QListWidget()
        self.config_list.itemDoubleClicked.connect(self._load_selected_config)
        config_layout.addWidget(self.config_list)
        
        # 检查是否为管理员
        is_admin = self.current_user_role == 'admin'
        
        # 配置文件操作按钮
        config_btn_layout = QHBoxLayout()
        new_config_btn = QPushButton("新建配置")
        new_config_btn.clicked.connect(self._create_new_config)
        new_config_btn.setEnabled(is_admin)  # 只有管理员可以新建配置
        
        load_config_btn = QPushButton("加载配置")
        load_config_btn.clicked.connect(self._load_config)
        load_config_btn.setEnabled(True)  # 普通用户也可以加载配置
        
        save_config_btn = QPushButton("保存配置")
        save_config_btn.clicked.connect(self._save_config)
        save_config_btn.setEnabled(is_admin)  # 只有管理员可以保存配置
        
        delete_config_btn = QPushButton("删除配置")
        delete_config_btn.clicked.connect(self._delete_config)
        delete_config_btn.setEnabled(is_admin)  # 只有管理员可以删除配置
        
        config_btn_layout.addWidget(new_config_btn)
        config_btn_layout.addWidget(load_config_btn)
        config_btn_layout.addWidget(save_config_btn)
        config_btn_layout.addWidget(delete_config_btn)
        config_btn_layout.addStretch()
        
        config_layout.addLayout(config_btn_layout)
        self.settings_tab_layout.addWidget(config_group)
        
        # 添加FTP设置部分
        ftp_group = QGroupBox("FTP设置")
        ftp_layout = QFormLayout(ftp_group)
        
        self.ftp_server_edit = QLineEdit()
        self.ftp_port_edit = QSpinBox()
        self.ftp_port_edit.setRange(1, 65535)
        self.ftp_port_edit.setValue(21)
        self.ftp_username_edit = QLineEdit()
        self.ftp_password_edit = QLineEdit()
        self.ftp_password_edit.setEchoMode(QLineEdit.Password)
        
        # 检查是否为管理员，设置FTP控件的可用性
        is_admin = self.current_user_role == 'admin'
        self.ftp_server_edit.setEnabled(is_admin)
        self.ftp_port_edit.setEnabled(is_admin)
        self.ftp_username_edit.setEnabled(is_admin)
        self.ftp_password_edit.setEnabled(is_admin)
        
        ftp_layout.addRow("FTP服务器:", self.ftp_server_edit)
        ftp_layout.addRow("端口:", self.ftp_port_edit)
        ftp_layout.addRow("用户名:", self.ftp_username_edit)
        ftp_layout.addRow("密码:", self.ftp_password_edit)
        
        self.settings_tab_layout.addWidget(ftp_group)
        
        # 添加其他设置
        other_group = QGroupBox("其他设置")
        other_layout = QVBoxLayout(other_group)
        
        self.auto_login_checkbox = QCheckBox("自动登录")
        other_layout.addWidget(self.auto_login_checkbox)
        
        # 添加关闭软件需要密码选项
        self.require_password_close = QCheckBox("关闭软件时需要输入密码")
        other_layout.addWidget(self.require_password_close)
        
        # 添加开机自启选项
        self.autostart_enabled = QCheckBox("开机自动启动")
        other_layout.addWidget(self.autostart_enabled)
        
        # 添加开机自启时最小化选项
        self.autostart_minimize = QCheckBox("开机启动时最小化到后台")
        other_layout.addWidget(self.autostart_minimize)
        
        # 检查是否为管理员，普通用户不能编辑这些设置
        is_admin = self.current_user_role == 'admin'
        self.auto_login_checkbox.setEnabled(is_admin)
        self.require_password_close.setEnabled(is_admin)
        self.autostart_enabled.setEnabled(is_admin)
        self.autostart_minimize.setEnabled(is_admin)
        
        self.settings_tab_layout.addWidget(other_group)
        self.settings_tab_layout.addStretch()
        
        # 加载现有配置文件列表
        self._load_config_list()
        
        # 加载设置
        self._load_settings()
        
        # 连接信号
        self.require_password_close.stateChanged.connect(self._save_settings)
        self.autostart_enabled.stateChanged.connect(self._toggle_autostart)
        self.autostart_minimize.stateChanged.connect(self._save_settings)
    
    def _load_config_list(self):
        """加载配置文件列表"""
        self.config_list.clear()
        if not self.conn:
            self.conn = sqlite3.connect(db_name)
        cursor = self.conn.cursor()
        cursor.execute("SELECT id, file_path, last_used FROM config_files ORDER BY last_used DESC")
        configs = cursor.fetchall()
        for config in configs:
            item = QListWidgetItem(f"{config[1]} (最后使用: {config[2]})")
            item.setData(Qt.UserRole, config[0])  # 存储配置ID
            self.config_list.addItem(item)
    
    def _load_settings(self):
        """加载设置"""
        if not self.conn:
            self.conn = sqlite3.connect(db_name)
        cursor = self.conn.cursor()
        
        # 加载关闭密码设置
        cursor.execute("SELECT value FROM settings WHERE key = 'require_password_close'")
        result = cursor.fetchone()
        self.require_password_close.setChecked(bool(result and result[0] == '1'))
        
        # 加载开机自启设置
        cursor.execute("SELECT value FROM settings WHERE key = 'autostart_enabled'")
        result = cursor.fetchone()
        self.autostart_enabled.setChecked(bool(result and result[0] == '1'))
        
        # 加载开机自启时最小化设置
        cursor.execute("SELECT value FROM settings WHERE key = 'autostart_minimize'")
        result = cursor.fetchone()
        self.autostart_minimize.setChecked(bool(result and result[0] == '1'))
    
    def _save_settings(self, state):
        """保存设置"""
        if not self.conn:
            self.conn = sqlite3.connect(db_name)
        cursor = self.conn.cursor()
        
        # 保存关闭密码设置
        value = '1' if self.require_password_close.isChecked() else '0'
        cursor.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", 
                       ('require_password_close', value))
        
        # 保存开机自启时最小化设置
        value = '1' if self.autostart_minimize.isChecked() else '0'
        cursor.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", 
                       ('autostart_minimize', value))
        
        self.conn.commit()
    
    def check_autostart_minimize(self):
        """检查是否需要在开机启动时最小化到后台"""
        # 确保数据库连接已建立
        if not self.conn:
            self.conn = sqlite3.connect(db_name)
        cursor = self.conn.cursor()
        
        # 检查开机自启时最小化设置
        cursor.execute("SELECT value FROM settings WHERE key = 'autostart_minimize'")
        result = cursor.fetchone()
        autostart_minimize = bool(result and result[0] == '1')
        
        if autostart_minimize:
            # 最小化到后台
            logger.info("开机启动时最小化到后台，将窗口最小化")
            self.showMinimized()
        
    def _toggle_autostart(self, state):
        """切换开机自启状态"""
        if not self.conn:
            self.conn = sqlite3.connect(db_name)
        cursor = self.conn.cursor()
        
        is_enabled = state == Qt.Checked
        value = '1' if is_enabled else '0'
        cursor.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", 
                       ('autostart_enabled', value))
        self.conn.commit()
        
        # 根据状态添加或移除开机自启项
        if is_enabled:
            self._add_autostart_entry()
        else:
            self._remove_autostart_entry()
    
    def _create_new_config(self):
        """创建新配置"""
        # 检查是否为管理员
        is_admin = self.current_user_role == 'admin'
        if not is_admin:
            # 不是管理员，不执行创建操作，也不显示任何提示
            return
            
        file_path, filter = QFileDialog.getSaveFileName(self, "保存配置文件", "", "Excel文件 (*.xlsx *.xls);;CSV文件 (*.csv);;所有文件 (*.*)")
        if file_path:
            # 保存当前任务到配置文件
            self._save_tasks_to_file(file_path)
            # 更新数据库
            self._save_config_to_db(file_path)
            # 更新配置文件列表
            self._load_config_list()
            # 更新当前配置文件显示
            self.current_config_file = file_path
            self._update_config_file_display()
            QMessageBox.information(self, "成功", "配置文件已创建并保存。")
    
    def _load_config(self):
        """加载配置"""
        # 检查是否已登录
        if not self.current_user:
            # 未登录状态，不执行加载操作，也不显示任何提示
            return
            
        file_path, filter = QFileDialog.getOpenFileName(self, "加载配置文件", "", "Excel文件 (*.xlsx *.xls);;CSV文件 (*.csv);;所有文件 (*.*)")
        if file_path:
            try:
                # 从配置文件加载任务
                self._load_tasks_from_file(file_path)
                # 更新数据库
                self._save_config_to_db(file_path)
                # 更新当前配置文件显示
                self.current_config_file = file_path
                self._update_config_file_display()
                QMessageBox.information(self, "成功", "配置文件已加载。")
            except Exception as e:
                # 加载失败，显示错误信息
                QMessageBox.critical(self, "加载失败", f"无法加载配置文件: {str(e)}")
    
    def _save_config(self):
        """保存配置"""
        # 检查是否为管理员
        is_admin = self.current_user_role == 'admin'
        if not is_admin:
            # 不是管理员，不执行保存操作，也不显示任何提示
            return
            
        if not self.current_config_file:
            self._create_new_config()
        else:
            # 保存当前任务到配置文件
            self._save_tasks_to_file(self.current_config_file)
            # 更新数据库
            self._save_config_to_db(self.current_config_file)
            QMessageBox.information(self, "成功", "配置文件已保存。")
    
    def _delete_config(self):
        """删除配置"""
        # 检查是否为管理员
        is_admin = self.current_user_role == 'admin'
        if not is_admin:
            # 不是管理员，不执行删除操作，也不显示任何提示
            return
            
        selected_item = self.config_list.currentItem()
        if not selected_item:
            # 没有选择配置文件，不显示任何提示
            return
        
        config_id = selected_item.data(Qt.UserRole)
        reply = QMessageBox.question(self, "确认删除", "确定要删除选中的配置文件吗？", 
                                     QMessageBox.Yes | QMessageBox.No)
        if reply == QMessageBox.Yes:
            # 从数据库删除
            if not self.conn:
                self.conn = sqlite3.connect(db_name)
            cursor = self.conn.cursor()
            cursor.execute("DELETE FROM config_files WHERE id = ?", (config_id,))
            self.conn.commit()
            # 更新配置文件列表
            self._load_config_list()
            QMessageBox.information(self, "成功", "配置文件已删除。")
    
    def _load_selected_config(self, item):
        """加载选中的配置"""
        config_id = item.data(Qt.UserRole)
        if not self.conn:
            self.conn = sqlite3.connect(db_name)
        cursor = self.conn.cursor()
        cursor.execute("SELECT file_path FROM config_files WHERE id = ?", (config_id,))
        result = cursor.fetchone()
        if result:
            file_path = result[0]
            # 从配置文件加载任务
            self._load_tasks_from_file(file_path)
            # 更新当前配置文件显示
            self.current_config_file = file_path
            self._update_config_file_display()
            QMessageBox.information(self, "成功", "配置文件已加载。")
    
    def _save_config_to_db(self, file_path):
        """将配置文件信息保存到数据库"""
        if not self.conn:
            self.conn = sqlite3.connect(db_name)
        cursor = self.conn.cursor()
        # 检查配置文件是否已存在
        cursor.execute("SELECT id FROM config_files WHERE file_path = ?", (file_path,))
        result = cursor.fetchone()
        if result:
            # 更新现有记录
            cursor.execute("UPDATE config_files SET last_used = ? WHERE file_path = ?", 
                          (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), file_path))
        else:
            # 插入新记录
            cursor.execute("INSERT INTO config_files (file_path, last_used) VALUES (?, ?)", 
                          (file_path, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        self.conn.commit()
    
    def _save_tasks_to_file(self, file_path):
        """将任务保存到文件"""
        try:
            tasks = []
            # 检查task_table是否存在
            if not self.task_table:
                logger.error("task_table is None, cannot save tasks to file")
                QMessageBox.critical(self, "错误", "任务表格未初始化，无法保存配置文件。")
                return
                
            # 检查task_table是否有行
            if self.task_table.rowCount() == 0:
                logger.warning("No tasks to save, creating empty dataframe")
                # 创建空的数据框，包含所有必要的列
                df = pd.DataFrame(columns=[
                    'task_name', 'source_path', 'destination_path', 'file_filter',
                    'date_filter_days', 'start_date', 'end_date', 'schedule_interval',
                    'cron_expression', 'is_enabled', 'repeat_handling'
                ])
            else:
                # 收集任务数据
                for row in range(self.task_table.rowCount()):
                    try:
                        # 检查每一行的单元格是否存在
                        task_name_item = self.task_table.item(row, 1)
                        source_path_item = self.task_table.item(row, 2)
                        destination_path_item = self.task_table.item(row, 4)
                        file_filter_item = self.task_table.item(row, 5)
                        date_filter_item = self.task_table.item(row, 6)
                        start_date_item = self.task_table.item(row, 7)
                        end_date_item = self.task_table.item(row, 8)
                        schedule_interval_item = self.task_table.item(row, 9)
                        cron_expression_item = self.task_table.item(row, 10)
                        is_enabled_item = self.task_table.item(row, 11)
                        repeat_handling_item = self.task_table.item(row, 12)
                        
                        # 确保所有必要的单元格都存在
                        if not all([task_name_item, source_path_item, destination_path_item]):
                            logger.warning(f"Row {row} has missing required fields, skipping")
                            continue
                            
                        task = {
                            'task_name': task_name_item.text(),
                            'source_path': source_path_item.text(),
                            'destination_path': destination_path_item.text(),
                            'file_filter': file_filter_item.text() if file_filter_item else '',
                            'date_filter_days': int(date_filter_item.text()) if date_filter_item and date_filter_item.text().isdigit() else -1,
                            'start_date': start_date_item.text() if start_date_item else '',
                            'end_date': end_date_item.text() if end_date_item else '',
                            'schedule_interval': int(schedule_interval_item.text()) if schedule_interval_item and schedule_interval_item.text().isdigit() else 0,
                            'cron_expression': cron_expression_item.text() if cron_expression_item else '',
                            'is_enabled': 1 if is_enabled_item and is_enabled_item.text() == '启用' else 0,
                            'repeat_handling': repeat_handling_item.text() if repeat_handling_item else 'skip'
                        }
                        tasks.append(task)
                    except Exception as row_e:
                        logger.error(f"Error processing row {row}: {row_e}")
                        continue
                
                # 创建数据框
                df = pd.DataFrame(tasks)
            
            # 根据文件扩展名选择保存格式
            file_ext = os.path.splitext(file_path)[1].lower()
            logger.debug(f"Saving tasks to file: {file_path}, format: {file_ext}")
            
            try:
                if file_ext in ['.csv']:
                    df.to_csv(file_path, index=False, encoding='utf-8')
                else:  # 默认保存为Excel格式
                    df.to_excel(file_path, index=False)
                logger.info(f"Tasks saved successfully to {file_path}")
            except Exception as save_e:
                logger.error(f"Error saving file {file_path}: {save_e}")
                QMessageBox.critical(self, "错误", f"保存配置文件时出错: {save_e}")
                return
                
        except Exception as e:
            logger.error(f"Unexpected error in _save_tasks_to_file: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"保存配置文件时发生意外错误: {e}")
    
    def _load_tasks_from_file(self, file_path):
        """从文件加载任务"""
        try:
            # 根据文件扩展名选择读取方式
            file_ext = os.path.splitext(file_path)[1].lower()
            if file_ext in ['.csv']:
                # 从CSV文件读取
                df = pd.read_csv(file_path, encoding='utf-8')
            else:
                # 从Excel文件读取
                df = pd.read_excel(file_path)
            
            # 清空当前任务表
            self.task_table.setRowCount(0)
            
            # 清空数据库中的现有任务
            if not self.conn:
                self.conn = sqlite3.connect(db_name)
            cursor = self.conn.cursor()
            cursor.execute("DELETE FROM tasks")
            self.conn.commit()
            
            # 添加任务到表格和数据库
            for _, row in df.iterrows():
                # 准备任务数据，支持中文列名映射和NaN处理
                # 辅助函数：处理NaN值，转换为默认值
                def safe_int(value, default=0):
                    if pd.isna(value):
                        return default
                    try:
                        return int(value)
                    except (ValueError, TypeError):
                        return default
                
                def safe_str(value, default=''):
                    if pd.isna(value):
                        return default
                    return str(value)
                
                task_data = {
                    'task_name': safe_str(row.get('任务名称', row.get('task_name', ''))),
                    'source_path': safe_str(row.get('源路径', row.get('source_path', ''))),
                    'destination_path': safe_str(row.get('目标路径', row.get('destination_path', ''))),
                    'file_filter': safe_str(row.get('文件过滤器', row.get('file_filter', ''))),
                    'date_filter_days': safe_int(row.get('日期过滤天数', row.get('date_filter_days', '-1')), -1),
                    'start_date': safe_str(row.get('开始日期', row.get('start_date', ''))),
                    'end_date': safe_str(row.get('结束日期', row.get('end_date', ''))),
                    'schedule_interval': safe_int(row.get('定时间隔(分钟)', row.get('schedule_interval', '0'))),
                    'cron_expression': safe_str(row.get('Cron表达式', row.get('cron_expression', ''))),
                    'is_enabled': 1 if (safe_str(row.get('是否启用', row.get('is_enabled', '是'))) in ['是', '启用', '1', 'True', 'true']) else 0,
                    'repeat_handling': safe_str(row.get('重复处理', row.get('repeat_handling', 'skip')))
                }
                
                # 保存到数据库，使用数据库中实际存在的列名
                cursor.execute('''INSERT INTO tasks 
                    (name, source_path, destination_path, file_filter, date_filter, 
                    start_date_filter, end_date_filter, schedule_interval, cron_expression, is_enabled, duplicate_handling) 
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                    (task_data['task_name'], task_data['source_path'], task_data['destination_path'],
                    task_data['file_filter'], task_data['date_filter_days'], task_data['start_date'],
                    task_data['end_date'], task_data['schedule_interval'], task_data['cron_expression'],
                    task_data['is_enabled'], task_data['repeat_handling']))
                self.conn.commit()
                
                # 获取刚插入的任务ID
                task_id = cursor.lastrowid
                
                # 重复处理方式映射：英文到中文
                repeat_handling_map = {
                    'skip': '跳过',
                    'overwrite': '覆盖',
                    'rename': '重命名'
                }
                # 获取中文显示值
                repeat_handling_cn = repeat_handling_map.get(task_data['repeat_handling'], '跳过')
                
                # 添加到表格
                row_position = self.task_table.rowCount()
                self.task_table.insertRow(row_position)
                
                # 添加任务数据
                self.task_table.setItem(row_position, 0, QTableWidgetItem(str(task_id)))
                self.task_table.setItem(row_position, 1, QTableWidgetItem(task_data['task_name']))
                self.task_table.setItem(row_position, 2, QTableWidgetItem(task_data['source_path']))
                self.task_table.setItem(row_position, 3, QTableWidgetItem(""))  # 进度列留空
                self.task_table.setItem(row_position, 4, QTableWidgetItem(task_data['destination_path']))
                self.task_table.setItem(row_position, 5, QTableWidgetItem(task_data['file_filter']))
                self.task_table.setItem(row_position, 6, QTableWidgetItem(str(task_data['date_filter_days'])))
                self.task_table.setItem(row_position, 7, QTableWidgetItem(task_data['start_date']))
                self.task_table.setItem(row_position, 8, QTableWidgetItem(task_data['end_date']))
                self.task_table.setItem(row_position, 9, QTableWidgetItem(str(task_data['schedule_interval'])))
                self.task_table.setItem(row_position, 10, QTableWidgetItem(task_data['cron_expression']))
                self.task_table.setItem(row_position, 11, QTableWidgetItem("启用" if task_data['is_enabled'] else "禁用"))
                self.task_table.setItem(row_position, 12, QTableWidgetItem(repeat_handling_cn))
            
            # 重新设置调度器
            self.setup_schedulers()
        except Exception as e:
            logger.error(f"加载配置文件时出错: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"加载配置文件时出错: {e}")

    def add_task(self):
        """添加新任务"""
        dialog = TaskDialog(self)
        if dialog.exec_() == QDialog.Accepted:
            task_data = dialog.get_task_data()
            self.save_task(task_data)
    
    def edit_task(self):
        """编辑任务"""
        try:
            selected_rows = self.task_table.selectedItems()
            if not selected_rows:
                QMessageBox.warning(self, "警告", "请先选择要编辑的任务。")
                return
            
            # 获取第一个选中的行
            row = -1
            for item in selected_rows:
                try:
                    if item.column() == 0:  # 只处理ID列
                        row = item.row()
                        break
                except RuntimeError:
                    # 忽略已删除的item
                    continue
            
            if row == -1:
                QMessageBox.warning(self, "警告", "请先选择要编辑的任务。")
                return
            
            # 检查行是否有效
            if row >= self.task_table.rowCount():
                QMessageBox.warning(self, "警告", "选择的任务不存在。")
                return
            
            # 获取任务ID
            id_item = self.task_table.item(row, 0)
            if not id_item:
                QMessageBox.warning(self, "警告", "选择的任务不存在。")
                return
            task_id = int(id_item.text())
            
            # 获取当前任务数据，添加安全检查
            def get_item_text(row, col, default=''):
                item = self.task_table.item(row, col)
                return item.text() if item else default
            
            def get_item_int(row, col, default=0):
                item = self.task_table.item(row, col)
                return int(item.text()) if item and item.text().isdigit() else default
            
            task_data = {
                'id': task_id,
                'task_name': get_item_text(row, 1),
                'source_path': get_item_text(row, 2),
                'destination_path': get_item_text(row, 4),
                'file_filter': get_item_text(row, 5),
                'date_filter_days': get_item_int(row, 6, -1),
                'start_date': get_item_text(row, 7),
                'end_date': get_item_text(row, 8),
                'schedule_interval': get_item_int(row, 9, 0),
                'cron_expression': get_item_text(row, 10),
                'is_enabled': 1 if get_item_text(row, 11) == '启用' else 0,
                'repeat_handling': get_item_text(row, 12, 'skip')
            }
            
            dialog = TaskDialog(self, task_data)
            if dialog.exec_() == QDialog.Accepted:
                updated_task_data = dialog.get_task_data()
                updated_task_data['id'] = task_id
                self.update_task(updated_task_data)
        except Exception as e:
            QMessageBox.critical(self, "错误", f"编辑任务时出错: {e}")
    
    def delete_task(self):
        """删除任务"""
        try:
            selected_rows = self.task_table.selectedItems()
            if not selected_rows:
                QMessageBox.warning(self, "警告", "请先选择要删除的任务。")
                return
            
            # 获取第一个选中的行
            row = -1
            for item in selected_rows:
                try:
                    if item.column() == 0:  # 只处理ID列
                        row = item.row()
                        break
                except RuntimeError:
                    # 忽略已删除的item
                    continue
            
            if row == -1:
                QMessageBox.warning(self, "警告", "请先选择要删除的任务。")
                return
            
            # 检查行是否有效
            if row >= self.task_table.rowCount():
                QMessageBox.warning(self, "警告", "选择的任务不存在。")
                return
            
            # 获取任务ID
            id_item = self.task_table.item(row, 0)
            if not id_item:
                QMessageBox.warning(self, "警告", "选择的任务不存在。")
                return
            task_id = int(id_item.text())
            
            reply = QMessageBox.question(self, "确认删除", "确定要删除选中的任务吗？", 
                                         QMessageBox.Yes | QMessageBox.No)
            if reply == QMessageBox.Yes:
                self.delete_task_by_id(task_id)
        except Exception as e:
            QMessageBox.critical(self, "错误", f"删除任务时出错: {e}")
    
    def copy_task(self):
        """复制任务"""
        try:
            selected_rows = self.task_table.selectedItems()
            if not selected_rows:
                QMessageBox.warning(self, "警告", "请先选择要复制的任务。")
                return
            
            # 获取第一个选中的行
            row = -1
            for item in selected_rows:
                try:
                    if item.column() == 0:  # 只处理ID列
                        row = item.row()
                        break
                except RuntimeError:
                    # 忽略已删除的item
                    continue
            
            if row == -1:
                QMessageBox.warning(self, "警告", "请先选择要复制的任务。")
                return
            
            # 检查行是否有效
            if row >= self.task_table.rowCount():
                QMessageBox.warning(self, "警告", "选择的任务不存在。")
                return
            
            # 获取当前任务数据，添加安全检查
            def get_item_text(row, col, default=''):
                item = self.task_table.item(row, col)
                return item.text() if item else default
            
            def get_item_int(row, col, default=0):
                item = self.task_table.item(row, col)
                return int(item.text()) if item and item.text().isdigit() else default
            
            task_data = {
                'task_name': get_item_text(row, 1) + " (副本)",
                'source_path': get_item_text(row, 2),
                'destination_path': get_item_text(row, 4),
                'file_filter': get_item_text(row, 5),
                'date_filter_days': get_item_int(row, 6, -1),
                'start_date': get_item_text(row, 7),
                'end_date': get_item_text(row, 8),
                'schedule_interval': get_item_int(row, 9, 0),
                'cron_expression': get_item_text(row, 10),
                'is_enabled': 1 if get_item_text(row, 11) == '启用' else 0,
                'repeat_handling': get_item_text(row, 12, 'skip')
            }
            
            # 保存复制的任务
            self.save_task(task_data)
        except Exception as e:
            QMessageBox.critical(self, "错误", f"复制任务时出错: {e}")
    
    def save_task(self, task_data):
        """保存任务到数据库"""
        try:
            conn = self._get_db_connection()
            if conn is None:
                logger.error("无法获取数据库连接，跳过加载任务")
                return
            cursor = conn.cursor()
            
            cursor.execute('''INSERT INTO tasks 
                (name, source_path, destination_path, file_filter, date_filter, 
                start_date_filter, end_date_filter, schedule_interval, cron_expression, is_enabled, duplicate_handling) 
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                (task_data['task_name'], task_data['source_path'], task_data['destination_path'],
                task_data['file_filter'], task_data['date_filter_days'], task_data['start_date'],
                task_data['end_date'], task_data['schedule_interval'], task_data['cron_expression'],
                task_data['is_enabled'], task_data.get('repeat_handling', 'skip')))
            
            self.conn.commit()
            
            # 重新加载任务
            self.load_tasks()
            
            # 重新设置调度器
            self.setup_schedulers()
            
            self.log(f"任务 '{task_data['task_name']}' 已保存。")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"保存任务时出错: {e}")
    
    def update_task(self, task_data):
        """更新任务"""
        try:
            if not self.conn:
                self.conn = sqlite3.connect(db_name)
            cursor = self.conn.cursor()
            
            cursor.execute('''UPDATE tasks SET 
                name=?, source_path=?, destination_path=?, file_filter=?, date_filter=?, 
                start_date_filter=?, end_date_filter=?, schedule_interval=?, cron_expression=?, is_enabled=?, duplicate_handling=?
                WHERE id=?''',
                (task_data['task_name'], task_data['source_path'], task_data['destination_path'],
                task_data['file_filter'], task_data['date_filter_days'], task_data['start_date'],
                task_data['end_date'], task_data['schedule_interval'], task_data['cron_expression'],
                task_data['is_enabled'], task_data.get('repeat_handling', 'skip'), task_data['id']))
            
            self.conn.commit()
            
            # 重新加载任务
            self.load_tasks()
            
            # 重新设置调度器
            self.setup_schedulers()
            
            self.log(f"任务 '{task_data['task_name']}' 已更新。")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"更新任务时出错: {e}")
    
    def delete_task_by_id(self, task_id):
        """根据ID删除任务"""
        try:
            if not self.conn:
                self.conn = sqlite3.connect(db_name)
            cursor = self.conn.cursor()
            
            cursor.execute("DELETE FROM tasks WHERE id=?", (task_id,))
            self.conn.commit()
            
            # 重新加载任务
            self.load_tasks()
            
            # 重新设置调度器
            self.setup_schedulers()
            
            self.log(f"任务 ID {task_id} 已删除。")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"删除任务时出错: {e}")
    
    def load_tasks(self):
        """从数据库加载任务"""
        # 检查task_table是否已创建
        if not self.task_table:
            logger.debug("task_table not initialized, skipping load_tasks")
            return
            
        try:
            if not self.conn:
                self.conn = sqlite3.connect(db_name)
            cursor = self.conn.cursor()
            
            # 使用数据库中实际存在的列名查询任务
            cursor.execute('''SELECT id, name, source_path, destination_path, file_filter, 
                date_filter, start_date_filter, end_date_filter, schedule_interval, cron_expression, 
                is_enabled, duplicate_handling FROM tasks''')
            tasks = cursor.fetchall()
            
            # 清空表格
            self.task_table.setRowCount(0)
            
            # 重复处理方式映射：英文到中文
            repeat_handling_map = {
                'skip': '跳过',
                'overwrite': '覆盖',
                'rename': '重命名'
            }
            
            # 添加任务到表格
            for task in tasks:
                row_position = self.task_table.rowCount()
                self.task_table.insertRow(row_position)
                
                # 获取重复处理方式的中文显示
                repeat_handling = task[11] if task[11] else "skip"
                repeat_handling_cn = repeat_handling_map.get(repeat_handling, "跳过")
                
                # 添加任务数据，使用正确的索引
                self.task_table.setItem(row_position, 0, QTableWidgetItem(str(task[0])))  # id
                self.task_table.setItem(row_position, 1, QTableWidgetItem(task[1]))  # name
                self.task_table.setItem(row_position, 2, QTableWidgetItem(task[2]))  # source_path
                self.task_table.setItem(row_position, 3, QTableWidgetItem(""))  # 进度列留空
                self.task_table.setItem(row_position, 4, QTableWidgetItem(task[3]))  # destination_path
                self.task_table.setItem(row_position, 5, QTableWidgetItem(task[4] if task[4] else ""))  # file_filter
                self.task_table.setItem(row_position, 6, QTableWidgetItem(str(task[5]) if task[5] >= 0 else ""))  # date_filter
                self.task_table.setItem(row_position, 7, QTableWidgetItem(task[6] if task[6] else ""))  # start_date_filter
                self.task_table.setItem(row_position, 8, QTableWidgetItem(task[7] if task[7] else ""))  # end_date_filter
                self.task_table.setItem(row_position, 9, QTableWidgetItem(str(task[8]) if task[8] > 0 else ""))  # schedule_interval
                self.task_table.setItem(row_position, 10, QTableWidgetItem(task[9] if task[9] else ""))  # cron_expression
                self.task_table.setItem(row_position, 11, QTableWidgetItem("启用" if task[10] else "禁用"))  # is_enabled
                self.task_table.setItem(row_position, 12, QTableWidgetItem(repeat_handling_cn))  # duplicate_handling (中文显示)
                
        except Exception as e:
            logger.error(f"加载任务时出错: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"加载任务时出错: {e}")
    
    def setup_schedulers(self):
        """设置任务调度器"""
        try:
            # 清除现有的作业
            self.scheduler.remove_all_jobs()
            
            # 获取数据库连接
            conn = self._get_db_connection()
            if conn is None:
                logger.error("无法获取数据库连接，跳过设置调度器")
                return
            
            cursor = conn.cursor()
            
            # 获取所有启用的任务，使用数据库中实际存在的列名 name
            cursor.execute("SELECT id, name, schedule_interval, cron_expression FROM tasks WHERE is_enabled = 1")
            tasks = cursor.fetchall()
            
            if not tasks:
                logger.info("No enabled tasks found in database")
                return
            
            for task in tasks:
                task_id, task_name, interval, cron_expr = task
                
                if cron_expr:
                    # 使用cron表达式，支持多个表达式用分号分隔
                    cron_exprs = cron_expr.split(';')
                    for i, expr in enumerate(cron_exprs):
                        expr = expr.strip()
                        if not expr:
                            continue
                        
                        try:
                            job_id = f"task_{task_id}_{i}" if len(cron_exprs) > 1 else f"task_{task_id}"
                            job_name = f"任务 {task_name} ({i+1})" if len(cron_exprs) > 1 else f"任务 {task_name}"
                            
                            self.scheduler.add_job(
                                func=self.scheduler_bridge.run_task_signal.emit,
                                trigger=CronTrigger.from_crontab(expr),
                                id=job_id,
                                args=[task_id],
                                name=job_name,
                                replace_existing=True
                            )
                            logger.info(f"为任务 {task_id} ({task_name}) 设置了cron表达式: {expr}")
                        except Exception as e:
                            error_msg = f"任务 {task_id} ({task_name}) 的cron表达式无效: {e}"
                            self.log(error_msg)
                            logger.error(error_msg)
                elif interval and interval > 0:
                    # 使用间隔调度
                    try:
                        self.scheduler.add_job(
                            func=self.scheduler_bridge.run_task_signal.emit,
                            trigger=IntervalTrigger(minutes=interval),
                            id=f"task_{task_id}",
                            args=[task_id],
                            name=f"任务 {task_name}",
                            replace_existing=True
                        )
                        logger.info(f"为任务 {task_id} ({task_name}) 设置了间隔调度: {interval}分钟")
                    except Exception as e:
                        error_msg = f"为任务 {task_id} ({task_name}) 设置间隔调度时出错: {e}"
                        self.log(error_msg)
                        logger.error(error_msg)
        except Exception as e:
            error_msg = f"设置调度器时出错: {e}"
            self.log(error_msg)
            logger.error(error_msg, exc_info=True)
    
    def run_task_by_id(self, task_id):
        """根据任务ID运行任务"""
        try:
            if not self.conn:
                self.conn = sqlite3.connect(db_name)
            cursor = self.conn.cursor()
            
            # 使用数据库中实际存在的列名查询任务信息
            cursor.execute('''SELECT name, source_path, destination_path, file_filter, 
                date_filter, start_date_filter, end_date_filter, duplicate_handling FROM tasks WHERE id=?''', (task_id,))
            task = cursor.fetchone()
            
            if task:
                # 变量顺序匹配数据库中实际的列名
                task_name, source_path, destination_path, file_filter, date_filter_days, start_date, end_date, repeat_handling = task
                
                # 创建并启动传送工作线程
                worker = TransferWorker(
                    task_id, source_path, destination_path, file_filter, 
                    date_filter_days, start_date, end_date, repeat_handling
                )
                worker.progress.connect(self.update_task_progress)
                worker.finished_signal.connect(self.on_task_finished)
                worker.log_signal.connect(self.log)
                
                # 添加到运行中的worker列表，防止被垃圾回收
                self.running_workers.append(worker)
                
                # 启动线程
                worker.start()
                
                self.log(f"任务 '{task_name}' (ID: {task_id}) 已启动。")
            else:
                self.log(f"未找到任务 ID {task_id}。")
        except Exception as e:
            self.log(f"运行任务 {task_id} 时出错: {e}")
    
    def run_selected_tasks(self):
        """运行选中的任务"""
        try:
            selected_rows = self.task_table.selectedItems()
            if not selected_rows:
                QMessageBox.warning(self, "警告", "请先选择要运行的任务。")
                return
            
            # 收集所有选中的行号
            selected_row_numbers = set()
            for item in selected_rows:
                try:
                    if item.column() == 0:  # 只处理ID列
                        selected_row_numbers.add(item.row())
                except RuntimeError:
                    # 忽略已删除的item
                    continue
            
            if not selected_row_numbers:
                QMessageBox.warning(self, "警告", "请先选择要运行的任务。")
                return
            
            # 遍历所有选中的行
            for row in selected_row_numbers:
                try:
                    # 检查行是否有效
                    if row >= self.task_table.rowCount():
                        continue
                    
                    # 获取任务ID
                    id_item = self.task_table.item(row, 0)
                    if not id_item:
                        continue
                    task_id = int(id_item.text())
                    
                    # 获取任务名称
                    name_item = self.task_table.item(row, 1)
                    if not name_item:
                        continue
                    task_name = name_item.text()
                    
                    # 检查任务是否已禁用
                    status_item = self.task_table.item(row, 11)
                    if not status_item:
                        continue
                    status = status_item.text()
                    
                    if status == "禁用":
                        reply = QMessageBox.question(self, "任务已禁用", 
                            f"任务 '{task_name}' 已禁用，是否仍要运行？",
                            QMessageBox.Yes | QMessageBox.No)
                        if reply == QMessageBox.No:
                            continue
                    
                    # 更新进度列为"运行中..."并设置颜色
                    running_item = QTableWidgetItem("运行中...")
                    running_item.setBackground(QColor(255, 215, 0))  # 金色
                    running_item.setForeground(QColor(139, 69, 19))  # 深棕色
                    running_item.setTextAlignment(Qt.AlignCenter)
                    font = running_item.font()
                    font.setBold(True)
                    running_item.setFont(font)
                    self.task_table.setItem(row, 3, running_item)
                    
                    self.run_task_by_id(task_id)
                except Exception as e:
                    # 忽略单个任务的错误，继续处理下一个任务
                    self.log(f"运行任务行 {row} 时出错: {e}")
                    continue
        except Exception as e:
            # 捕获所有异常，确保程序不会崩溃
            self.log(f"运行选中任务时出错: {e}")
            QMessageBox.critical(self, "错误", f"运行选中任务时出错: {e}")
    
    def pause_selected_tasks(self):
        """暂停选中的任务"""
        try:
            selected_rows = self.task_table.selectedItems()
            if not selected_rows:
                QMessageBox.warning(self, "警告", "请先选择要暂停的任务。")
                return
            
            # 收集所有选中的行号
            selected_row_numbers = set()
            for item in selected_rows:
                try:
                    if item.column() == 0:  # 只处理ID列
                        selected_row_numbers.add(item.row())
                except RuntimeError:
                    # 忽略已删除的item
                    continue
            
            if not selected_row_numbers:
                QMessageBox.warning(self, "警告", "请先选择要暂停的任务。")
                return
            
            # 遍历所有选中的行
            for row in selected_row_numbers:
                try:
                    # 检查行是否有效
                    if row >= self.task_table.rowCount():
                        continue
                    
                    # 获取任务ID
                    id_item = self.task_table.item(row, 0)
                    if not id_item:
                        continue
                    task_id = int(id_item.text())
                    
                    # 查找对应的worker并暂停
                    for worker in self.running_workers:
                        if worker.task_id == task_id and not worker.is_paused and not worker.is_stopped:
                            worker.pause()
                            self.log(f"任务 ID {task_id} 已暂停。")
                            break
                except Exception as e:
                    # 忽略单个任务的错误，继续处理下一个任务
                    self.log(f"暂停任务行 {row} 时出错: {e}")
                    continue
        except Exception as e:
            # 捕获所有异常，确保程序不会崩溃
            self.log(f"暂停选中任务时出错: {e}")
            QMessageBox.critical(self, "错误", f"暂停选中任务时出错: {e}")
    
    def stop_selected_tasks(self):
        """停止选中的任务"""
        try:
            selected_rows = self.task_table.selectedItems()
            if not selected_rows:
                QMessageBox.warning(self, "警告", "请先选择要停止的任务。")
                return
            
            # 收集所有选中的行号
            selected_row_numbers = set()
            for item in selected_rows:
                try:
                    if item.column() == 0:  # 只处理ID列
                        selected_row_numbers.add(item.row())
                except RuntimeError:
                    # 忽略已删除的item
                    continue
            
            if not selected_row_numbers:
                QMessageBox.warning(self, "警告", "请先选择要停止的任务。")
                return
            
            # 遍历所有选中的行
            for row in selected_row_numbers:
                try:
                    # 检查行是否有效
                    if row >= self.task_table.rowCount():
                        continue
                    
                    # 获取任务ID
                    id_item = self.task_table.item(row, 0)
                    if not id_item:
                        continue
                    task_id = int(id_item.text())
                    
                    # 查找对应的worker并停止
                    for worker in self.running_workers:
                        if worker.task_id == task_id and not worker.is_stopped:
                            worker.stop()
                            self.log(f"任务 ID {task_id} 已停止。")
                            break
                except Exception as e:
                    # 忽略单个任务的错误，继续处理下一个任务
                    self.log(f"停止任务行 {row} 时出错: {e}")
                    continue
        except Exception as e:
            # 捕获所有异常，确保程序不会崩溃
            self.log(f"停止选中任务时出错: {e}")
            QMessageBox.critical(self, "错误", f"停止选中任务时出错: {e}")
    
    def update_pause_stop_buttons_state(self):
        """更新暂停/停止按钮状态"""
        # 这个功能可以根据需要实现
        pass
    
    def toggle_tasks(self):
        """启用/禁用选中的任务"""
        try:
            selected_rows = self.task_table.selectedItems()
            if not selected_rows:
                QMessageBox.warning(self, "警告", "请先选择要启用/禁用的任务。")
                return
            
            # 收集所有选中的行号
            selected_row_numbers = set()
            for item in selected_rows:
                try:
                    if item.column() == 0:  # 只处理ID列
                        selected_row_numbers.add(item.row())
                except RuntimeError:
                    # 忽略已删除的item
                    continue
            
            if not selected_row_numbers:
                QMessageBox.warning(self, "警告", "请先选择要启用/禁用的任务。")
                return
            
            if not self.conn:
                self.conn = sqlite3.connect(db_name)
            cursor = self.conn.cursor()
            
            for row in selected_row_numbers:
                try:
                    # 检查行是否有效
                    if row >= self.task_table.rowCount():
                        continue
                    
                    # 获取任务ID
                    id_item = self.task_table.item(row, 0)
                    if not id_item:
                        continue
                    task_id = int(id_item.text())
                    
                    # 获取当前状态
                    status_item = self.task_table.item(row, 11)
                    if not status_item:
                        continue
                    current_status = status_item.text()
                    
                    # 切换状态
                    new_status = 0 if current_status == "启用" else 1
                    cursor.execute("UPDATE tasks SET is_enabled=? WHERE id=?", (new_status, task_id))
                    
                    # 更新表格显示
                    self.task_table.setItem(row, 11, QTableWidgetItem("启用" if new_status else "禁用"))
                except Exception as e:
                    # 忽略单个任务的错误，继续处理下一个任务
                    self.log(f"更新任务状态行 {row} 时出错: {e}")
                    continue
            
            self.conn.commit()
            
            # 重新设置调度器
            self.setup_schedulers()
            
            self.log("任务状态已更新。")
        except Exception as e:
            # 捕获所有异常，确保程序不会崩溃
            self.log(f"更新任务状态时出错: {e}")
            QMessageBox.critical(self, "错误", f"更新任务状态时出错: {e}")
    
    def batch_edit_tasks(self):
        """批量编辑选中的任务"""
        try:
            # 获取选中的行
            selected_rows = self.task_table.selectedItems()
            if not selected_rows:
                QMessageBox.warning(self, "警告", "请先选择要批量编辑的任务。")
                return
            
            # 收集所有选中的行号
            selected_row_numbers = set()
            for item in selected_rows:
                try:
                    if item.column() == 0:  # 只处理ID列
                        selected_row_numbers.add(item.row())
                except RuntimeError:
                    # 忽略已删除的item
                    continue
            
            if not selected_row_numbers:
                QMessageBox.warning(self, "警告", "请先选择要批量编辑的任务。")
                return
            
            # 显示批量编辑对话框
            dialog = BatchEditDialog(self)
            if dialog.exec_() == QDialog.Accepted:
                # 获取要修改的属性和值
                modified_properties = dialog.get_modified_properties()
                
                if not modified_properties:
                    QMessageBox.warning(self, "警告", "请至少选择一个要修改的属性。")
                    return
                
                # 获取数据库连接
                conn = self._get_db_connection()
                if conn is None:
                    logger.error("无法获取数据库连接，跳过批量编辑")
                    return
                cursor = conn.cursor()
                
                # 遍历所有选中的行
                updated_count = 0
                for row in selected_row_numbers:
                    try:
                        # 检查行是否有效
                        if row >= self.task_table.rowCount():
                            continue
                        
                        # 获取任务ID
                        id_item = self.task_table.item(row, 0)
                        if not id_item:
                            continue
                        task_id = int(id_item.text())
                        
                        # 构建更新SQL
                        update_fields = []
                        update_values = []
                        
                        # 中文到数据库字段的映射
                        field_mapping = {
                            'file_filter': 'file_filter',
                            'date_filter_days': 'date_filter',
                            'schedule_interval': 'schedule_interval',
                            'cron_expression': 'cron_expression',
                            'duplicate_handling': 'duplicate_handling',
                            'is_enabled': 'is_enabled'
                        }
                        
                        # 添加要更新的字段
                        for prop_key, new_value in modified_properties.items():
                            db_field = field_mapping.get(prop_key)
                            if db_field:
                                update_fields.append(f"{db_field} = ?")
                                update_values.append(new_value)
                        
                        if not update_fields:
                            continue
                        
                        # 构建完整的SQL语句
                        sql = f"UPDATE tasks SET {', '.join(update_fields)} WHERE id = ?"
                        update_values.append(task_id)
                        
                        # 执行更新
                        cursor.execute(sql, update_values)
                        conn.commit()
                        
                        updated_count += 1
                        
                    except Exception as e:
                        # 忽略单个任务的错误，继续处理下一个任务
                        self.log(f"批量编辑任务行 {row} 时出错: {e}")
                        continue
                
                # 重新加载任务列表
                self.load_tasks()
                
                # 重新设置调度器
                self.setup_schedulers()
                
                # 显示批量编辑结果
                QMessageBox.information(self, "成功", f"已成功批量编辑 {updated_count} 个任务。")
                
        except Exception as e:
            # 捕获所有异常，确保程序不会崩溃
            self.log(f"批量编辑任务时出错: {e}")
            QMessageBox.critical(self, "错误", f"批量编辑任务时出错: {e}")
    
    def retry_failed_files(self):
        """重新上传失败文件"""
        try:
            selected_rows = self.task_table.selectedItems()
            if not selected_rows:
                QMessageBox.warning(self, "警告", "请先选择要重新上传的任务。")
                return
            
            # 收集所有选中的行号
            selected_row_numbers = set()
            for item in selected_rows:
                try:
                    if item.column() == 0:  # 只处理ID列
                        selected_row_numbers.add(item.row())
                except RuntimeError:
                    # 忽略已删除的item
                    continue
            
            if not selected_row_numbers:
                QMessageBox.warning(self, "警告", "请先选择要重新上传的任务。")
                return
            
            # 获取数据库连接
            conn = self._get_db_connection()
            if conn is None:
                logger.error("无法获取数据库连接，跳过重新上传")
                return
            cursor = conn.cursor()
            
            # 遍历所有选中的行
            for row in selected_row_numbers:
                try:
                    # 检查行是否有效
                    if row >= self.task_table.rowCount():
                        continue
                    
                    # 获取任务ID
                    id_item = self.task_table.item(row, 0)
                    if not id_item:
                        continue
                    task_id = int(id_item.text())
                    
                    # 获取任务名称
                    name_item = self.task_table.item(row, 1)
                    if not name_item:
                        continue
                    task_name = name_item.text()
                    
                    # 检查任务是否已禁用
                    status_item = self.task_table.item(row, 11)
                    if not status_item:
                        continue
                    status = status_item.text()
                    
                    # 清除该任务的所有传输进度记录，以便重新上传所有文件
                    cursor.execute("DELETE FROM transfer_progress WHERE task_id = ?", (task_id,))
                    conn.commit()
                    
                    # 更新进度列为"运行中..."并设置颜色
                    running_item = QTableWidgetItem("运行中...")
                    running_item.setBackground(QColor(255, 215, 0))  # 金色
                    running_item.setForeground(QColor(139, 69, 19))  # 深棕色
                    running_item.setTextAlignment(Qt.AlignCenter)
                    font = running_item.font()
                    font.setBold(True)
                    running_item.setFont(font)
                    self.task_table.setItem(row, 3, running_item)
                    
                    # 重新运行任务
                    self.run_task_by_id(task_id)
                except Exception as e:
                    # 忽略单个任务的错误，继续处理下一个任务
                    self.log(f"重新上传任务行 {row} 时出错: {e}")
                    continue
        except Exception as e:
            # 捕获所有异常，确保程序不会崩溃
            self.log(f"重新上传失败文件时出错: {e}")
            QMessageBox.critical(self, "错误", f"重新上传失败文件时出错: {e}")
    
    def update_task_progress(self, file_path, status, details, task_id):
        """更新任务进度，显示带有颜色和进度条的进度信息"""
        try:
            # 查找对应的任务行
            for row in range(self.task_table.rowCount()):
                id_item = self.task_table.item(row, 0)
                if id_item and id_item.text() == task_id:
                    # 根据状态设置不同的颜色和显示方式
                    if status == "progress":
                        # 进度状态：显示进度条
                        # 解析进度信息，格式为 "已传送/总数" 或 "已传输字节数/总字节数"
                        if "/" in details:
                            transferred, total = details.split("/")
                            try:
                                # 计算进度百分比
                                progress_value = int(int(transferred) / int(total) * 100)
                                
                                # 创建进度条
                                progress_bar = QProgressBar()
                                progress_bar.setValue(progress_value)
                                progress_bar.setAlignment(Qt.AlignCenter)
                                
                                # 设置进度条样式
                                progress_bar.setStyleSheet("""
                                    QProgressBar {
                                        border: 1px solid #888;
                                        border-radius: 5px;
                                        text-align: center;
                                        color: #00008B;
                                        font-weight: bold;
                                    }
                                    QProgressBar::chunk {
                                        background-color: #00FF7F;
                                        width: 10px;
                                        margin: 0.5px;
                                    }
                                """)
                                
                                # 在表格中显示进度条
                                self.task_table.setCellWidget(row, 3, progress_bar)
                            except ValueError:
                                # 解析失败，显示文本
                                progress_item = QTableWidgetItem(f"进度: {details}")
                                progress_item.setBackground(QColor(173, 216, 230))
                                progress_item.setForeground(QColor(0, 0, 139))
                                progress_item.setTextAlignment(Qt.AlignCenter)
                                font = progress_item.font()
                                font.setBold(True)
                                progress_item.setFont(font)
                                self.task_table.setItem(row, 3, progress_item)
                    else:
                        # 其他状态：显示带有颜色的文本
                        if status == "success":
                            # 成功状态：绿色
                            progress_text = f"{details}"
                            bg_color = QColor(144, 238, 144)  # 浅绿色
                            text_color = QColor(0, 100, 0)  # 深绿色
                        elif status == "error":
                            # 错误状态：红色
                            progress_text = f"{details}"
                            bg_color = QColor(255, 182, 193)  # 浅红色
                            text_color = QColor(139, 0, 0)  # 深红色
                        elif status == "skipped":
                            # 跳过状态：黄色
                            progress_text = f"{details}"
                            bg_color = QColor(255, 255, 182)  # 浅黄色
                            text_color = QColor(139, 139, 0)  # 深黄色
                        else:
                            # 其他状态：默认颜色
                            progress_text = f"{status}: {details}"
                            bg_color = QColor(255, 255, 255)  # 白色
                            text_color = QColor(0, 0, 0)  # 黑色
                        
                        # 创建进度项
                        progress_item = QTableWidgetItem(progress_text)
                        
                        # 设置背景颜色
                        progress_item.setBackground(bg_color)
                        # 设置文本颜色
                        progress_item.setForeground(text_color)
                        # 设置文本对齐方式
                        progress_item.setTextAlignment(Qt.AlignCenter)
                        # 设置字体加粗
                        font = progress_item.font()
                        font.setBold(True)
                        progress_item.setFont(font)
                        
                        # 更新进度列
                        self.task_table.setItem(row, 3, progress_item)
                    break
            
            # 任务进度更新后，重新应用上传状态过滤
            self._filter_tasks_by_upload_status()
        except Exception as e:
            self.log(f"更新任务进度时出错: {e}")
    
    def on_task_finished(self, task_id, status):
        """任务完成回调"""
        try:
            # 从运行中的worker列表中移除已完成的worker
            self.running_workers = [w for w in self.running_workers if w.task_id != int(task_id)]
            
            # 更新任务状态
            for row in range(self.task_table.rowCount()):
                id_item = self.task_table.item(row, 0)
                if id_item and id_item.text() == task_id:
                    status_text = ""
                    bg_color = QColor(255, 255, 255)  # 默认白色
                    text_color = QColor(0, 0, 0)  # 默认黑色
                    
                    if status == "completed":
                        status_text = "完成"
                        bg_color = QColor(144, 238, 144)  # 浅绿色
                        text_color = QColor(0, 100, 0)  # 深绿色
                        
                        # 更新进度列为100%进度条
                        progress_bar = QProgressBar()
                        progress_bar.setValue(100)
                        progress_bar.setAlignment(Qt.AlignCenter)
                        progress_bar.setStyleSheet("""
                            QProgressBar {
                                border: 1px solid #888;
                                border-radius: 5px;
                                text-align: center;
                                color: #00008B;
                                font-weight: bold;
                            }
                            QProgressBar::chunk {
                                background-color: #00FF7F;
                                width: 10px;
                                margin: 0.5px;
                            }
                        """)
                        self.task_table.setCellWidget(row, 3, progress_bar)
                    elif status == "error":
                        status_text = "失败"
                        bg_color = QColor(255, 182, 193)  # 浅红色
                        text_color = QColor(139, 0, 0)  # 深红色
                    elif status == "interrupted":
                        status_text = "上传中断"
                        bg_color = QColor(255, 165, 0)  # 橙色
                        text_color = QColor(255, 255, 255)  # 白色
                    else:
                        status_text = status
                    
                    # 更新进度列，显示任务结果
                    progress_item = QTableWidgetItem(status_text)
                    progress_item.setBackground(bg_color)
                    progress_item.setForeground(text_color)
                    progress_item.setTextAlignment(Qt.AlignCenter)
                    font = progress_item.font()
                    font.setBold(True)
                    progress_item.setFont(font)
                    self.task_table.setItem(row, 3, progress_item)
                    
                    # 更新状态列
                    status_item = QTableWidgetItem("启用")  # 任务完成后恢复为启用状态
                    status_item.setTextAlignment(Qt.AlignCenter)
                    self.task_table.setItem(row, 11, status_item)
                    
                    # 如果任务完成，将整个行的背景颜色设置为绿色
                    if status == "completed":
                        completed_color = QColor(144, 238, 144)  # 浅绿色
                        for col in range(self.task_table.columnCount()):
                            if col != 3:  # 跳过进度列，保持任务完成状态的颜色
                                item = self.task_table.item(row, col)
                                if item:
                                    item.setBackground(completed_color)
                                else:
                                    # 如果单元格不存在，创建一个空单元格并设置背景颜色
                                    empty_item = QTableWidgetItem()
                                    empty_item.setBackground(completed_color)
                                    self.task_table.setItem(row, col, empty_item)
                    break
            
            # 任务完成后，重新应用上传状态过滤
            self._filter_tasks_by_upload_status()
            
            self.log(f"任务 {task_id} 已完成，状态: {status_text}")
        except Exception as e:
            self.log(f"处理任务完成时出错: {e}")
    
    def closeEvent(self, event):
        """关闭事件处理"""
        # 检查是否需要密码验证
        temp_conn = None
        try:
            if not self.conn:
                temp_conn = sqlite3.connect(db_name)
                cursor = temp_conn.cursor()
            else:
                cursor = self.conn.cursor()
            
            cursor.execute("SELECT value FROM settings WHERE key = 'require_password_close'")
            result = cursor.fetchone()
            
            should_close = False
            
            if result and result[0] == '1':
                # 需要密码验证
                password, ok = QInputDialog.getText(self, "关闭确认", "请输入密码以关闭软件:", QLineEdit.Password)
                if ok:
                    # 验证密码（使用管理员密码）
                    cursor.execute("SELECT password_hash FROM users WHERE username = 'admin'")
                    admin_result = cursor.fetchone()
                    if admin_result:
                        admin_hash = admin_result[0]
                        # 计算输入密码的哈希值
                        input_hash = hashlib.sha256(password.encode()).hexdigest()
                        if input_hash == admin_hash:
                            should_close = True
                        else:
                            QMessageBox.warning(self, "错误", "密码错误，无法关闭软件")
                            should_close = False
                    else:
                        # 如果没有管理员账户，直接允许关闭
                        should_close = True
                else:
                    # 用户取消输入，取消关闭
                    should_close = False
            else:
                # 不需要密码验证，直接关闭
                should_close = True
        except Exception as e:
            logger.error(f"关闭事件处理出错: {e}")
            # 出错时也允许关闭，避免程序无法退出
            should_close = True
        finally:
            # 关闭临时数据库连接
            if temp_conn:
                try:
                    temp_conn.close()
                except Exception:
                    pass
        
        if should_close:
            # 清理资源
            try:
                # 停止所有运行中的worker线程
                if hasattr(self, 'running_workers') and self.running_workers:
                    logger.info(f"正在停止 {len(self.running_workers)} 个运行中的任务...")
                    for worker in self.running_workers[:]:  # 使用切片复制列表，避免迭代时修改
                        try:
                            if worker.isRunning():
                                worker.is_stopped = True
                                worker.terminate()
                                worker.wait(3000)  # 等待最多3秒
                                if worker.isRunning():
                                    logger.warning(f"任务 {worker.task_id} 未能及时停止，强制终止")
                                    worker.terminate()
                        except Exception as e:
                            logger.error(f"停止任务 {getattr(worker, 'task_id', 'unknown')} 时出错: {e}")
                    self.running_workers.clear()
                
                # 关闭调度器
                if hasattr(self, 'scheduler') and self.scheduler:
                    try:
                        self.scheduler.shutdown(wait=True)
                        logger.info("调度器已关闭")
                    except Exception as e:
                        logger.error(f"关闭调度器时出错: {e}")
                
                # 关闭数据库连接
                if hasattr(self, 'conn') and self.conn:
                    try:
                        self.conn.close()
                        logger.info("数据库连接已关闭")
                    except Exception as e:
                        logger.error(f"关闭数据库连接时出错: {e}")
            except Exception as e:
                logger.error(f"清理资源时出错: {e}")
            
            event.accept()
        else:
            event.ignore()
    
    def _validate_password(self, password):
        """验证密码"""
        temp_conn = None
        try:
            if not self.conn:
                temp_conn = sqlite3.connect(db_name)
                cursor = temp_conn.cursor()
            else:
                cursor = self.conn.cursor()
            
            cursor.execute("SELECT password_hash FROM users WHERE username = 'admin'")
            result = cursor.fetchone()
            if result:
                admin_hash = result[0]
                input_hash = hashlib.sha256(password.encode()).hexdigest()
                return input_hash == admin_hash
            return False
        except Exception as e:
            logger.error(f"验证密码时出错: {e}")
            return False
        finally:
            # 关闭临时数据库连接
            if temp_conn:
                try:
                    temp_conn.close()
                except Exception:
                    pass
    
    def _add_autostart_entry(self):
        """添加开机自启项"""
        try:
            import winreg
            # 获取当前可执行文件路径
            if getattr(sys, 'frozen', False):
                # 打包后的EXE文件
                app_path = sys.executable
            else:
                # 开发环境下的Python脚本
                app_path = sys.argv[0]
            
            # 注册表键路径
            key_path = r'SOFTWARE\Microsoft\Windows\CurrentVersion\Run'
            
            # 打开注册表键
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE)
            # 添加开机自启项
            winreg.SetValueEx(key, "数据传送软件", 0, winreg.REG_SZ, app_path)
            # 关闭注册表键
            winreg.CloseKey(key)
            
            logger.info("开机自启项添加成功")
        except Exception as e:
            logger.error(f"添加开机自启项失败: {e}")
            QMessageBox.warning(self, "错误", f"添加开机自启项失败: {e}")
    
    def _remove_autostart_entry(self):
        """移除开机自启项"""
        try:
            import winreg
            # 注册表键路径
            key_path = r'SOFTWARE\Microsoft\Windows\CurrentVersion\Run'
            
            # 打开注册表键
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE)
            # 移除开机自启项
            winreg.DeleteValue(key, "数据传送软件")
            # 关闭注册表键
            winreg.CloseKey(key)
            
            logger.info("开机自启项移除成功")
        except FileNotFoundError:
            # 自启项不存在，忽略错误
            logger.info("开机自启项不存在，无需移除")
        except Exception as e:
            logger.error(f"移除开机自启项失败: {e}")
            QMessageBox.warning(self, "错误", f"移除开机自启项失败: {e}")


# 主函数入口
if __name__ == "__main__":
    # 初始化数据库
    init_db()
    
    # 创建应用程序实例
    app = QApplication(sys.argv)
    
    # 创建并显示主窗口
    main_window = DataTransferApp()
    main_window.show()
    
    # 启动应用程序事件循环
    sys.exit(app.exec_())





