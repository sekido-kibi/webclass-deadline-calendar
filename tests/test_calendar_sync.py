"""calendar_sync.py のテスト。Googleには接続せず、unittest.mock で偽物に差し替える。

実行：python -m unittest discover tests
"""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import calendar_sync


def fake_credentials(valid=False, expired=False, refresh_token="dummy-refresh"):
    creds = mock.Mock()
    creds.valid = valid
    creds.expired = expired
    creds.refresh_token = refresh_token
    creds.to_json.return_value = '{"token": "dummy"}'
    return creds


class LoadCredentialsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.credentials_path = self.dir / "credentials.json"
        self.token_path = self.dir / "token.json"

        # ブラウザを開く処理を偽物にする（呼ばれたかどうかを確かめる）
        patcher = mock.patch.object(calendar_sync, "InstalledAppFlow")
        self.flow_class = patcher.start()
        self.addCleanup(patcher.stop)

    def load(self):
        return calendar_sync.load_credentials(self.credentials_path, self.token_path)

    def test_token_jsonがなければブラウザで許可をもらいtoken_jsonを作る(self):
        self.credentials_path.write_text("{}", encoding="utf-8")
        new_creds = fake_credentials(valid=True)
        self.flow_class.from_client_secrets_file.return_value.run_local_server.return_value = new_creds

        self.assertIs(self.load(), new_creds)
        self.flow_class.from_client_secrets_file.return_value.run_local_server.assert_called_once()
        self.assertEqual(self.token_path.read_text(encoding="utf-8"), '{"token": "dummy"}')

    def test_有効なtoken_jsonがあればブラウザを開かない(self):
        self.token_path.write_text("{}", encoding="utf-8")
        creds = fake_credentials(valid=True)
        with mock.patch.object(calendar_sync.Credentials, "from_authorized_user_file", return_value=creds):
            self.assertIs(self.load(), creds)
        self.flow_class.from_client_secrets_file.assert_not_called()

    def test_期限切れなら更新してtoken_jsonを保存し直す(self):
        self.token_path.write_text("{}", encoding="utf-8")
        creds = fake_credentials(valid=False, expired=True)
        with mock.patch.object(calendar_sync.Credentials, "from_authorized_user_file", return_value=creds):
            self.assertIs(self.load(), creds)
        creds.refresh.assert_called_once()
        self.flow_class.from_client_secrets_file.assert_not_called()
        self.assertEqual(self.token_path.read_text(encoding="utf-8"), '{"token": "dummy"}')

    def test_credentials_jsonもtoken_jsonもなければ分かるエラーを出す(self):
        with self.assertRaises(FileNotFoundError) as cm:
            self.load()
        self.assertIn("credentials.json", str(cm.exception))
        self.flow_class.from_client_secrets_file.assert_not_called()


class CreateCalendarTest(unittest.TestCase):
    def test_日本時間の専用カレンダーを作りIDを返す(self):
        service = mock.Mock()
        service.calendars.return_value.insert.return_value.execute.return_value = {"id": "abc@group.calendar.google.com"}

        self.assertEqual(calendar_sync.create_calendar(service), "abc@group.calendar.google.com")
        service.calendars.return_value.insert.assert_called_once_with(
            body={"summary": "WebClass課題", "timeZone": "Asia/Tokyo"}
        )


if __name__ == "__main__":
    unittest.main()
