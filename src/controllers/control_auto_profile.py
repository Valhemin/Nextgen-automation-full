import asyncio
import logging
from qasync import asyncSlot
from PySide6.QtWidgets import QMessageBox, QCheckBox
from src.apis import GPMLoginAPI
from src.utils import GlobalVariableManager, FileManager, BrowserManager
from src.auto import AutoMainSync, AutoMainAsync

class ControlAutoProfile:
    _instance = None

    def __new__(cls, *args, **kwargs):
        if not cls._instance:
            cls._instance = object.__new__(cls)
        return cls._instance
    
    def __init__(self, main_window):
        self.main_window = main_window
        self.profiles_selected = []
        self.auto_selected = []
        self._run_task = None
        self.global_variable = GlobalVariableManager()
        self.browser_manager = BrowserManager()
        self.gpm_api = None
        self.semaphore = None
        self.is_export_query_id = None
        self.is_hidden_browser = None

        self.main_window.btn_run_auto.clicked.connect(self.handle_click_run_auto)
        self.main_window.btn_stop_auto.clicked.connect(self._stop_clicked)
        
        self.window_configurations = {}
        self.async_retry_list = []  # Danh sách lưu các profile và auto gặp lỗi async
        self.running_tasks_sync = []  # Danh sách lưu các task đang chạy theo [auto_id, profile_id, task]
        self.running_tasks_async = []  # Danh sách lưu các task đang chạy theo [auto_id, profile_id, task]
    
    @asyncSlot() 
    async def handle_click_run_auto(self):
        """Bắt đầu quá trình chạy auto khi nhấn nút 'Run Auto'"""
        if self._run_task is not None:
            return
        self.profiles_selected = self.global_variable.get_global_profiles_selected().copy()
        self.auto_selected = self.global_variable.get_global_auto_selected().copy()
        if not self.profiles_selected or not self.auto_selected:
            QMessageBox.warning(self.main_window, "Thiếu lựa chọn", "Hãy chọn profile và tác vụ.")
            return
        value = self.main_window.in_max_threads.text().strip() or "5"
        if not value.isdecimal() or int(value) < 1:
            QMessageBox.warning(self.main_window, "Số luồng", "Số luồng phải là số nguyên dương.")
            return
        max_workers = min(int(value), len(self.profiles_selected))
        self.semaphore = asyncio.Semaphore(max_workers)
        self.is_export_query_id = self.main_window.cb_export_query_id.isChecked()
        self.is_hidden_browser = self.main_window.cb_hidden_browser.isChecked()
        self.gpm_api = GPMLoginAPI(self.main_window.control_profiles.api_url)
        self.handle_ui(False)
        self.main_window.btn_stop_auto.setEnabled(True)
        try:
            layout = self.browser_manager.calculate_window_layout(
                profiles_selected=self.profiles_selected, max_workers=max_workers
            )
            self.window_configurations = {item["id"]: item for item in layout}
            self._run_task = asyncio.create_task(self.run_all_autos())
            await self._run_task
        except asyncio.CancelledError:
            logging.info("Automation stopped")
        except Exception as exc:
            logging.exception("Automation failed")
            QMessageBox.warning(self.main_window, "Error", str(exc))
        finally:
            self._run_task = None
            self.async_retry_list.clear()
            self.running_tasks_sync.clear()
            self.running_tasks_async.clear()
            self.main_window.btn_stop_auto.setEnabled(False)
            self.handle_ui(True)

    @asyncSlot()
    async def _stop_clicked(self):
        await self.handle_click_stop_auto()

    async def handle_click_stop_auto(self, close_all=False):
        self.main_window.btn_stop_auto.setEnabled(False)
        # Cancelling the parent also stops queued profiles and later scripts.
        if self._run_task is not None:
            if not self._run_task.cancelling():
                self._run_task.cancel()
            await asyncio.gather(self._run_task, return_exceptions=True)

        pending = list(self.running_tasks_sync)
        pending.extend(task for _, _, task in self.running_tasks_async)
        for task in pending:
            if not task.done() and not task.cancelling():
                task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        self.running_tasks_sync.clear()
        self.running_tasks_async.clear()

    async def run_all_autos(self):
        for auto in self.auto_selected:
            await self.run_profiles_for_auto(auto)
        if self.async_retry_list:
            await self.retry_failed_profiles()
        await self.monitor_async_errors()

    async def run_profiles_for_auto(self, auto: any):
        """Chạy danh sách các profile với auto hiện tại"""
        auto_id = auto.get("id")
        ready_run = auto.get("ready_run", False)
        run_async = auto.get("run_async", False)
        
        if not ready_run:
            logging.info(f"Auto {auto_id} is not ready to run.")
            return
        
        # Chạy các task sync với giới hạn
        sync_tasks = [
            asyncio.create_task(self.run_task_with_limit(lambda profile=profile, auto=auto: self.run_sync_tasks(profile=profile, auto=auto)))
            for profile in self.profiles_selected
        ]
        
        self.running_tasks_sync.extend(sync_tasks)
        try:
            results = await asyncio.gather(*sync_tasks, return_exceptions=True)
        finally:
            self.running_tasks_sync.clear()

        for result, profile in zip(results, self.profiles_selected):
            if isinstance(result, BaseException) or not result:
                logging.warning("Task %s did not complete for profile %s", auto_id, profile.get("name"))
                continue
            if run_async:
                await self.manage_async_task(auto, profile)

        # Append data vào file khi task sync thành công
        FileManager().append_data_to_file_data()
        if self.is_export_query_id:
            FileManager().append_data_query_id_to_file(filename=auto_id)

    async def run_sync_tasks(self, profile: any, auto: any):
        """Chạy các hàm đồng bộ cho một profile với auto, sử dụng ThreadPoolExecutor."""
        profile_id = profile.get("id")
        profile_name = profile.get("name")
        auto_id = auto.get("id")
        logging.info(f"Running sync task for profile {profile_name} in auto - {auto_id}")
        window_config = self.window_configurations.get(profile_id)

        start = asyncio.create_task(asyncio.to_thread(
            self.gpm_api.start,
            profileId=profile_id,
            isOneProfile=len(self.profiles_selected) == 1,
            runHideUi=self.is_hidden_browser,
            winPos=window_config["winPos"],
            winScale=window_config["winScale"],
            winSize=window_config["winSize"],
        ))
        try:
            driver = await asyncio.shield(start)
        except asyncio.CancelledError:
            # A blocking GPM request cannot be cancelled once the worker has started.
            if await start:
                await asyncio.to_thread(self.gpm_api.stop, profile_id)
            raise
        if not driver:
            return False

        try:
            task = AutoMainSync(profile=profile, auto=auto, driver=driver, is_export_query_id=self.is_export_query_id)
            return await asyncio.to_thread(task.process_sync_task)
        finally:
            await asyncio.to_thread(self.gpm_api.stop, profile_id)

    async def handle_async_with_retry(self, profile: any, auto: any):
        """Xử lý retry cho hàm bất đồng bộ"""
        profile_id = profile.get("id")
        profile_name = profile.get("name")
        auto_id = auto.get("id")

        try:
            logging.info(f"Running async task for profile {profile_name} in auto - {auto_id}")
            data_auto_profile = FileManager().get_data_from_file_data_by_profile_and_auto_id(profile_id, auto_id)
            await AutoMainAsync(profile=profile, auto=auto, data_auto_profile=data_auto_profile).process_async_task()
            await asyncio.sleep(0)
        except asyncio.CancelledError:
            logging.info(f"Async task for profile {profile_name} in auto - {auto_id} was canceled.")
            return  # Kết thúc ngay lập tức sau khi bị hủy
        except Exception as e:
            logging.error(f"Async task error for profile {profile_name} in auto - {auto_id}. Error: {e}", exc_info=True)
            self.async_retry_list.append((profile, auto))
    
    async def retry_failed_profiles(self):
        tasks_retry = [
            asyncio.create_task(self.run_task_with_limit(lambda profile=profile, auto=auto: self.retry_single_profile(profile, auto)))
            for profile, auto in self.async_retry_list
        ]
        await asyncio.gather(*tasks_retry, return_exceptions=True)
        self.async_retry_list.clear()

    async def monitor_async_errors(self):
        """Theo dõi các task async để phát hiện và xử lý lỗi"""
        tasks = [task for _, _, task in self.running_tasks_async]
        try:
            await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            self.running_tasks_async.clear()

    async def run_task_with_limit(self, process):
        async with self.semaphore:
            return await process()

    async def manage_async_task(self, auto: any, profile: any):
        """Quản lý các task async và đảm bảo không có task nào bị chạy trùng lặp"""
        auto_id = auto.get("id")
        profile_id = profile.get("id")
        profile_name = profile.get("name")

        # Kiểm tra xem task async nào cho profile_id và auto_id đã chạy hay chưa
        existing_task = next((task for a, p, task in self.running_tasks_async if a == auto_id and p == profile_id), None)

        # Nếu đã có task đang chạy thì hủy nó
        if existing_task:
            logging.info(f"Canceling running task for profile {profile_name} in auto - {auto_id}")
            existing_task.cancel()

        # Tạo task mới cho profile
        new_task = asyncio.create_task(self.handle_async_with_retry(profile, auto))

        # Cập nhật danh sách task
        self.running_tasks_async = [t for t in self.running_tasks_async if not (t[0] == auto_id and t[1] == profile_id)]
        self.running_tasks_async.append((auto_id, profile_id, new_task))

        await asyncio.gather(new_task, return_exceptions=True)
        await asyncio.sleep(0)
        
        
    async def retry_single_profile(self, profile: any, auto: any):
        """Hàm retry cho từng profile"""
        profile_name = profile.get("name")
        auto_id = auto.get("id")
        logging.info(f"Retrying failed profile {profile_name} in auto - {auto_id}")
        
        # Chạy lại task sync trước khi chạy task async
        sync_success = await self.run_sync_tasks(profile, auto)
        await asyncio.sleep(0)

        if sync_success:
            FileManager().append_data_to_file_data()
            if self.is_export_query_id:
                FileManager().append_data_query_id_to_file(filename=auto['id'], is_append=True)
            task = asyncio.create_task(self.handle_async_with_retry(profile, auto))
            self.running_tasks_async.append((auto['id'], profile['id'], task))
            await asyncio.gather(task, return_exceptions=True)
            
    def handle_ui(self, state: bool):
        # Disable buttons and tables
        self.main_window.in_max_threads.setEnabled(state)
        self.main_window.cb_export_query_id.setEnabled(state)
        self.main_window.btn_reload_profiles.setEnabled(state)
        self.main_window.btn_run_auto.setEnabled(state)
        self.main_window.btn_select_all_profiles.setEnabled(state)
        self.main_window.btn_select_all_auto.setEnabled(state)
        
        # Disable checkbox
        for row in range(self.main_window.table_list_profiles.rowCount()):
            widget = self.main_window.table_list_profiles.cellWidget(row, 0)
            if widget:
                checkbox = widget.findChild(QCheckBox)
                checkbox.setEnabled(state)
                
        for row in range(self.main_window.table_list_auto.rowCount()):
            widget = self.main_window.table_list_auto.cellWidget(row, 0)
            if widget:
                checkbox = widget.findChild(QCheckBox)
                checkbox.setEnabled(state)