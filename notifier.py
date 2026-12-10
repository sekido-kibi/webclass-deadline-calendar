"""ログへの記録と、Windowsの通知。

通知は、画面のある状態（ログオン中）でしか表示できない。タスクスケジューラが
ログオンしていない状態で実行したときは、通知の内容を「未通知」として
logs/pending_notices.txt に残し、次にログオン中に動いたときにまとめて表示する。

使い方（未通知の内容があれば表示する。Issue #7 でログオン時に実行する予定）：
    python notifier.py
"""

import ctypes
import logging
import os
import subprocess
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

BASE_DIR = Path(__file__).parent
LOG_DIR = BASE_DIR / "logs"
LOG_PATH = LOG_DIR / "main.log"
PENDING_PATH = LOG_DIR / "pending_notices.txt"

APP_NAME = "WebClass課題カレンダー"
MASK = "***"

logger = logging.getLogger("webclass_calendar")


# ---- ログ ----

class MaskingFormatter(logging.Formatter):
    """ログの文字列（エラーの詳細を含む）から、パスワードなどの秘密の値を伏せる。"""

    def __init__(self, fmt: str, secrets: list[str]):
        super().__init__(fmt)
        self._secrets = [s for s in secrets if s]

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        for secret in self._secrets:
            text = text.replace(secret, MASK)
        return text


def setup_logging(secrets: list[str], log_path: Path = LOG_PATH) -> logging.Logger:
    """logs/main.log と画面の両方に書くように設定する。

    ファイルが1MBを超えたら新しいファイルに切り替え、古いものは3つまで残す。
    """
    log_path.parent.mkdir(parents=True, exist_ok=True)
    formatter = MaskingFormatter("%(asctime)s %(levelname)s %(message)s", secrets)

    file_handler = RotatingFileHandler(log_path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    console_handler = logging.StreamHandler()
    for handler in (file_handler, console_handler):
        handler.setFormatter(formatter)

    logger.handlers.clear()
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    logger.setLevel(logging.INFO)
    return logger


# ---- Windowsの通知 ----

# PowerShell（Windowsに最初から入っている）で通知を出す。文字列は環境変数で渡し、
# 通知の文面に記号が入っていてもコマンドとして解釈されないようにする。
_TOAST_SCRIPT = r"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml("<toast><visual><binding template='ToastGeneric'><text></text><text></text></binding></visual></toast>")
$texts = $xml.GetElementsByTagName('text')
$texts.Item(0).AppendChild($xml.CreateTextNode($env:NOTICE_TITLE)) | Out-Null
$texts.Item(1).AppendChild($xml.CreateTextNode($env:NOTICE_BODY)) | Out-Null
$toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
$appId = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show($toast)
"""


def _is_interactive() -> bool:
    """画面のある状態（ログオン中）で動いているか。

    ログオンしていない状態のタスクは「セッション0」で動き、通知を表示できない。
    """
    session_id = ctypes.c_ulong()
    pid = ctypes.windll.kernel32.GetCurrentProcessId()
    if not ctypes.windll.kernel32.ProcessIdToSessionId(pid, ctypes.byref(session_id)):
        return False
    return session_id.value != 0


def _show_toast(title: str, body: str) -> bool:
    """Windowsの通知を出す。出せたら True。"""
    env = {**os.environ, "NOTICE_TITLE": title, "NOTICE_BODY": body}
    try:
        completed = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _TOAST_SCRIPT],
            env=env, capture_output=True, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return completed.returncode == 0 and not completed.stderr.strip()


def notify(body: str, now: datetime | None = None, pending_path: Path = PENDING_PATH) -> bool:
    """Windowsの通知を出す。出せなかったら未通知として残し、False を返す。"""
    if _is_interactive() and _show_toast(APP_NAME, body):
        return True
    now = now or datetime.now()
    pending_path.parent.mkdir(parents=True, exist_ok=True)
    with pending_path.open("a", encoding="utf-8") as f:
        f.write(f"{now:%Y-%m-%d %H:%M} {body}\n")
    logger.info("画面がないため通知を出せませんでした。次にログオン中に動いたときに通知します")
    return False


def show_pending_notices(pending_path: Path = PENDING_PATH) -> bool:
    """未通知の内容があれば、まとめて1回通知する。通知できたらファイルを消して True。"""
    if not pending_path.exists() or not _is_interactive():
        return False
    lines = pending_path.read_text(encoding="utf-8").strip().splitlines()
    if not lines:
        pending_path.unlink()
        return False
    body = "前回までに表示できなかったお知らせ：\n" + "\n".join(lines[-3:])
    if len(lines) > 3:
        body += f"\n（ほか {len(lines) - 3} 件。logs/main.log を見てください）"
    if not _show_toast(APP_NAME, body):
        return False
    pending_path.unlink()
    return True


if __name__ == "__main__":
    show_pending_notices()
