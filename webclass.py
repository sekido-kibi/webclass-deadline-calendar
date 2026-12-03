"""大学ポータル経由でWebClassにログインし、ダッシュボードのCSVをダウンロードする。"""

from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

LOGIN_URL = "https://fukuchiyama-web.campusplan.jp/portal/Account/Login?ReturnUrl=%2Fportal%2F"
OUTPUT_PATH = Path(__file__).parent / "output" / "latest.csv"
# ログイン後、この時間内に「外部サービス」が出なければログイン失敗とみなす
LOGIN_TIMEOUT_MS = 15_000


class LoginError(Exception):
    """ポータルへのログインに失敗したときの例外。"""


def download_csv(login_id: str, password: str, headless: bool = True,
                 output_path: Path = OUTPUT_PATH) -> Path:
    """ダッシュボードのCSVをダウンロードし、output_path に上書き保存する。

    保存先のパスを返す。ログインに失敗したら LoginError を送出する。
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=headless)
        try:
            context = browser.new_context(accept_downloads=True)
            page = context.new_page()

            # ポータルにログイン
            page.goto(LOGIN_URL)
            page.get_by_role("textbox", name="ログインID").fill(login_id)
            page.get_by_role("textbox", name="パスワード").fill(password)
            page.get_by_role("textbox", name="パスワード").press("Enter")

            external_service = page.get_by_role("button", name="外部サービス")
            try:
                external_service.wait_for(timeout=LOGIN_TIMEOUT_MS)
            except PlaywrightTimeoutError:
                raise LoginError("ログインに失敗しました") from None

            # 「外部サービス」→「WebClass」（別ウィンドウで開く）
            external_service.click()
            with page.expect_popup() as popup_info:
                page.get_by_role("link", name="WebClass").click()
            webclass = popup_info.value

            # ダッシュボードは #ip-iframe の枠の中に表示される
            webclass.get_by_role("link", name="» ダッシュボード").click()
            # 表を読み込み終わる前にCSVを押すと、教材が0件のCSVになるため、通信が落ち着くまで待つ
            webclass.wait_for_load_state("networkidle")
            dashboard = webclass.locator("#ip-iframe").content_frame
            with webclass.expect_download() as download_info:
                dashboard.get_by_role("button", name="CSVダウンロード").click()
            download_info.value.save_as(output_path)

            webclass.get_by_role("link", name="ログアウト").click()
        finally:
            browser.close()

    return output_path
