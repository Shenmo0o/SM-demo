#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
独立测试HelpDocumentationWindow类的打印功能
"""

import sys
import os
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QVBoxLayout, QWidget, QPushButton, 
    QTabWidget, QTextBrowser, QLabel, QToolBar, QAction, QMessageBox
)
from PyQt5.QtPrintSupport import QPrinter, QPrintDialog
from PyQt5.QtCore import Qt

class StandaloneHelpDocumentationWindow(QMainWindow):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("帮助文档测试")
        self.setGeometry(150, 150, 1000, 700)
        
        # 创建中心部件和布局
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        layout = QVBoxLayout(central_widget)
        
        # 创建标签页控件
        self.tab_widget = QTabWidget()
        layout.addWidget(self.tab_widget)
        
        # 添加测试标签页
        self._add_test_tab()
        
        # 创建工具栏
        self._create_toolbar()
    
    def _add_test_tab(self):
        """添加测试标签页"""
        # 创建文本浏览器
        text_browser = QTextBrowser()
        text_browser.setHtml("""
        <h1>帮助文档测试</h1>
        <p>这是一个测试文档，用于验证打印功能。</p>
        <h2>测试内容</h2>
        <ul>
            <li>打印功能测试</li>
            <li>工具栏功能测试</li>
            <li>文档显示测试</li>
        </ul>
        <h2>操作步骤</h2>
        <ol>
            <li>点击工具栏上的"打印"按钮</li>
            <li>在打印对话框中选择打印机</li>
            <li>点击"打印"按钮执行打印</li>
        </ol>
        """)
        
        # 添加到标签页
        tab = QWidget()
        tab_layout = QVBoxLayout(tab)
        tab_layout.addWidget(text_browser)
        self.tab_widget.addTab(tab, "测试文档")
    
    def _create_toolbar(self):
        """创建工具栏"""
        toolbar = self.addToolBar("帮助工具栏")
        
        # 添加打印动作
        print_action = QAction("打印", self)
        print_action.setStatusTip("打印当前帮助文档")
        print_action.triggered.connect(self._print_current_document)
        toolbar.addAction(print_action)
    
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

class TestMainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("HelpDocumentationWindow 打印功能测试")
        self.setGeometry(100, 100, 400, 200)
        
        # 创建中心部件
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        layout = QVBoxLayout(central_widget)
        
        # 添加测试按钮
        self.test_button = QPushButton("打开帮助文档窗口并测试打印")
        self.test_button.clicked.connect(self.open_help_window)
        layout.addWidget(self.test_button)
        
        # 初始化帮助窗口
        self.help_window = None
    
    def open_help_window(self):
        """打开帮助文档窗口"""
        try:
            if self.help_window is None:
                self.help_window = StandaloneHelpDocumentationWindow(self)
            self.help_window.show()
            self.help_window.raise_()
            self.help_window.activateWindow()
            
            # 提示用户如何测试打印功能
            QMessageBox.information(
                self, 
                "打印功能测试", 
                "帮助文档窗口已打开。\n\n"
                "请按照以下步骤测试打印功能：\n"
                "1. 在帮助窗口中选择任意标签页\n"
                "2. 点击工具栏上的'打印'按钮\n"
                "3. 在弹出的打印对话框中选择打印机并点击'打印'\n"
                "4. 检查是否能正常打印文档内容"
            )
        except Exception as e:
            QMessageBox.critical(self, "错误", f"打开帮助窗口时出错: {str(e)}")

if __name__ == "__main__":
    app = QApplication(sys.argv)
    
    window = TestMainWindow()
    window.show()
    sys.exit(app.exec_())