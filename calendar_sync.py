"""Googleカレンダーへの接続と、専用カレンダーの操作。

Issue #4 では接続（許可の手続き）と専用カレンダーの作成までを置く。
予定の同期（新規登録・更新）は Issue #5 でこのファイルに追加する。
"""

from pathlib import Path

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


def load_credentials(
    credentials_path: Path = CREDENTIALS_PATH,
    token_path: Path = TOKEN_PATH,
) -> Credentials:
    """Googleの許可（認証情報）を用意する。

    - token.json があり有効なら、そのまま使う（ブラウザは開かない）
    - 期限切れなら自動で更新し、token.json を保存し直す
    - token.json がなければブラウザを開いて許可をもらい、token.json を作る
    """
    creds = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

    if creds and creds.valid:
        return creds

    if creds and creds.expired and creds.refresh_token:
        # 許可そのものが取り消されている・期限切れのときは RefreshError が出る
        creds.refresh(Request())
    else:
        if not credentials_path.exists():
            raise FileNotFoundError(
                f"{credentials_path.name} がありません。READMEの「Googleカレンダーの準備をする」を見て用意してください"
            )
        flow = InstalledAppFlow.from_client_secrets_file(str(credentials_path), SCOPES)
        creds = flow.run_local_server(port=0)

    token_path.write_text(creds.to_json(), encoding="utf-8")
    return creds


def connect(credentials_path: Path = CREDENTIALS_PATH, token_path: Path = TOKEN_PATH):
    """Google Calendar API を操作するためのオブジェクトを返す。"""
    creds = load_credentials(credentials_path, token_path)
    return build("calendar", "v3", credentials=creds)


def create_calendar(service, name: str = CALENDAR_NAME) -> str:
    """専用カレンダーを作り、そのIDを返す。"""
    calendar = service.calendars().insert(body={"summary": name, "timeZone": TIME_ZONE}).execute()
    return calendar["id"]
