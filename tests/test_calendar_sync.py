"""calendar_sync.py のテスト。Googleには接続せず、unittest.mock で偽物に差し替える。

実行：python -m unittest discover tests
"""

import itertools
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import calendar_sync
from assignments import JST, Assignment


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

    def test_自動実行ではtoken_jsonがなければブラウザを開かず認証切れにする(self):
        self.credentials_path.write_text("{}", encoding="utf-8")
        with self.assertRaises(calendar_sync.AuthError):
            calendar_sync.load_credentials(self.credentials_path, self.token_path, interactive=False)
        self.flow_class.from_client_secrets_file.assert_not_called()

    def test_自動実行では許可が切れて更新できなければ認証切れにする(self):
        self.token_path.write_text("{}", encoding="utf-8")
        creds = fake_credentials(valid=False, expired=True)
        creds.refresh.side_effect = calendar_sync.RefreshError("invalid_grant")
        with mock.patch.object(calendar_sync.Credentials, "from_authorized_user_file", return_value=creds):
            with self.assertRaises(calendar_sync.AuthError):
                calendar_sync.load_credentials(self.credentials_path, self.token_path, interactive=False)
        self.flow_class.from_client_secrets_file.assert_not_called()

    def test_手動実行では許可が切れていたらブラウザで許可し直す(self):
        self.credentials_path.write_text("{}", encoding="utf-8")
        self.token_path.write_text("{}", encoding="utf-8")
        creds = fake_credentials(valid=False, expired=True)
        creds.refresh.side_effect = calendar_sync.RefreshError("invalid_grant")
        new_creds = fake_credentials(valid=True)
        self.flow_class.from_client_secrets_file.return_value.run_local_server.return_value = new_creds
        with mock.patch.object(calendar_sync.Credentials, "from_authorized_user_file", return_value=creds):
            self.assertIs(self.load(), new_creds)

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


# ---- 同期のテスト ----

class _Request:
    def __init__(self, func):
        self._func = func

    def execute(self):
        return self._func()


class FakeCalendar:
    """Google Calendar API の events() の偽物。予定を手元の辞書に覚えておく。"""

    def __init__(self):
        self.events_by_id: dict[str, dict] = {}
        self._ids = itertools.count(1)
        self.calls: list[str] = []

    # service.events() の形に合わせる
    def events(self):
        return self

    def list(self, calendarId, showDeleted=False, maxResults=None, pageToken=None,
             privateExtendedProperty=None):
        def run():
            items = [e for e in self.events_by_id.values() if showDeleted or e["status"] != "cancelled"]
            if privateExtendedProperty:
                name, value = privateExtendedProperty.split("=", 1)
                items = [e for e in items
                         if e.get("extendedProperties", {}).get("private", {}).get(name) == value]
            return {"items": [dict(e) for e in items]}
        return _Request(run)

    def insert(self, calendarId, body):
        def run():
            self.calls.append("insert")
            event_id = f"ev{next(self._ids)}"
            self.events_by_id[event_id] = {**body, "id": event_id, "status": "confirmed"}
            return self.events_by_id[event_id]
        return _Request(run)

    def patch(self, calendarId, eventId, body):
        def run():
            self.calls.append("patch")
            self.events_by_id[eventId].update(body)
            return self.events_by_id[eventId]
        return _Request(run)

    # テスト用：カレンダーで手で消したことにする
    def delete_by_hand(self, event_id):
        self.events_by_id[event_id]["status"] = "cancelled"

    def active(self):
        return [e for e in self.events_by_id.values() if e["status"] != "cancelled"]


NOW = datetime(2026, 12, 10, 0, 0, tzinfo=JST)


