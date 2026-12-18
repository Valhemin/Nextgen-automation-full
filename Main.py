import sys
import os
import logging
import webbrowser
import asyncio
from urllib.parse import urlsplit

import requests
from dotenv import dotenv_values
from qasync import QEventLoop, asyncClose, asyncSlot
from platform import system
from subprocess import Popen
from PySide6.QtCore import Qt, QDateTime
from PySide6.QtWidgets import QApplication, QMainWindow, QLabel, QVBoxLayout, QWidget, QHeaderView, QLineEdit, QPushButton, QHBoxLayout
from PySide6.QtGui import QMovie

from src.ui import Ui_MyMainWindow
from src.controllers import ControlGenerate, ControlProfile, ControlAuto, ControlAutoProfile, ControlCommon


class SplashScreen(QWidget):
    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        self.setWindowTitle('NextGen Automation Software')
        self.setFixedSize(400, 200)

        layout = QVBoxLayout()
        
        self.title_label = QLabel("NextGen Automation Software")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_label.setStyleSheet("font-size: 24px; font-weight: bold;")
        layout.addWidget(self.title_label)

        self.license_layout = QHBoxLayout()
        
        settings = dotenv_values(os.path.join(os.path.dirname(__file__), ".env"))
        self.license_url = os.getenv("LICENSE_CHECK_URL", settings.get("LICENSE_CHECK_URL") or "").strip()
        self.license_input = QLineEdit()
        self.license_input.setEchoMode(QLineEdit.Password)
        self.license_input.setPlaceholderText("Enter License Key")
        self.license_layout.addWidget(self.license_input)

        self.check_button = QPushButton("Check")
        self.check_button.clicked.connect(self.check_license)
        self.license_layout.addWidget(self.check_button)
        
        self.state_license = QLabel()
        self.state_license.setStyleSheet("font-size: 12px; color: red;")
        layout.addWidget(self.state_license)

        layout.addLayout(self.license_layout)

        self.spinner_label = QLabel()
        layout.addWidget(self.spinner_label, alignment=Qt.AlignmentFlag.AlignCenter)
        movie = QMovie("giphy.gif")  
        self.spinner_label.setMovie(movie)
        movie.start()
        self.spinner_label.setVisible(False) 

        self.link_label = QLabel("Click here for support")
        self.link_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.link_label.mousePressEvent = lambda event: self.open_browser_support()
        layout.addWidget(self.link_label)

        self.setLayout(layout)
        if not self.license_url:
            logging.info("Local mode: LICENSE_CHECK_URL is not configured")
            self.show_spinner(True)
            asyncio.ensure_future(self.initialize_controllers_and_open_main())

    def open_browser_support(self):
        webbrowser.open('https://discord.gg/5K7vHxFt')

    @asyncSlot()
    async def check_license(self):
        if not self.check_button.isEnabled():
            return
        key = self.license_input.text().strip()
        if not key:
            self.state_license.setText("Enter a license key")
            return
        self.show_spinner(True)
        valid = await asyncio.to_thread(self.validate_license, key)
        if not self.isVisible():
            return
        if valid:
            self.license_input.clear()
            await self.initialize_controllers_and_open_main()
        else:
            self.show_spinner(False)
            self.state_license.setText("License invalid or service unavailable")

    def validate_license(self, license_key: str) -> bool:
        try:
            endpoint = urlsplit(self.license_url)
            local = endpoint.hostname in {"localhost", "127.0.0.1", "::1"}
            if endpoint.scheme != "https" and not (local and endpoint.scheme == "http"):
                return False
            response = requests.get(
                self.license_url,
                json={"license_key": license_key},
                timeout=(3, 8),
                allow_redirects=False,
            )
            if response.status_code != 200:
                return False
            payload = response.json()
            if not isinstance(payload, dict) or type(payload.get("EC")) is not int:
                return False
            record = payload.get("DT")
            return payload["EC"] == 0 and isinstance(record, dict) and record.get("active") is True
        except (ValueError, requests.RequestException):
            return False

    def show_spinner(self, show: bool):
        self.license_input.setVisible(not show)
        self.check_button.setEnabled(not show)
        self.check_button.setVisible(not show)
        self.state_license.clear()
        self.spinner_label.setVisible(show)
        self.spinner_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

    async def initialize_controllers_and_open_main(self):
        self.main_window.initialize_ui()
        self.main_window.initialize_controllers()
        self.main_window.show()
        self.close()
        
    
