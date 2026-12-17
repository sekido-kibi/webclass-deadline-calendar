"""WebClassの課題の締め切りを取得し、Googleカレンダーの専用カレンダーに同期する。

使い方：
    python main.py                          # ポータルにログインしてCSVを取得し、同期する
    python main.py --show                   # ブラウザを表示して実行する
    python main.py --csv output/latest.csv  # 開発用：ログインせず、保存済みのCSVから同期する

結果は logs/main.log に記録する。失敗したときは終了コード 1 で終わる。
失敗したときの動きは計画書「4. 失敗したときの動き」のとおり。
"""

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from google.auth.exceptions import RefreshError

from assignments import JST, read_assignments
from calendar_sync import AuthError, add_failure_event, connect, sync
from notifier import notify, setup_logging, show_pending_notices
from webclass import LoginError, download_csv

AUTH_NOTICE = "Googleの許可が切れていて、カレンダーに書けません。python setup_calendar.py で許可し直してください"


class FetchError(Exception):
    """課題の取得・取り出しに失敗したときの例外（失敗の予定を入れる対象）。

    screenshot には、失敗したときの画面を保存したパスが入る（撮れなかったときは None）。
    """

    def __init__(self, message: str, screenshot: Path | None = None):
        super().__init__(message)
        self.screenshot = screenshot


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="WebClassの課題の締め切りをGoogleカレンダーに同期する")
    parser.add_argument("--show", action="store_true", help="ブラウザを表示して実行する")
    parser.add_argument("--csv", type=Path, help="開発用：ログインせず、指定したCSVから同期する")
    args = parser.parse_args(argv)

    load_dotenv(Path(__file__).parent / ".env")
    login_id = os.getenv("PORTAL_LOGIN_ID")
    password = os.getenv("PORTAL_PASSWORD")
    calendar_id = os.getenv("GOOGLE_CALENDAR_ID")

    # パスワードがログに出ないよう、ログの設定で伏せる
    logger = setup_logging(secrets=[password] if password else [])
    show_pending_notices()

    now = datetime.now(JST)
    logger.info("実行開始" + ("（開発用：CSVファイルから）" if args.csv else ""))

    if not calendar_id:
        logger.error("失敗：.env に GOOGLE_CALENDAR_ID がありません")
        return 1

    # 1. 先にGoogleに接続する（認証切れなら、大学のサイトにはアクセスしない）
    try:
        service = connect(interactive=False)
    except (AuthError, RefreshError) as e:
        logger.error(f"失敗（Googleの認証切れ）：{e}")
        notify(AUTH_NOTICE)
        return 1

    try:
        # 2. CSVの取得と課題の取り出し
        try:
            assignments = _read(_get_csv(args, login_id, password))
        except FetchError as e:
            # 思わぬエラーのときは、原因を調べられるようエラーの詳細も残す（パスワードは伏せられる）
            logger.error(f"失敗（課題の取得）：{e}", exc_info=e.__cause__)
            if e.screenshot:
                logger.error(f"失敗したときの画面のスクリーンショット：{_relative(e.screenshot)}")
            _record_failure(service, calendar_id, now, str(e), logger)
            return 1

        # 3. 同期
        result = sync(service, calendar_id, assignments, now)
    except RefreshError as e:
        logger.error(f"失敗（Googleの認証切れ）：{e}")
        notify(AUTH_NOTICE)
        return 1
    except Exception:
        logger.exception("失敗（カレンダーとの同期）")
        _record_failure(service, calendar_id, now, "カレンダーとの同期中にエラーが出ました", logger)
        return 1

    logger.info(
        f"成功：課題 {len(assignments)} 件 → 新規 {result.created} 件・更新 {result.updated} 件・"
        f"変化なし {result.unchanged} 件（締め切り済みで対象外 {result.skipped_past} 件・"
        f"手で消された提出済み {result.skipped_deleted} 件）"
    )
    return 0


def _get_csv(args, login_id: str | None, password: str | None) -> Path:
    """CSVを取得して、そのパスを返す。失敗したら FetchError を送出する。"""
    if args.csv:
        return args.csv
    if not login_id or not password:
        raise FetchError(".env に PORTAL_LOGIN_ID と PORTAL_PASSWORD がありません")
    try:
        return download_csv(login_id, password, headless=not args.show)
    except LoginError as e:
        raise FetchError(str(e), getattr(e, "screenshot", None)) from None
    except Exception as e:
        # 画面の構造が変わった・ポータルが止まっている・ポップアップが重なっている、など
        raise FetchError(f"CSVの取得中にエラーが出ました（{type(e).__name__}）",
                         getattr(e, "screenshot", None)) from e


def _relative(path: Path) -> str:
    """ログに書きやすいよう、プロジェクトのフォルダからの相対パスにする。"""
    try:
        return Path(path).resolve().relative_to(Path(__file__).parent.resolve()).as_posix()
    except ValueError:
        return str(path)


def _read(csv_path: Path):
    """CSVから課題を取り出す。列名が見つからないなど形が違えば FetchError を送出する。"""
    try:
        return read_assignments(csv_path)
    except (ValueError, OSError) as e:
        raise FetchError(f"CSVの形が想定と違います：{e}") from None


def _record_failure(service, calendar_id: str, now: datetime, reason: str, logger) -> None:
    """失敗の予定を入れる。入れられなかったらログに残し、Windowsの通知を出す。"""
    try:
        if add_failure_event(service, calendar_id, now, reason):
            logger.info("カレンダーに「⚠課題の取得に失敗」を入れました")
        else:
            logger.info("今日の「⚠課題の取得に失敗」はすでにあるので、入れませんでした")
    except RefreshError as e:
        logger.error(f"失敗（Googleの認証切れ）：{e}")
        notify(AUTH_NOTICE)
    except Exception:
        logger.exception("「⚠課題の取得に失敗」の予定を入れられませんでした")
        notify("課題の取得に失敗し、カレンダーにも書けませんでした。logs/main.log を見てください")


if __name__ == "__main__":
    sys.exit(main())
