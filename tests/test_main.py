"""main.py の失敗時の動きのテスト。大学のサイト・Google・通知はすべて偽物に差し替える。

実行：python -m unittest discover tests
"""

import os
import unittest
from pathlib import Path
from unittest import mock

import main
from calendar_sync import AuthError
from webclass import LoginError

from tests.test_calendar_sync import FakeCalendar

FIXTURES = Path(__file__).parent / "fixtures"
ENV = {"PORTAL_LOGIN_ID": "dummy-id", "PORTAL_PASSWORD": "dummy-pass", "GOOGLE_CALENDAR_ID": "cal-id"}


class MainFailureTest(unittest.TestCase):
    def setUp(self):
        self.cal = FakeCalendar()
        patches = [
            mock.patch.dict(os.environ, ENV),
            mock.patch.object(main, "load_dotenv"),
            mock.patch.object(main, "setup_logging", return_value=mock.Mock()),
            mock.patch.object(main, "show_pending_notices"),
            mock.patch.object(main, "connect", return_value=self.cal),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        notify_patch = mock.patch.object(main, "notify")
        self.notify = notify_patch.start()
        self.addCleanup(notify_patch.stop)

    def failure_events(self):
        return [e for e in self.cal.active() if e["summary"] == "⚠課題の取得に失敗"]

    def test_ログインに失敗すると失敗の予定が1件入り終了コード1になる(self):
        with mock.patch.object(main, "download_csv", side_effect=LoginError("ログインに失敗しました")):
            self.assertEqual(main.main([]), 1)
        self.assertEqual(len(self.failure_events()), 1)
        self.assertIn("ログインに失敗しました", self.failure_events()[0]["description"])

    def test_同じ日に2回ログインに失敗しても失敗の予定は1件(self):
        with mock.patch.object(main, "download_csv", side_effect=LoginError("ログインに失敗しました")):
            main.main([])
            main.main([])
        self.assertEqual(len(self.failure_events()), 1)

    def test_CSVの列名が見つからないときも失敗の予定が入る(self):
        self.assertEqual(main.main(["--csv", str(FIXTURES / "dashboard_no_header.csv")]), 1)
        self.assertEqual(len(self.failure_events()), 1)

    def test_画面の構造が変わって思わぬエラーが出ても失敗の予定が入る(self):
        with mock.patch.object(main, "download_csv", side_effect=TimeoutError("要素が見つからない")):
            self.assertEqual(main.main([]), 1)
        self.assertEqual(len(self.failure_events()), 1)

    def test_失敗したときの画面の場所がログに書かれる(self):
        error = TimeoutError("ポップアップが重なって押せない")
        error.screenshot = Path(main.__file__).parent / "logs" / "failure.png"
        with mock.patch.object(main, "download_csv", side_effect=error):
            self.assertEqual(main.main([]), 1)
        logged = [c.args[0] for c in main.setup_logging.return_value.error.call_args_list]
        self.assertIn("失敗したときの画面のスクリーンショット：logs/failure.png", logged)
        self.assertEqual(len(self.failure_events()), 1)

    def test_画面を撮れなかったときはスクリーンショットの行を書かない(self):
        with mock.patch.object(main, "download_csv", side_effect=TimeoutError("要素が見つからない")):
            main.main([])
        logged = [c.args[0] for c in main.setup_logging.return_value.error.call_args_list]
        self.assertFalse([m for m in logged if "スクリーンショット" in m])

    def test_Googleの認証切れなら通知を出し大学のサイトにはアクセスしない(self):
        with mock.patch.object(main, "connect", side_effect=AuthError("token.json がない")), \
             mock.patch.object(main, "download_csv") as download:
            self.assertEqual(main.main([]), 1)
        self.notify.assert_called_once_with(main.AUTH_NOTICE)
        download.assert_not_called()

    def test_成功したら終了コード0で失敗の予定は入らない(self):
        self.assertEqual(main.main(["--csv", str(FIXTURES / "dashboard_sample.csv")]), 0)
        self.assertEqual(self.failure_events(), [])
        self.notify.assert_not_called()


if __name__ == "__main__":
    unittest.main()
