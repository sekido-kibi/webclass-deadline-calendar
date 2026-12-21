"""大学ポータル経由でWebClassにログインし、ダッシュボードのCSVをダウンロードする。"""

import re
from pathlib import Path

from playwright.sync_api import BrowserContext, Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

LOGIN_URL = "https://fukuchiyama-web.campusplan.jp/portal/Account/Login?ReturnUrl=%2Fportal%2F"
OUTPUT_PATH = Path(__file__).parent / "output" / "latest.csv"
# 失敗したときの画面。名前や学籍番号が写ることがあるので logs/ に置く（GitHubには上げない）
SCREENSHOT_PATH = Path(__file__).parent / "logs" / "failure.png"
# ログイン後、この時間内に「外部サービス」が出なければログイン失敗とみなす
LOGIN_TIMEOUT_MS = 15_000
# お知らせのポップアップが出るのをこの時間だけ待つ。出なければそのまま進む
POPUP_WAIT_MS = 3_000
# 続けて出るポップアップを閉じる回数の上限（閉じても出続けるときに、終わらなくなるのを防ぐ）
POPUP_MAX_COUNT = 20
# ポップアップを閉じるボタンの名前の候補。ポータルのお知らせは「後で読む」と「既読にする」
# （2026-12-20 に確認）。本人が読む前に既読にしないよう、「既読にする」は入れない
POPUP_CLOSE_NAMES = re.compile(r"^\s*(後で読む|閉じる|OK|ＯＫ|×|✕|Close)\s*$", re.IGNORECASE)


class LoginError(Exception):
    """ポータルへのログインに失敗したときの例外。"""


def download_csv(login_id: str, password: str, headless: bool = True,
                 output_path: Path = OUTPUT_PATH,
                 screenshot_path: Path = SCREENSHOT_PATH) -> Path:
    """ダッシュボードのCSVをダウンロードし、output_path に上書き保存する。

    保存先のパスを返す。ログインに失敗したら LoginError を送出する。
    途中で失敗したときは、そのときの画面を screenshot_path に上書き保存し、
    保存できたらそのパスを例外の screenshot 属性に入れてから送出し直す。
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=headless)
        try:
            context = browser.new_context(accept_downloads=True)
            try:
                _download(context, login_id, password, output_path)
            except Exception as e:
                e.screenshot = save_screenshot(context, screenshot_path)
                raise
        finally:
            browser.close()

    return output_path


def _download(context: BrowserContext, login_id: str, password: str, output_path: Path) -> None:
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

    # メンテナンス後などに出るお知らせのポップアップが重なると、ボタンを押せなくなる
    dismiss_popups(page)

    # 「外部サービス」→「WebClass」（別ウィンドウで開く）
    external_service.click()
    with page.expect_popup() as popup_info:
        webclass_link(page).click()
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


def webclass_link(page: Page):
    """「外部サービス」の中の WebClass のリンク。

    名前の探し方は既定だと部分一致なので、お知らせ欄の「WebClass等のシステムメンテナンス
    終了のお知らせ」なども当たってしまう（2026-12-17 に確認）。完全一致で探す。
    """
    return page.get_by_role("link", name="WebClass", exact=True)


def dismiss_popups(page: Page, wait_ms: int = POPUP_WAIT_MS, max_count: int = POPUP_MAX_COUNT) -> int:
    """画面に見えている「後で読む」「閉じる」などのボタンを押して、ポップアップを閉じる。

    wait_ms のあいだ待っても見つからなければ何もしない。閉じた数を返す。
    """
    # ポータルのお知らせは、ボタンがHTMLのどの要素で作られているか未確認なので、文字でも探す
    news_closers = page.locator(".popup-news-modal").get_by_text("後で読む", exact=True)
    closers = (page.get_by_role("button", name=POPUP_CLOSE_NAMES)
               .or_(news_closers).filter(visible=True))
    closed = 0
    while closed < max_count:
        try:
            closers.first.wait_for(state="visible", timeout=wait_ms if closed == 0 else 1_000)
        except PlaywrightTimeoutError:
            break
        # ポップアップが重なっているときは、後から出たもの（HTMLの後ろのほう）が上にあることが多い。
        # 下に隠れたボタンは押せないので、後ろから順に試す
        for closer in reversed(closers.element_handles()):
            try:
                closer.click(timeout=2_000)
                # 消えるアニメーションの途中で次を探すと、同じボタンをもう一度押そうとして
                # しまうので、押したボタンが見えなくなるまで待つ
                closer.wait_for_element_state("hidden", timeout=3_000)
                break
            except PlaywrightTimeoutError:
                continue
        else:
            break  # どれも閉じられなかった
        closed += 1
    return closed


def save_screenshot(context: BrowserContext, path: Path) -> Path | None:
    """いちばん新しく開いた画面を path に上書き保存し、そのパスを返す。

    WebClass の別ウィンドウが開いていればそちら、なければポータルの画面になる。
    撮れなかったときは None を返す（元のエラーを隠さないよう、ここでは例外を出さない）。
    """
    try:
        pages = context.pages
        if not pages:
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        pages[-1].screenshot(path=path, timeout=10_000)
        return path
    except Exception:
        return None
