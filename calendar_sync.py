"""Googleカレンダーへの接続と、専用カレンダーへの課題の同期。"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

BASE_DIR = Path(__file__).parent
CREDENTIALS_PATH = BASE_DIR / "credentials.json"
TOKEN_PATH = BASE_DIR / "token.json"

# このアプリが作ったカレンダーだけを操作できる範囲。普段のカレンダーには触れない。
# 範囲を変えたときは token.json を消して、許可をやり直す。
SCOPES = ["https://www.googleapis.com/auth/calendar.app.created"]

CALENDAR_NAME = "WebClass課題"
TIME_ZONE = "Asia/Tokyo"


class AuthError(Exception):
    """Googleの許可がない・切れているため、カレンダーに接続できないときの例外。"""


def load_credentials(
    credentials_path: Path = CREDENTIALS_PATH,
    token_path: Path = TOKEN_PATH,
    interactive: bool = True,
) -> Credentials:
    """Googleの許可（認証情報）を用意する。

    - token.json があり有効なら、そのまま使う（ブラウザは開かない）
    - 期限切れなら自動で更新し、token.json を保存し直す
    - token.json がない、または許可が切れて更新できないときは、ブラウザを開いて許可をもらう。
      ただし interactive=False（毎日の自動実行）のときはブラウザを開かず AuthError を送出する
    """
    creds = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

    if creds and creds.valid:
        return creds

    refreshed = False
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            refreshed = True
        except RefreshError:
            # 許可そのものが取り消されている・期限切れ
            if not interactive:
                raise AuthError("Googleの許可が切れています") from None

    if not refreshed:
        if not interactive:
            raise AuthError(f"{token_path.name} がないか、使えない状態です")
        if not credentials_path.exists():
            raise FileNotFoundError(
                f"{credentials_path.name} がありません。READMEの「Googleカレンダーの準備をする」を見て用意してください"
            )
        flow = InstalledAppFlow.from_client_secrets_file(str(credentials_path), SCOPES)
        creds = flow.run_local_server(port=0)

    token_path.write_text(creds.to_json(), encoding="utf-8")
    return creds


def connect(credentials_path: Path = CREDENTIALS_PATH, token_path: Path = TOKEN_PATH,
            interactive: bool = True):
    """Google Calendar API を操作するためのオブジェクトを返す。"""
    creds = load_credentials(credentials_path, token_path, interactive)
    return build("calendar", "v3", credentials=creds)


def create_calendar(service, name: str = CALENDAR_NAME) -> str:
    """専用カレンダーを作り、そのIDを返す。"""
    calendar = service.calendars().insert(body={"summary": name, "timeZone": TIME_ZONE}).execute()
    return calendar["id"]


# ---- 課題の同期 ----

# 予定の非公開の追加情報（extendedProperties.private）に識別キーを入れるときの項目名
KEY_PROPERTY = "webclassKey"
REMINDER_MINUTES = 60
DISPLAY_FORMAT = "%Y-%m-%d %H:%M"


@dataclass
class SyncResult:
    """同期の結果の件数。"""

    created: int = 0          # 新しく登録した
    updated: int = 0          # 時刻・通知を更新した
    unchanged: int = 0        # 変化なし（最終確認日時だけ更新）
    skipped_past: int = 0     # 締め切りが過ぎているので何もしない
    skipped_deleted: int = 0  # 手で消された提出済みの課題なので作り直さない


def sync(service, calendar_id: str, assignments, now: datetime) -> SyncResult:
    """課題の一覧を専用カレンダーに反映する（計画書「3. カレンダーとの同期」の表のとおり）。

    何回実行しても結果が同じになる。WebClassから消えた課題の予定には触れない。
    """
    active, cancelled = _load_registered(service, calendar_id)
    result = SyncResult()

    for a in assignments:
        if a.deadline < now:
            result.skipped_past += 1
            continue

        event = active.get(a.key)
        if event is None:
            if a.submitted and a.key in cancelled:
                # 手で消された提出済みの課題は作り直さない（未提出なら見落とし防止のため作り直す）
                result.skipped_deleted += 1
                continue
            service.events().insert(calendarId=calendar_id, body=_event_body(a, now)).execute()
            result.created += 1
            continue

        patch = {"description": _description(a, now)}
        if _event_start(event) != a.deadline:
            patch["start"] = patch["end"] = _event_time(a.deadline)
        if _reminder_overrides(event) != _desired_overrides(a):
            patch["reminders"] = _reminders(a)
        service.events().patch(calendarId=calendar_id, eventId=event["id"], body=patch).execute()
        if len(patch) > 1:
            result.updated += 1
        else:
            result.unchanged += 1

    return result


def _load_registered(service, calendar_id: str) -> tuple[dict, set]:
    """登録済みの予定を、識別キー → 予定 の対応表にする。

    手で消された予定（status が cancelled）は、キーだけを別に集める。
    """
    active: dict[str, dict] = {}
    cancelled: set[str] = set()
    page_token = None
    while True:
        response = service.events().list(
            calendarId=calendar_id, showDeleted=True, maxResults=2500, pageToken=page_token
        ).execute()
        for event in response.get("items", []):
            key = event.get("extendedProperties", {}).get("private", {}).get(KEY_PROPERTY)
            if key is None:
                continue  # このプログラムが作った課題の予定ではない
            if event.get("status") == "cancelled":
                cancelled.add(key)
            else:
                active[key] = event
        page_token = response.get("nextPageToken")
        if not page_token:
            return active, cancelled


def _event_body(a, now: datetime) -> dict:
    time = _event_time(a.deadline)
    return {
        "summary": f"{a.course} 課題",
        "description": _description(a, now),
        "start": time,
        "end": time,  # 長さ0分（締め切り時刻ちょうど）
        "reminders": _reminders(a),
        "extendedProperties": {"private": {KEY_PROPERTY: a.key}},
    }


def _description(a, now: datetime) -> str:
    return (
        f"教材：{a.title}\n"
        f"締め切り：{a.deadline:{DISPLAY_FORMAT}}\n"
        f"最終確認：{now:{DISPLAY_FORMAT}}"
    )


def _event_time(dt: datetime) -> dict:
    return {"dateTime": dt.isoformat(), "timeZone": TIME_ZONE}


def _desired_overrides(a) -> list[dict]:
    """未提出なら1時間前の通知、提出済みなら通知なし。"""
    return [] if a.submitted else [{"method": "popup", "minutes": REMINDER_MINUTES}]


def _reminders(a) -> dict:
    return {"useDefault": False, "overrides": _desired_overrides(a)}


def _reminder_overrides(event: dict) -> list[dict]:
    return event.get("reminders", {}).get("overrides", [])


def _event_start(event: dict) -> datetime:
    return datetime.fromisoformat(event["start"]["dateTime"])


# ---- 失敗の予定 ----

FAILURE_PROPERTY = "webclassFailure"
FAILURE_TITLE = "⚠課題の取得に失敗"


def add_failure_event(service, calendar_id: str, now: datetime, reason: str) -> bool:
    """当日の終日の予定「⚠課題の取得に失敗」を入れる。1日1件まで。

    新しく入れたら True、その日の分がすでにあれば何もせず False を返す。
    """
    today = now.date().isoformat()
    existing = service.events().list(
        calendarId=calendar_id, privateExtendedProperty=f"{FAILURE_PROPERTY}={today}"
    ).execute()
    if existing.get("items"):
        return False

    body = {
        "summary": FAILURE_TITLE,
        "description": (
            f"理由：{reason}\n"
            f"時刻：{now:{DISPLAY_FORMAT}}\n"
            "詳しくは logs/main.log を見てください。この日の課題はカレンダーに反映されていません。"
        ),
        "start": {"date": today},
        "end": {"date": (now.date() + timedelta(days=1)).isoformat()},
        "reminders": {"useDefault": False, "overrides": []},
        "extendedProperties": {"private": {FAILURE_PROPERTY: today}},
    }
    service.events().insert(calendarId=calendar_id, body=body).execute()
    return True
