"""WebClassのダッシュボードCSVを output/latest.csv に保存する（Issue #2 の試作）。

使い方：
    python fetch_dashboard.py          # ブラウザを表示せずに実行
    python fetch_dashboard.py --show   # ブラウザを表示して実行
"""

import argparse
import csv
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from webclass import LoginError, download_csv

# CSVの1〜6行目は作成日などの情報と空行、7行目が列名
HEADER_LINES = 7


def count_rows(path: Path) -> int:
    """CSVの教材データの行数を数える（中身は表示しない）。"""
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    return sum(1 for row in rows[HEADER_LINES:] if any(cell.strip() for cell in row))


def main() -> None:
    parser = argparse.ArgumentParser(description="WebClassのダッシュボードCSVを output/latest.csv に保存する")
    parser.add_argument("--show", action="store_true", help="ブラウザを表示して実行する")
    args = parser.parse_args()

    load_dotenv(Path(__file__).parent / ".env")
    login_id = os.getenv("PORTAL_LOGIN_ID")
    password = os.getenv("PORTAL_PASSWORD")
    if not login_id or not password:
        print(".env に PORTAL_LOGIN_ID と PORTAL_PASSWORD を書いてください")
        sys.exit(1)

    try:
        path = download_csv(login_id, password, headless=not args.show)
    except LoginError as e:
        print(e)
        sys.exit(1)

    print(f"保存しました：{path}（教材 {count_rows(path)} 件）")


if __name__ == "__main__":
    main()
