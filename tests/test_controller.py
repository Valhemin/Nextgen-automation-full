import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, patch

from src.controllers.control_auto_profile import ControlAutoProfile


class ControllerTests(unittest.IsolatedAsyncioTestCase):
    async def test_stop_cancels_and_awaits_only_owned_tasks(self):
        control = ControlAutoProfile(Mock())
        control.main_window.table_list_profiles.rowCount.return_value = 0
        control.main_window.table_list_auto.rowCount.return_value = 0
        unrelated = asyncio.create_task(asyncio.sleep(60))
        owned = asyncio.create_task(asyncio.sleep(60))
        control.running_tasks_sync.append(owned)
        try:
            await control.handle_click_stop_auto(close_all=True)
            self.assertTrue(owned.cancelled())
            self.assertFalse(unrelated.done())
        finally:
            unrelated.cancel()
            owned.cancel()
            await asyncio.gather(unrelated, owned, return_exceptions=True)

    async def test_failed_start_does_not_run_followup(self):
        control = ControlAutoProfile(Mock())
        control.profiles_selected = [{"id": "a", "name": "one"}]
        control.semaphore = asyncio.Semaphore(1)
        with patch.object(control, "run_sync_tasks", AsyncMock(return_value=False)), \
             patch.object(control, "manage_async_task", AsyncMock()) as followup, \
             patch("src.controllers.control_auto_profile.FileManager"), self.assertLogs(level="WARNING"):
            await control.run_profiles_for_auto({"id": "test", "ready_run": True, "run_async": True})
        followup.assert_not_awaited()

    async def test_completed_task_does_not_keep_monitor_running(self):
        control = ControlAutoProfile(Mock())
        task = asyncio.create_task(asyncio.sleep(0))
        control.running_tasks_async.append(("test", "a", task))
        await asyncio.wait_for(control.monitor_async_errors(), timeout=0.2)
        self.assertFalse(control.running_tasks_async)
