#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
只读传送集成模块
将只读传送功能集成到数据传送软件中
"""

import os
import sqlite3
from PyQt5.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, 
                            QLineEdit, QPushButton, QCheckBox, QGroupBox,
                            QProgressBar, QTextEdit, QFileDialog, QMessageBox,
                            QRadioButton, QButtonGroup, QFormLayout)
from PyQt5.QtCore import Qt, QThread, pyqtSignal
from readonly_file_transfer import ReadOnlyFileTransfer

class ReadOnlyTransferWorker(QThread):
    """只读传送工作线程"""
    
    # 信号定义
    progress_signal = pyqtSignal(int, int, str)  # 当前进度, 总数, 任务名
    log_signal = pyqtSignal(str)  # 日志消息
    finished_signal = pyqtSignal(bool, str)  # 是否成功, 消息
    
    def __init__(self, source, destination, options):
        super().__init__()
        self.source = source
        self.destination = destination
        self.options = options
        self.transfer = None
        self._finished_callback = None
        
    def set_finished_callback(self, callback):
        """设置完成回调函数"""
        self._finished_callback = callback
    
    def run(self):
        """执行只读传送任务"""
        try:
            # 创建只读传送实例
            self.transfer = ReadOnlyFileTransfer(
                self.source, 
                self.destination, 
                "只读传送任务"
            )
            
            # 设置选项
            self.transfer.preserve_source_structure = self.options.get('preserve_structure', True)
            self.transfer.verify_source_integrity = self.options.get('verify_integrity', True)
            self.transfer.skip_empty_dirs = self.options.get('skip_empty_dirs', True)
            
            # 直接调用回调函数而不是连接信号（避免在没有QApplication时出错）
            def progress_callback(current, total, task_name):
                self.progress_signal.emit(current, total, task_name)
            
            def log_callback(message):
                self.log_signal.emit(message)
            
            # 设置回调
            self.transfer.set_progress_callback(progress_callback)
            self.transfer.set_log_callback(log_callback)
            
            # 开始传送
            success, message = self.transfer.start_transfer()
            print(f"ReadOnlyTransferWorker: 传送结果 success={success}, message={message}")
            self.finished_signal.emit(success, message)
            
            # 如果设置了完成回调，也调用它
            if self._finished_callback:
                self._finished_callback(success, message)
            
        except Exception as e:
            error_msg = f"只读传送失败: {e}"
            print(f"ReadOnlyTransferWorker: 异常 {error_msg}")
            self.finished_signal.emit(False, error_msg)
            
            # 如果设置了完成回调，也调用它
            if self._finished_callback:
                self._finished_callback(False, error_msg)
    
    def pause(self):
        """暂停传送"""
        if self.transfer:
            self.transfer.pause()
    
    def resume(self):
        """恢复传送"""
        if self.transfer:
            self.transfer.resume()
    
    def stop(self):
        """停止传送"""
        if self.transfer:
            self.transfer.stop()

class ReadOnlyTransferDialog(QDialog):
    """只读传送对话框"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("只读传送 - 不修改源数据的安全传送")
        self.setGeometry(200, 200, 700, 600)
        self.worker = None
        
        self.init_ui()
    
    def init_ui(self):
        """初始化UI"""
        main_layout = QVBoxLayout()
        
        # 源路径选择
        source_group = QGroupBox("源路径 (只读，不会被修改)")
        source_layout = QHBoxLayout()
        
        self.source_edit = QLineEdit()
        self.source_edit.setPlaceholderText("选择要传送的文件或目录...")
        self.source_browse_btn = QPushButton("浏览...")
        self.source_browse_btn.clicked.connect(self.browse_source)
        
        source_layout.addWidget(self.source_edit)
        source_layout.addWidget(self.source_browse_btn)
        source_group.setLayout(source_layout)
        
        # 目标路径选择
        dest_group = QGroupBox("目标路径")
        dest_layout = QHBoxLayout()
        
        self.dest_edit = QLineEdit()
        self.dest_edit.setPlaceholderText("选择目标位置...")
        self.dest_browse_btn = QPushButton("浏览...")
        self.dest_browse_btn.clicked.connect(self.browse_destination)
        
        dest_layout.addWidget(self.dest_edit)
        dest_layout.addWidget(self.dest_browse_btn)
        dest_group.setLayout(dest_layout)
        
        # 传送选项
        options_group = QGroupBox("传送选项")
        options_layout = QFormLayout()
        
        self.preserve_structure_cb = QCheckBox("保留源目录结构")
        self.preserve_structure_cb.setChecked(True)
        
        self.verify_integrity_cb = QCheckBox("验证源文件完整性 (传送前后)")
        self.verify_integrity_cb.setChecked(True)
        
        self.skip_empty_dirs_cb = QCheckBox("跳过空目录")
        self.skip_empty_dirs_cb.setChecked(True)
        
        options_layout.addRow("", self.preserve_structure_cb)
        options_layout.addRow("", self.verify_integrity_cb)
        options_layout.addRow("", self.skip_empty_dirs_cb)
        options_group.setLayout(options_layout)
        
        # 进度条
        progress_group = QGroupBox("传送进度")
        progress_layout = QVBoxLayout()
        
        self.progress_bar = QProgressBar()
        self.progress_label = QLabel("准备就绪")
        
        progress_layout.addWidget(self.progress_label)
        progress_layout.addWidget(self.progress_bar)
        progress_group.setLayout(progress_layout)
        
        # 日志输出
        log_group = QGroupBox("传送日志")
        log_layout = QVBoxLayout()
        
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumHeight(150)
        
        log_layout.addWidget(self.log_text)
        log_group.setLayout(log_layout)
        
        # 控制按钮
        button_layout = QHBoxLayout()
        
        self.start_btn = QPushButton("开始传送")
        self.start_btn.clicked.connect(self.start_transfer)
        
        self.pause_btn = QPushButton("暂停")
        self.pause_btn.clicked.connect(self.pause_transfer)
        self.pause_btn.setEnabled(False)
        
        self.stop_btn = QPushButton("停止")
        self.stop_btn.clicked.connect(self.stop_transfer)
        self.stop_btn.setEnabled(False)
        
        self.close_btn = QPushButton("关闭")
        self.close_btn.clicked.connect(self.close)
        
        button_layout.addWidget(self.start_btn)
        button_layout.addWidget(self.pause_btn)
        button_layout.addWidget(self.stop_btn)
        button_layout.addStretch()
        button_layout.addWidget(self.close_btn)
        
        # 添加所有组件到主布局
        main_layout.addWidget(source_group)
        main_layout.addWidget(dest_group)
        main_layout.addWidget(options_group)
        main_layout.addWidget(progress_group)
        main_layout.addWidget(log_group)
        main_layout.addLayout(button_layout)
        
        self.setLayout(main_layout)
    
    def browse_source(self):
        """浏览源路径"""
        # 让用户选择文件或目录
        dialog = QDialog(self)
        dialog.setWindowTitle("选择源类型")
        dialog_layout = QVBoxLayout()
        
        button_group = QButtonGroup()
        file_radio = QRadioButton("文件")
        dir_radio = QRadioButton("目录")
        dir_radio.setChecked(True)
        button_group.addButton(file_radio, 0)
        button_group.addButton(dir_radio, 1)
        
        dialog_layout.addWidget(QLabel("请选择源类型:"))
        dialog_layout.addWidget(file_radio)
        dialog_layout.addWidget(dir_radio)
        
        button_box = QHBoxLayout()
        ok_btn = QPushButton("确定")
        cancel_btn = QPushButton("取消")
        
        def on_ok():
            dialog.accept()
        
        def on_cancel():
            dialog.reject()
        
        ok_btn.clicked.connect(on_ok)
        cancel_btn.clicked.connect(on_cancel)
        
        button_box.addWidget(ok_btn)
        button_box.addWidget(cancel_btn)
        dialog_layout.addLayout(button_box)
        
        dialog.setLayout(dialog_layout)
        
        if dialog.exec_() == QDialog.Accepted:
            if button_group.checkedId() == 0:  # 文件
                file_path, _ = QFileDialog.getOpenFileName(
                    self, "选择源文件", "", "所有文件 (*.*)"
                )
                if file_path:
                    self.source_edit.setText(file_path)
            else:  # 目录
                dir_path = QFileDialog.getExistingDirectory(
                    self, "选择源目录"
                )
                if dir_path:
                    self.source_edit.setText(dir_path)
    
    def browse_destination(self):
        """浏览目标路径"""
        dir_path = QFileDialog.getExistingDirectory(
            self, "选择目标目录"
        )
        if dir_path:
            self.dest_edit.setText(dir_path)
    
    def log_message(self, message):
        """添加日志消息"""
        self.log_text.append(message)
        # 自动滚动到底部
        scrollbar = self.log_text.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())
    
    def start_transfer(self):
        """开始传送"""
        source = self.source_edit.text().strip()
        destination = self.dest_edit.text().strip()
        
        if not source or not destination:
            QMessageBox.warning(self, "警告", "请选择源路径和目标路径")
            return
        
        if not os.path.exists(source):
            QMessageBox.warning(self, "警告", "源路径不存在")
            return
        
        # 准备传送选项
        options = {
            'preserve_structure': self.preserve_structure_cb.isChecked(),
            'verify_integrity': self.verify_integrity_cb.isChecked(),
            'skip_empty_dirs': self.skip_empty_dirs_cb.isChecked()
        }
        
        # 创建并启动工作线程
        self.worker = ReadOnlyTransferWorker(source, destination, options)
        self.worker.progress_signal.connect(self.update_progress)
        self.worker.log_signal.connect(self.log_message)
        self.worker.finished_signal.connect(self.transfer_finished)
        
        # 更新UI状态
        self.start_btn.setEnabled(False)
        self.pause_btn.setEnabled(True)
        self.stop_btn.setEnabled(True)
        self.source_edit.setEnabled(False)
        self.dest_edit.setEnabled(False)
        self.preserve_structure_cb.setEnabled(False)
        self.verify_integrity_cb.setEnabled(False)
        self.skip_empty_dirs_cb.setEnabled(False)
        
        # 启动线程
        self.worker.start()
        
        self.log_message("开始只读传送...")
    
    def pause_transfer(self):
        """暂停/恢复传送"""
        if self.worker:
            if self.pause_btn.text() == "暂停":
                self.worker.pause()
                self.pause_btn.setText("恢复")
                self.log_message("传送已暂停")
            else:
                self.worker.resume()
                self.pause_btn.setText("暂停")
                self.log_message("传送已恢复")
    
    def stop_transfer(self):
        """停止传送"""
        if self.worker:
            self.worker.stop()
            self.log_message("正在停止传送...")
    
    def update_progress(self, current, total, task_name):
        """更新进度"""
        self.progress_bar.setMaximum(total)
        self.progress_bar.setValue(current)
        self.progress_label.setText(f"进度: {current}/{total} ({current/total*100:.1f}%)" if total > 0 else "准备就绪")
    
    def transfer_finished(self, success, message):
        """传送完成"""
        # 更新UI状态
        self.start_btn.setEnabled(True)
        self.pause_btn.setEnabled(False)
        self.stop_btn.setEnabled(False)
        self.source_edit.setEnabled(True)
        self.dest_edit.setEnabled(True)
        self.preserve_structure_cb.setEnabled(True)
        self.verify_integrity_cb.setEnabled(True)
        self.skip_empty_dirs_cb.setEnabled(True)
        
        # 重置暂停按钮文本
        self.pause_btn.setText("暂停")
        
        # 显示完成消息
        if success:
            self.log_message(f"传送成功: {message}")
            QMessageBox.information(self, "成功", message)
        else:
            self.log_message(f"传送失败: {message}")
            QMessageBox.critical(self, "失败", message)
        
        # 清理工作线程
        self.worker = None
    
    def closeEvent(self, event):
        """关闭事件"""
        if self.worker and self.worker.isRunning():
            reply = QMessageBox.question(
                self, "确认关闭", 
                "传送正在进行中，确定要关闭吗？",
                QMessageBox.Yes | QMessageBox.No
            )
            
            if reply == QMessageBox.Yes:
                self.worker.stop()
                self.worker.wait()  # 等待线程结束
                event.accept()
            else:
                event.ignore()
        else:
            event.accept()