class MyMainWindow(QMainWindow, Ui_MyMainWindow):
    def __init__(self):
        super().__init__()
        self.setupUi(self)

    def initialize_ui(self):
        self.setWindowTitle('NextGen Automation Software')
        
        fixed_column_index = 0
        self.table_list_auto.setColumnWidth(fixed_column_index, 40)
        self.table_list_profiles.setColumnWidth(fixed_column_index, 40)

        # Lấy số lượng cột tự động
        num_columns_table_auto = self.table_list_auto.columnCount()
        num_columns_table_profile = self.table_list_profiles.columnCount()

        # Đặt các cột còn lại tự động điều chỉnh kích thước
        for i in range(num_columns_table_auto):
            if i != fixed_column_index:
                self.table_list_auto.horizontalHeader().setSectionResizeMode(i, QHeaderView.Stretch)
        for i in range(num_columns_table_profile):
            if i != fixed_column_index:
                self.table_list_profiles.horizontalHeader().setSectionResizeMode(i, QHeaderView.Stretch)

        # Disable some elements
        self.btn_stop_auto.setEnabled(False)
        
        # Connect button
        self.lb_lien_he_ho_tro.mousePressEvent = lambda event: self.handle_open_browser_support()
        self.btn_file_data_out.clicked.connect(self.handle_open_file_output)
        
        self.in_date_time_run.setDateTime(QDateTime.currentDateTime())
        
        # Auto Create folder when load app
        folders = ["data"]
        current_directory = os.getcwd()
        for folder in folders:
            if not os.path.exists(os.path.join(current_directory, folder)):
                os.makedirs(folder)
                
    def initialize_controllers(self):
        # Cấu hình cơ bản cho logging
        logging.basicConfig(
            level=logging.INFO,  # Cấp độ log (DEBUG, INFO, WARNING, ERROR, CRITICAL)
            format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',  # Định dạng log
            datefmt='%d-%m-%Y %H:%M:%S',  # Định dạng thời gian
            handlers=[
                logging.StreamHandler(),  # Ghi log ra console
                logging.FileHandler(os.path.join(os.getcwd(), 'data', '.app.log'), mode='a', encoding='utf-8')  # Ghi log ra file (append mode)
            ]
        )
        self.control_generate = ControlGenerate(self)
        self.control_profiles = ControlProfile(self)
        self.control_auto = ControlAuto(self)
        self.control_auto_profile = ControlAutoProfile(self)
        self.control_common = ControlCommon(self, control_auto_profile=self.control_auto_profile)
        
    def handle_open_browser_support(self):
        webbrowser.open('https://discord.gg/5K7vHxFt')
        
    def handle_open_file_output(self):
        folder_path = os.path.join(os.getcwd(), 'data')        
        if system() == "Windows":
            os.startfile(folder_path)
        elif system() == "Darwin":  # MacOS
            Popen(["open", folder_path])

    @asyncClose
    async def closeEvent(self, event):
        if hasattr(self, "control_common"):
            await self.control_common.close_all_thread()
            self.control_common.save_config_on_exit()
        event.accept()

class MyNextTeam:
    def __init__(self):
        self.app = QApplication(sys.argv)
        # Create a QEventLoop for asyncio integration
        self.loop = QEventLoop(self.app)
        asyncio.set_event_loop(self.loop)
        
        self.main_window = MyMainWindow()
        self.main_window.hide()
        self.splash_screen = SplashScreen(self.main_window)
        self.splash_screen.show()

        self.initialize_app()

    def initialize_app(self):        
        try:
            self.loop.run_forever()
        except Exception as e:
            logging.error(f"Unexpected error: {e}", exc_info=True)
        finally:
            self.loop.close()

if __name__ == "__main__":
    app_instance = MyNextTeam()
    sys.exit(app_instance.app.exec())
