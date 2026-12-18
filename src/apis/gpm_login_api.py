import requests
import logging
from threading import Lock
from typing import TypedDict, Union, Literal, NotRequired
from .undetect_chrome_driver_api import UndetectChromeDriver


class ResOpenProfileData(TypedDict):
    driver: UndetectChromeDriver
   
class ResponseGetProfilesData(TypedDict):
    id: str
    name: str
    raw_proxy: str
    browser_type: str
    browser_version: str
    group_id: str
    profile_path: str
    note: str
    created_at: str

class ResponseGetGroupsData(TypedDict):
    id: int
    name: str
    sort: int
    created_by: int
    created_at: str
    updated_at: str

class NewProfileData(TypedDict):
    profile_name: str
    group_id: NotRequired[int]
    raw_proxy: NotRequired[str]
    startup_urls: NotRequired[str]
    note: NotRequired[str]
    color: NotRequired[str]
    user_agent: NotRequired[Union[Literal['auto'], str]]


class GPMLoginAPI:
    API_START_PATH = "/api/v3/profiles/start"
    API_STOP_PATH = "/api/v3/profiles/close"
    API_GET_PROFILES = "/api/v3/profiles"
    API_GET_GROUPS = "/api/v3/groups"
    API_UPDATE_PROFILE = "/api/v3/profiles/update"
    
    def __init__(self, apiUrl: str = 'http://127.0.0.1:19995'):
        self._drivers = {}
        self._busy = set()
        self._lock = Lock()
        self._apiUrl = apiUrl

    def start(self, profileId: str, isOneProfile: bool = False, runHideUi: bool = False,
              addinationArgs: str = '', winScale: float = 0.8, winPos: str = '0,0',
              winSize: str = '400,500') -> UndetectChromeDriver | None:
        with self._lock:
            if profileId in self._drivers or profileId in self._busy:
                return None
            self._busy.add(profileId)

        base_url = self._apiUrl
        driver = None
        opened = False
        ready = False
        try:
            params = {
                "win_scale": 1 if isOneProfile else winScale,
                "win_pos": winPos,
                "win_size": "1200,1200" if isOneProfile else winSize,
            }
            if addinationArgs:
                params["addination_args"] = addinationArgs
            response = requests.get(
                f"{base_url}{self.API_START_PATH}/{profileId}", params=params, timeout=(5, 60)
            )
            response.raise_for_status()
            result = response.json()
            if not result.get("success"):
                logging.warning("GPM could not start profile %s", profileId)
                return None
            opened = True
            data = result["data"]
            driver = UndetectChromeDriver(
                driverPath=data["driver_path"],
                remoteDebugAddress=data["remote_debugging_address"],
                runHideUi=runHideUi,
            )
            driver.GetByGpm("https://www.google.com/")
            ready = True
            return driver
        except Exception:
            logging.exception("Failed to start profile %s", profileId)
            if opened:
                try:
                    self._close(profileId, base_url, driver)
                except Exception:
                    logging.exception("Failed to roll back profile %s", profileId)
            return None
        finally:
            with self._lock:
                if ready:
                    self._drivers[profileId] = (base_url, driver)
                self._busy.discard(profileId)

    def _close(self, profile_id, base_url, driver):
        try:
            requests.get(f"{base_url}{self.API_STOP_PATH}/{profile_id}", timeout=(5, 15)).raise_for_status()
        finally:
            if driver is not None:
                driver.quit()

    def stop(self, profileId: str):
        with self._lock:
            session = self._drivers.pop(profileId, None)
            if session is None:
                return
            self._busy.add(profileId)
        try:
            self._close(profileId, *session)
        finally:
            with self._lock:
                self._busy.discard(profileId)

    def get_profiles(self, groupId: int = 1, sort: Literal[0,1,2,3] = 2, newApiUrl: str = None) -> ResponseGetProfilesData:
        try:
            if newApiUrl:
                self._apiUrl = newApiUrl
            url = f"{self._apiUrl}{self.API_GET_PROFILES}?group_id={groupId}&sort={sort}&per_page=100000"
            resp = requests.get(url, timeout=(5, 15)).json()
            if(resp != None):
                success = bool(resp['success'])
                if(success):
                    return resp['data']
            return []
        except Exception as e:
            print(f"Lỗi khi lấy profiles: {e}")
            return []
    
    def get_groups(self) -> ResponseGetGroupsData:
        try:
            url = f"{self._apiUrl}{self.API_GET_GROUPS}"
            resp = requests.get(url, timeout=(5, 15)).json()
            if(resp != None):
                success = bool(resp['success'])
                if(success):
                    return resp['data']
            return []
        except Exception as e:
            print(f"Lỗi khi lấy groups: {e}")
            return []

    def update_profile(self, profileId: str, newData: NewProfileData):
        try:
            url = f"{self._apiUrl}{self.API_UPDATE_PROFILE}/{profileId}"
            requests.post(url, json=newData, timeout=(5, 15))
        except Exception as e:
            print(f"Lỗi khi update profile {profileId}: {e}")
            return None