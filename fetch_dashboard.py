"""WebClassのダッシュボードCSVを output/latest.csv に保存する（Issue #2 の試作）。

使い方：
    python fetch_dashboard.py          # ブラウザを表示せずに実行
    python fetch_dashboard.py --show   # ブラウザを表示して実行
"""

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from assignments import read_assignments
from webclass import LoginError, download_csv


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

    assignments = read_assignments(path)
    not_submitted = sum(not a.submitted for a in assignments)
    print(f"保存しました：{path}（締め切りのある教材 {len(assignments)} 件、うち未提出 {not_submitted} 件）")


if __name__ == "__main__":
    main()
