#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
最终测试打印功能的脚本
"""

import sys
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QTextBrowser, 
    QVBoxLayout, QWidget, QPushButton, QMessageBox
)
from PyQt5.QtPrintSupport import QPrinter, QPrintDialog

class SimplePrintTestWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("打印功能测试")
        self.setGeometry(200, 200, 800, 600)
        
        # 创建中心部件
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        layout = QVBoxLayout(central_widget)
        
        # 创建文本浏览器并添加一些测试内容
        self.text_browser = QTextBrowser()
        self.text_browser.setHtml("""
        <h1>打印功能测试文档</h1>
        <p>这是用于测试打印功能的示例文档。</p>
        <h2>测试说明</h2>
        <p>点击下方的"打印"按钮来测试打印功能。</p>
        <h2>功能列表</h2>
        <ul>
            <li>打印对话框显示</li>
            <li>打印机选择</li>
            <li>文档打印</li>
        </ul>
        """)
        
        # 创建打印按钮
        self.print_button = QPushButton("打印")
        self.print_button.clicked.connect(self.test_print)
        
        # 添加到布局
        layout.addWidget(self.text_browser)
        layout.addWidget(self.print_button)
    
    def test_print(self):
        """测试打印功能"""
        try:
            # 创建打印机对象
            printer = QPrinter(QPrinter.HighResolution)
            
            # 创建打印对话框
            print_dialog = QPrintDialog(printer, self)
            
            # 显示打印对话框
            if print_dialog.exec_() == QPrintDialog.Accepted:
                # 执行打印
                self.text_browser.print(printer)
                QMessageBox.information(self, "成功", "文档已发送到打印机")
            else:
                QMessageBox.information(self, "取消", "打印操作已取消")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"打印过程中发生错误: {str(e)}")

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = SimplePrintTestWindow()
    window.show()
    sys.exit(app.exec_())