def make_assignment(title="第1回課題", deadline=None, submitted=False,
                    raw_course="サンプル科目A (2026-後期-月1)"):
    deadline = deadline or datetime(2026, 12, 15, 23, 59, tzinfo=JST)
    return Assignment(
        course=raw_course.split(" (")[0],
        title=title,
        deadline=deadline,
        submitted=submitted,
        key=f"{raw_course} / {title}",
    )


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.cal = FakeCalendar()

    def sync(self, assignments, now=NOW):
        return calendar_sync.sync(self.cal, "cal-id", assignments, now)

    def only_event(self):
        events = self.cal.active()
        self.assertEqual(len(events), 1)
        return events[0]

    def test_未提出の課題は締め切り時刻にタイトル付きで登録され1時間前の通知が付く(self):
        result = self.sync([make_assignment()])

        self.assertEqual(result.created, 1)
        event = self.only_event()
        self.assertEqual(event["summary"], "サンプル科目A 課題")
        self.assertEqual(event["start"]["dateTime"], "2026-12-15T23:59:00+09:00")
        self.assertEqual(event["end"], event["start"])
        self.assertEqual(event["reminders"], {"useDefault": False, "overrides": [{"method": "popup", "minutes": 60}]})
        self.assertEqual(event["extendedProperties"]["private"]["webclassKey"],
                         "サンプル科目A (2026-後期-月1) / 第1回課題")

    def test_説明欄に教材名と締め切り日時と最終確認日時が入る(self):
        self.sync([make_assignment()])
        self.assertEqual(self.only_event()["description"],
                         "教材：第1回課題\n締め切り：2026-12-15 23:59\n最終確認：2026-12-10 00:00")

    def test_未登録で提出済みの課題は通知なしで登録される(self):
        self.sync([make_assignment(submitted=True)])
        self.assertEqual(self.only_event()["reminders"]["overrides"], [])

    def test_同じ内容で2回実行しても二重にならず最終確認日時だけ更新される(self):
        self.sync([make_assignment()])
        result = self.sync([make_assignment()], now=NOW + timedelta(days=1))

        self.assertEqual((result.created, result.updated, result.unchanged), (0, 0, 1))
        event = self.only_event()
        self.assertIn("最終確認：2026-12-11 00:00", event["description"])
        self.assertEqual(event["reminders"]["overrides"], [{"method": "popup", "minutes": 60}])

    def test_締め切りが過ぎた課題は新しく登録されない(self):
        past = make_assignment(deadline=datetime(2026, 12, 9, 23, 59, tzinfo=JST))
        result = self.sync([past])
        self.assertEqual(result.skipped_past, 1)
        self.assertEqual(self.cal.active(), [])

    def test_締め切りが過ぎた登録済みの課題は更新もしない(self):
        self.sync([make_assignment()])
        self.cal.calls.clear()
        result = self.sync([make_assignment(submitted=True)], now=datetime(2026, 12, 16, tzinfo=JST))
        self.assertEqual(result.skipped_past, 1)
        self.assertEqual(self.cal.calls, [])

    def test_提出済みになると通知が消えタイトルは変わらない(self):
        self.sync([make_assignment()])
        result = self.sync([make_assignment(submitted=True)])

        self.assertEqual(result.updated, 1)
        event = self.only_event()
        self.assertEqual(event["reminders"], {"useDefault": False, "overrides": []})
        self.assertEqual(event["summary"], "サンプル科目A 課題")

    def test_締め切りが変わると予定の時刻と説明欄が更新される(self):
        self.sync([make_assignment()])
        new_deadline = datetime(2026, 12, 20, 12, 0, tzinfo=JST)
        result = self.sync([make_assignment(deadline=new_deadline)])

        self.assertEqual(result.updated, 1)
        event = self.only_event()
        self.assertEqual(event["start"]["dateTime"], "2026-12-20T12:00:00+09:00")
        self.assertEqual(event["end"]["dateTime"], "2026-12-20T12:00:00+09:00")
        self.assertIn("締め切り：2026-12-20 12:00", event["description"])

    def test_手で消した未提出の課題は作り直される(self):
        self.sync([make_assignment()])
        self.cal.delete_by_hand(self.only_event()["id"])

        result = self.sync([make_assignment()])
        self.assertEqual(result.created, 1)
        self.assertEqual(len(self.cal.active()), 1)

    def test_手で消した提出済みの課題は作り直されない(self):
        self.sync([make_assignment(submitted=True)])
        self.cal.delete_by_hand(self.only_event()["id"])

        result = self.sync([make_assignment(submitted=True)])
        self.assertEqual(result.skipped_deleted, 1)
        self.assertEqual(self.cal.active(), [])

    def test_WebClassから消えた課題の予定は残る(self):
        self.sync([make_assignment(), make_assignment(title="第2回課題")])
        self.sync([make_assignment()])
        self.assertEqual(len(self.cal.active()), 2)

    def test_このプログラムが作っていない予定には触れない(self):
        self.cal.events_by_id["other"] = {"id": "other", "status": "confirmed", "summary": "⚠課題の取得に失敗",
                                          "start": {"dateTime": "2026-12-10T00:00:00+09:00"}}
        self.sync([make_assignment()])
        self.assertEqual(self.cal.events_by_id["other"]["summary"], "⚠課題の取得に失敗")
        self.assertEqual(self.cal.calls, ["insert"])

    def test_Googleから返る時刻の表記が違っても同じ時刻なら更新扱いにしない(self):
        self.sync([make_assignment()])
        # Googleは "+09:00" 付きで返すが、UTC表記でも同じ時刻とみなす
        self.only_event()["start"] = {"dateTime": "2026-12-15T14:59:00Z", "timeZone": "Asia/Tokyo"}
        result = self.sync([make_assignment()])
        self.assertEqual(result.unchanged, 1)



class FailureEventTest(unittest.TestCase):
    def setUp(self):
        self.cal = FakeCalendar()

    def test_当日の終日の予定として失敗の予定が入る(self):
        added = calendar_sync.add_failure_event(self.cal, "cal-id", NOW, "ログインに失敗しました")
        self.assertTrue(added)
        event = self.cal.active()[0]
        self.assertEqual(event["summary"], "⚠課題の取得に失敗")
        self.assertEqual(event["start"], {"date": "2026-12-10"})
        self.assertEqual(event["end"], {"date": "2026-12-11"})
        self.assertIn("理由：ログインに失敗しました", event["description"])

    def test_同じ日に2回失敗しても失敗の予定は1件のまま(self):
        calendar_sync.add_failure_event(self.cal, "cal-id", NOW, "1回目")
        added = calendar_sync.add_failure_event(self.cal, "cal-id", NOW + timedelta(hours=3), "2回目")
        self.assertFalse(added)
        self.assertEqual(len(self.cal.active()), 1)

    def test_次の日に失敗したら新しく入る(self):
        calendar_sync.add_failure_event(self.cal, "cal-id", NOW, "1回目")
        calendar_sync.add_failure_event(self.cal, "cal-id", NOW + timedelta(days=1), "2回目")
        self.assertEqual(len(self.cal.active()), 2)

    def test_失敗の予定は課題の同期に影響しない(self):
        calendar_sync.add_failure_event(self.cal, "cal-id", NOW, "1回目")
        result = calendar_sync.sync(self.cal, "cal-id", [make_assignment()], NOW)
        self.assertEqual(result.created, 1)
        self.assertEqual(len(self.cal.active()), 2)


if __name__ == "__main__":
    unittest.main()
