"""Googleカレンダーの準備と動作確認（Issue #4）。

使い方：
    python setup_calendar.py

1. Googleに接続する（初回だけブラウザが開く）
2. .env の GOOGLE_CALENDAR_ID が空なら、専用カレンダーを作ってIDを表示する
3. 専用カレンダーに試しの予定（長さ0分）を登録する。確認後に Enter で消す
"""

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv
from googleapiclient.errors import HttpError

from calendar_sync import TIME_ZONE, TOKEN_PATH, connect, create_calendar

JST = timezone(timedelta(hours=9))


def insert_test_event(service, calendar_id: str, start: datetime, end: datetime) -> dict:
    body = {
        "summary": "【試し】接続テスト 課題",
        "description": "setup_calendar.py が登録した試しの予定です。確認後に消します。",
        "start": {"dateTime": start.isoformat(), "timeZone": TIME_ZONE},
        "end": {"dateTime": end.isoformat(), "timeZone": TIME_ZONE},
        "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": 60}]},
    }
    return service.events().insert(calendarId=calendar_id, body=body).execute()


def main() -> None:
    load_dotenv(Path(__file__).parent / ".env")

    had_token = TOKEN_PATH.exists()
    service = connect()
    if had_token:
        print("接続しました（token.json を使ったので、ブラウザは開いていません）")
    else:
        print(f"接続しました。{TOKEN_PATH.name} を作りました")

    calendar_id = os.getenv("GOOGLE_CALENDAR_ID")
    if not calendar_id:
        calendar_id = create_calendar(service)
        print("専用カレンダーを作りました。次の1行を .env に書いてから、もう一度実行してください：")
        print(f"GOOGLE_CALENDAR_ID={calendar_id}")
        sys.exit(0)

    # 明日の正午に、長さ0分の予定を試しに登録する
    start = (datetime.now(JST) + timedelta(days=1)).replace(hour=12, minute=0, second=0, microsecond=0)
    try:
        event = insert_test_event(service, calendar_id, start, start)
        print(f"長さ0分の予定を登録できました：{start:%Y-%m-%d %H:%M}")
    except HttpError as e:
        print(f"長さ0分の予定は登録できませんでした（{e.status_code}）。1分の予定で試します")
        event = insert_test_event(service, calendar_id, start - timedelta(minutes=1), start)
        print(f"締め切り1分前〜締め切りの予定を登録できました：{start:%Y-%m-%d %H:%M}")

    print("Googleカレンダーで、予定が表示されること・1時間前の通知が付いていることを確認してください")
    input("確認したら Enter を押してください（試しの予定を消します）：")
    service.events().delete(calendarId=calendar_id, eventId=event["id"]).execute()
    print("試しの予定を消しました")


if __name__ == "__main__":
    main()
