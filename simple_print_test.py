#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
简单的打印功能测试脚本
"""

import sys
from PyQt5.QtWidgets import QApplication, QWidget, QVBoxLayout, QPushButton, QMessageBox
from PyQt5.QtPrintSupport import QPrinter, QPrintDialog

class PrintTestWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("简单打印测试")
        self.setGeometry(300, 300, 300, 200)
        
        layout = QVBoxLayout()
        
        self.print_button = QPushButton("测试打印对话框")
        self.print_button.clicked.connect(self.test_print_dialog)
        
        layout.addWidget(self.print_button)
        self.setLayout(layout)
    
    def test_print_dialog(self):
        """测试打印对话框是否能正常显示"""
        try:
            printer = QPrinter(QPrinter.HighResolution)
            print_dialog = QPrintDialog(printer, self)
            
            # 这里我们只测试对话框能否正常显示
            result = print_dialog.exec_()
            if result == QPrintDialog.Accepted:
                QMessageBox.information(self, "成功", "打印对话框显示正常，并且用户点击了打印")
            else:
                QMessageBox.information(self, "信息", "打印对话框显示正常，用户取消了打印")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"测试过程中发生错误: {str(e)}")

if __name__ == "__main__":
    app = QApplication(sys.argv)
    widget = PrintTestWidget()
    widget.show()
    sys.exit(app.exec_())