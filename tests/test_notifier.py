"""notifier.py のテスト。実際の通知は出さず、偽物に差し替える。

実行：python -m unittest discover tests
"""

import io
import logging
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import notifier

SECRET = "dummy-pass-123"


class MaskingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log_path = Path(tmp.name) / "logs" / "main.log"
        self.logger = notifier.setup_logging([SECRET], self.log_path)
        self.addCleanup(self._close_handlers)
        # 画面への出力はテストの表示を汚さないよう捨てる
        for handler in self.logger.handlers:
            if not isinstance(handler, logging.FileHandler):
                handler.setStream(io.StringIO())

    def _close_handlers(self):
        for handler in list(self.logger.handlers):
            handler.close()
            self.logger.removeHandler(handler)

    def read_log(self):
        for handler in self.logger.handlers:
            handler.flush()
        return self.log_path.read_text(encoding="utf-8")

    def test_ログの本文のパスワードは伏せられる(self):
        self.logger.info(f"入力した値：{SECRET}")
        log = self.read_log()
        self.assertNotIn(SECRET, log)
        self.assertIn("入力した値：***", log)

    def test_エラーの詳細に含まれるパスワードも伏せられる(self):
        try:
            raise RuntimeError(f'fill("{SECRET}") に失敗')
        except RuntimeError:
            self.logger.exception("失敗")
        log = self.read_log()
        self.assertNotIn(SECRET, log)
        self.assertIn("Traceback", log)


class NotifyTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pending = Path(tmp.name) / "pending_notices.txt"
        self.now = datetime(2026, 12, 10, 0, 0)

    def test_ログオン中なら通知を出し未通知は残さない(self):
        with mock.patch.object(notifier, "_is_interactive", return_value=True), \
             mock.patch.object(notifier, "_show_toast", return_value=True) as toast:
            self.assertTrue(notifier.notify("認証切れ", self.now, self.pending))
        toast.assert_called_once()
        self.assertFalse(self.pending.exists())

    def test_画面がないときは未通知として残す(self):
        with mock.patch.object(notifier, "_is_interactive", return_value=False), \
             mock.patch.object(notifier, "_show_toast") as toast:
            self.assertFalse(notifier.notify("認証切れ", self.now, self.pending))
        toast.assert_not_called()
        self.assertEqual(self.pending.read_text(encoding="utf-8"), "2026-12-10 00:00 認証切れ\n")

    def test_通知に失敗したときも未通知として残す(self):
        with mock.patch.object(notifier, "_is_interactive", return_value=True), \
             mock.patch.object(notifier, "_show_toast", return_value=False):
            notifier.notify("認証切れ", self.now, self.pending)
        self.assertTrue(self.pending.exists())

    def test_次にログオン中に動いたら未通知をまとめて通知し消す(self):
        self.pending.write_text("2026-12-10 00:00 認証切れ\n2026-12-11 00:00 認証切れ\n", encoding="utf-8")
        with mock.patch.object(notifier, "_is_interactive", return_value=True), \
             mock.patch.object(notifier, "_show_toast", return_value=True) as toast:
            self.assertTrue(notifier.show_pending_notices(self.pending))
        body = toast.call_args.args[1]
        self.assertIn("2026-12-11 00:00 認証切れ", body)
        self.assertFalse(self.pending.exists())

    def test_画面がないときは未通知を残したままにする(self):
        self.pending.write_text("2026-12-10 00:00 認証切れ\n", encoding="utf-8")
        with mock.patch.object(notifier, "_is_interactive", return_value=False):
            self.assertFalse(notifier.show_pending_notices(self.pending))
        self.assertTrue(self.pending.exists())


if __name__ == "__main__":
    unittest.main()
