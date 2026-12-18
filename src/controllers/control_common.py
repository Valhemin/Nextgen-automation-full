from src.utils import GlobalVariableManager, FileManager

"""Control Common module"""
class ControlCommon:
    _instance = None

    def __new__(cls, *args, **kwargs):
        if not cls._instance:
            cls._instance = object.__new__(cls)
        return cls._instance
    
    def __init__(self, main_window: any, control_auto_profile: any) -> None:
        self.main_window = main_window
        self.control_auto_profile = control_auto_profile
        self.load_config_data()

    def load_config_data(self) -> None:
        config_data = FileManager().load_data_from_config_folder()

        if config_data:
            GlobalVariableManager().update_global_config_common(config_data)

    def save_config_on_exit(self):
        config = GlobalVariableManager().get_global_config_common()
        if config:
            FileManager().save_data_to_config_folder(config)

    async def close_all_thread(self):
        await self.control_auto_profile.handle_click_stop_auto(close_all=True)
