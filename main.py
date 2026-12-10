"""WebClassの課題の締め切りを取得し、Googleカレンダーの専用カレンダーに同期する。

使い方：
    python main.py                          # ポータルにログインしてCSVを取得し、同期する
    python main.py --show                   # ブラウザを表示して実行する
    python main.py --csv output/latest.csv  # 開発用：ログインせず、保存済みのCSVから同期する
"""

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from assignments import JST, read_assignments
from calendar_sync import connect, sync
from webclass import LoginError, download_csv


def main() -> None:
    parser = argparse.ArgumentParser(description="WebClassの課題の締め切りをGoogleカレンダーに同期する")
    parser.add_argument("--show", action="store_true", help="ブラウザを表示して実行する")
    parser.add_argument("--csv", type=Path, help="開発用：ログインせず、指定したCSVから同期する")
    args = parser.parse_args()

    load_dotenv(Path(__file__).parent / ".env")
    calendar_id = os.getenv("GOOGLE_CALENDAR_ID")
    if not calendar_id:
        print(".env に GOOGLE_CALENDAR_ID を書いてください（READMEの「Googleカレンダーの準備をする」を参照）")
        sys.exit(1)

    if args.csv:
        csv_path = args.csv
    else:
        login_id = os.getenv("PORTAL_LOGIN_ID")
        password = os.getenv("PORTAL_PASSWORD")
        if not login_id or not password:
            print(".env に PORTAL_LOGIN_ID と PORTAL_PASSWORD を書いてください")
            sys.exit(1)
        try:
            csv_path = download_csv(login_id, password, headless=not args.show)
        except LoginError as e:
            print(e)
            sys.exit(1)

    assignments = read_assignments(csv_path)
    service = connect()
    r = sync(service, calendar_id, assignments, now=datetime.now(JST))
    print(
        f"同期しました：新規 {r.created} 件・更新 {r.updated} 件・変化なし {r.unchanged} 件"
        f"（締め切り済みで対象外 {r.skipped_past} 件・手で消された提出済み {r.skipped_deleted} 件）"
    )


if __name__ == "__main__":
    main()
