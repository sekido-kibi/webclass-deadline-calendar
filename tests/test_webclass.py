"""webclass.py のポップアップ対応とスクリーンショットのテスト。

大学のサイトにはアクセスせず、Playwright で手元のダミー画面（HTML）を開いて確かめる。
実行：python -m unittest discover tests
"""

import tempfile
import time
import unittest
from datetime import date
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from webclass import (dismiss_popups, fiscal_year, save_screenshot,
                      select_year_and_show_all, webclass_link)

# ポータルのトップを真似た画面。「外部サービス」を押すとタイトルが変わる
PORTAL = """
<html><head><title>portal</title></head><body>
  <button onclick="document.title='clicked'">外部サービス</button>
  <!-- 隠れているポップアップの部品は押さないこと -->
  <div style="display:none"><button>閉じる</button></div>
  {popup}
</body></html>
"""
# 画面全体に重なって、後ろのボタンを押せなくするお知らせのポップアップ
POPUP = """
<div id="popup" style="position:fixed; inset:0; background:rgba(0,0,0,.5)">
  <p>メンテナンスは終了しました</p>
  <button onclick="document.getElementById('popup').remove()">{label}</button>
</div>
"""
# 少し遅れてから出てくるポップアップ
LATE_POPUP = """
<script>
  setTimeout(() => document.body.insertAdjacentHTML('beforeend', `{popup}`), 500);
</script>
"""

# ポータルのお知らせを真似たポップアップ。閉じるとアニメーションのあとに消え、次のお知らせが出る。
# {tag} はボタンの要素（本物がどの要素かは未確認なので、いくつかの形で試す）
NEWS_POPUPS = """
<style>.popup-news-modal {{ position:fixed; inset:0; background:#fff; transition:opacity .3s; }}</style>
<script>
  window.readCount = 0;
  var rest = {count};
  function showNews() {{
    if (rest-- <= 0) return;
    document.body.insertAdjacentHTML('beforeend', `<div class="popup-news-modal">
      <h2>年末年始のメンテナンスについて</h2>
      <{tag} onclick="closeNews(this)">後で読む</{tag}>
      <{tag} onclick="window.readCount++; closeNews(this)">既読にする</{tag}></div>`);
  }}
  function closeNews(button) {{
    const modal = button.closest('.popup-news-modal');
    modal.style.opacity = 0;
    setTimeout(() => {{ modal.remove(); showNews(); }}, 300);
  }}
  setTimeout(showNews, 300);
</script>
"""

# ダッシュボードの年度の欄と表示の切り替えを真似た画面（2026-12-22 の codegen の記録をもとにした。
# 本物のHTMLは未確認なので、ラジオボタンのラベルの付け方は2通り用意する）
DASHBOARD = """
<html><body>
  <label>Academic year<select>
    <option value="0">ALL</option>
    <option value="2026">2026 年度</option>
    <option value="2025" selected>2025 年度</option>
    <option value="2024">2024 年度</option>
  </select></label>
  {radios}
  <button>CSVダウンロード</button>
</body></html>
"""
RADIOS_WRAPPED = """
  <label><input type="radio" name="f" id="done" checked>合格/回答済みを表示</label>
  <label><input type="radio" name="f" id="todo">不合格/未実施/未回答を表示</label>
  <label><input type="radio" name="f" id="show-all">すべて表示</label>
"""
RADIOS_FOR = """
  <input type="radio" name="f" id="done" checked><label for="done">合格/回答済みを表示</label>
  <input type="radio" name="f" id="todo"><label for="todo">不合格/未実施/未回答を表示</label>
  <input type="radio" name="f" id="show-all"><label for="show-all">すべて表示</label>
"""


class WebclassBrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        self.context = self.browser.new_context()
        self.addCleanup(self.context.close)
        self.page = self.context.new_page()

    def open(self, popup: str = "") -> None:
        self.page.set_content(PORTAL.format(popup=popup))

    def click_external_service(self, timeout: int = 2_000) -> None:
        self.page.get_by_role("button", name="外部サービス").click(timeout=timeout)

    # --- ポップアップ ---

    def test_ポップアップが重なっているとボタンを押せない(self):
        # ダミー画面が本当に「押せない」状況を再現できているかの確認
        self.open(POPUP.format(label="閉じる"))
        with self.assertRaises(PlaywrightTimeoutError):
            self.click_external_service(timeout=1_000)

    def test_ポップアップを閉じてからボタンを押せる(self):
        for label in ["閉じる", "OK", "×"]:
            with self.subTest(label=label):
                self.open(POPUP.format(label=label))
                self.assertEqual(dismiss_popups(self.page, wait_ms=1_000), 1)
                self.click_external_service()
                self.assertEqual(self.page.title(), "clicked")

    def test_少し遅れて出るポップアップも閉じられる(self):
        self.open(LATE_POPUP.format(popup=POPUP.format(label="閉じる").replace("\n", "")))
        self.assertEqual(dismiss_popups(self.page, wait_ms=3_000), 1)
        self.click_external_service()
        self.assertEqual(self.page.title(), "clicked")

    def test_ポップアップが2つ重なっていても両方閉じる(self):
        two = POPUP.format(label="閉じる") + POPUP.format(label="OK").replace('id="popup"', 'id="popup2"').replace(
            "getElementById('popup')", "getElementById('popup2')")
        self.open(two)
        self.assertEqual(dismiss_popups(self.page, wait_ms=1_000), 2)
        self.click_external_service()
        self.assertEqual(self.page.title(), "clicked")

    def test_お知らせは後で読むで閉じ既読にはしない(self):
        for tag in ["button", "a", "span"]:
            with self.subTest(tag=tag):
                self.open(NEWS_POPUPS.format(count=1, tag=tag))
                self.assertEqual(dismiss_popups(self.page), 1)
                self.assertEqual(self.page.evaluate("window.readCount"), 0)
                self.click_external_service()
                self.assertEqual(self.page.title(), "clicked")

    def test_お知らせが5つ続けて出てもすべて閉じる(self):
        self.open(NEWS_POPUPS.format(count=5, tag="button"))
        self.assertEqual(dismiss_popups(self.page), 5)
        self.assertEqual(self.page.evaluate("window.readCount"), 0)
        self.click_external_service()
        self.assertEqual(self.page.title(), "clicked")

    def test_閉じても出続けるときは上限で止まる(self):
        self.open(NEWS_POPUPS.format(count=100, tag="button"))
        self.assertEqual(dismiss_popups(self.page, max_count=3), 3)

    def test_ポップアップがないときは何もせずに進む(self):
        self.open()
        start = time.monotonic()
        self.assertEqual(dismiss_popups(self.page, wait_ms=1_000), 0)
        self.assertLess(time.monotonic() - start, 3)
        self.click_external_service()
        self.assertEqual(self.page.title(), "clicked")

    # --- WebClass のリンク ---

    def test_お知らせにWebClassという語があっても本物のリンクだけを押す(self):
        self.page.set_content("""
          <a href="#" onclick="document.title='webclass'; return false;">WebClass</a>
          <a href="#">WebClass等のシステムメンテナンス終了のお知らせ</a>
          <a href="#">WebClass等のシステムメンテナンス終了のお知らせ</a>
        """)
        self.assertEqual(webclass_link(self.page).count(), 1)
        webclass_link(self.page).click(timeout=2_000)
        self.assertEqual(self.page.title(), "webclass")

    # --- スクリーンショット ---

    def test_スクリーンショットは上書きされ1枚だけ残る(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "logs" / "failure.png"
            self.open()
            self.assertEqual(save_screenshot(self.context, path), path)
            first = path.read_bytes()
            self.open(POPUP.format(label="閉じる"))
            self.assertEqual(save_screenshot(self.context, path), path)
            self.assertTrue(path.read_bytes().startswith(b"\x89PNG"))
            self.assertNotEqual(path.read_bytes(), first)
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_別ウィンドウが開いていればそちらを撮る(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.open()
            webclass = self.context.new_page()
            webclass.set_content("<html><title>webclass</title><body>WebClass</body></html>")
            path = Path(tmp) / "failure.png"
            save_screenshot(self.context, path)
            expected = Path(tmp) / "expected.png"
            webclass.screenshot(path=expected)
            self.assertEqual(path.read_bytes(), expected.read_bytes())

    def test_撮れないときはNoneを返し例外を出さない(self):
        with tempfile.TemporaryDirectory() as tmp:
            context = self.browser.new_context()
            context.close()
            self.assertIsNone(save_screenshot(context, Path(tmp) / "failure.png"))

    # --- 年度と「すべて表示」 ---

    def open_dashboard(self, radio_html: str) -> None:
        """ダッシュボードを真似た画面を開く。初期値は 2025 年度・「合格/回答済みを表示」。"""
        self.page.set_content(DASHBOARD.format(radios=radio_html))

    def assert_selected(self) -> None:
        self.assertEqual(self.page.locator("select").input_value(), "2026")
        self.assertTrue(self.page.locator("#show-all").is_checked())
        self.assertFalse(self.page.locator("#done").is_checked())

    def test_年度とすべて表示を選ぶ_ラベルで囲んだラジオボタン(self):
        self.open_dashboard(RADIOS_WRAPPED)
        select_year_and_show_all(self.page, 2026)
        self.assert_selected()

    def test_年度とすべて表示を選ぶ_forで結んだラジオボタン(self):
        self.open_dashboard(RADIOS_FOR)
        select_year_and_show_all(self.page, 2026)
        self.assert_selected()

    def test_選ぶたびに待つ(self):
        self.open_dashboard(RADIOS_WRAPPED)
        calls = []
        select_year_and_show_all(self.page, 2026, wait=lambda: calls.append(1))
        self.assertEqual(len(calls), 2)

    def test_年度の選択肢がなければエラーになる(self):
        self.open_dashboard(RADIOS_WRAPPED)
        with self.assertRaises(PlaywrightTimeoutError):
            self.page.set_default_timeout(2_000)
            select_year_and_show_all(self.page, 2030)


class FiscalYearTest(unittest.TestCase):
    """実行日から年度を決める（4月〜翌3月を1年度とする）。"""

    def test_3月31日は前の年の年度(self):
        self.assertEqual(fiscal_year(date(2027, 3, 31)), 2026)

    def test_4月1日はその年の年度(self):
        self.assertEqual(fiscal_year(date(2027, 4, 1)), 2027)

    def test_1月1日は前の年の年度(self):
        self.assertEqual(fiscal_year(date(2027, 1, 1)), 2026)

    def test_12月31日はその年の年度(self):
        self.assertEqual(fiscal_year(date(2026, 12, 31)), 2026)


if __name__ == "__main__":
    unittest.main()
