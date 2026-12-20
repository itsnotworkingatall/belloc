"""game_running на Linux: гульню Steam пазнаём па reaper SteamLaunch AppId=<appid> у /proc."""
import os
import subprocess
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))

from belloc.install import process  # noqa: E402
from belloc.install.process import game_running  # noqa: E402


class PlatformTest(unittest.TestCase):
    """На любой АС: /proc чытаецца толькі на Linux, і яго адсутнасць не валіць лаўнчар."""

    def test_macos_does_not_read_proc(self):
        with mock.patch.object(process.sys, "platform", "darwin"), \
                mock.patch.object(process.os, "listdir") as listdir, \
                mock.patch.object(process.subprocess, "run") as run:
            self.assertFalse(game_running("Game.exe", "/games/x", 424242))
        listdir.assert_not_called()
        run.assert_not_called()

    def test_linux_without_proc(self):
        with mock.patch.object(process.sys, "platform", "linux"), \
                mock.patch.object(process.os, "listdir", side_effect=FileNotFoundError("/proc")):
            self.assertFalse(game_running("Game.exe", "/games/x", 424242))


@unittest.skipUnless(sys.platform == "linux", "/proc — толькі Linux")
class SteamLaunchTest(unittest.TestCase):
    def test_appid(self):
        # як reaper: ... SteamLaunch AppId=<appid> -- <гульня>
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)",
                              "SteamLaunch", "AppId=424242", "--", "Game.exe"])
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        self.assertTrue(game_running("Game.exe", "/games/x", 424242))
        self.assertFalse(game_running("Game.exe", "/games/x", 4242420))   # не прэфікс
        self.assertFalse(game_running("Game.exe", "/games/x", None))       # без appid не ведаем
        p.kill()
        p.wait()
        self.assertFalse(game_running("Game.exe", "/games/x", 424242))


if __name__ == "__main__":
    unittest.main()