# 集成到主程序的函数
def add_readonly_transfer_to_main_app(main_app):
    """将只读传送功能添加到主程序"""
    
    def show_readonly_transfer_dialog():
        """显示只读传送对话框"""
        dialog = ReadOnlyTransferDialog(main_app)
        dialog.exec_()
    
    # 在主程序菜单或工具栏中添加只读传送按钮
    # 这里假设主程序有一个工具栏或菜单栏
    if hasattr(main_app, 'menuBar') and main_app.menuBar():
        tools_menu = None
        # 查找工具菜单
        for action in main_app.menuBar().actions():
            if action.text() == "工具":
                tools_menu = action.menu()
                break
        
        if not tools_menu:
            # 如果没有工具菜单，创建一个
            tools_menu = main_app.menuBar().addMenu("工具")
        
        # 添加只读传送动作
        readonly_action = tools_menu.addAction("只读传送 (不修改源数据)")
        readonly_action.triggered.connect(show_readonly_transfer_dialog)
    
    # 如果主程序有工具栏，也可以添加到工具栏
    if hasattr(main_app, 'toolBar') and main_app.toolBar():
        readonly_action = main_app.toolBar().addAction("只读传送")
        readonly_action.triggered.connect(show_readonly_transfer_dialog)
    
    # 记录日志
    if hasattr(main_app, 'log'):
        main_app.log("只读传送功能已集成到主程序")