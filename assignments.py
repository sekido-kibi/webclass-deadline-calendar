"""WebClassのダッシュボードCSVから、カレンダー登録に必要な課題情報を取り出す。"""

import csv
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

# 日本時間。WindowsではPython標準の zoneinfo が "Asia/Tokyo" を見つけられない
# （tzdata パッケージが必要）ため、夏時間のない日本は固定の +9時間で表す
JST = timezone(timedelta(hours=9), "Asia/Tokyo")

# 列名の行を探す目印。この4つがそろった行を列名とみなす
REQUIRED_COLUMNS = ("コース名", "教材", "締切", "実施日")
DATETIME_FORMAT = "%Y-%m-%d %H:%M"
NOT_SUBMITTED = "-"

# コース名の末尾の「 (2026-後期-月1)」のような括弧部分
_COURSE_SUFFIX = re.compile(r"\s*\([^()]*\)\s*$")


@dataclass(frozen=True)
class Assignment:
    """締め切りのある教材1件分の情報。"""

    course: str          # 括弧部分を外したコース名（予定のタイトルに使う）
    title: str           # 教材名
    deadline: datetime   # 締め切り（日本時間付き）
    submitted: bool      # 提出済みなら True
    key: str             # 識別キー（括弧付きの元のコース名＋教材名）


def strip_course_suffix(course: str) -> str:
    """コース名の末尾の括弧部分を外す。例：'サンプル科目A (2026-後期-月1)' → 'サンプル科目A'"""
    return _COURSE_SUFFIX.sub("", course).strip()


def make_key(raw_course: str, title: str) -> str:
    """識別キーを作る。別の学期の同じ科目名を区別するため、括弧付きの元のコース名を使う。"""
    return f"{raw_course} / {title}"


def read_assignments(path: Path) -> list[Assignment]:
    """ダッシュボードのCSVを読み、締め切りのある教材だけを返す。

    列名の行が見つからないときは、課題0件と区別するため ValueError を送出する。
    """
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))

    header_index = _find_header(rows)
    if header_index is None:
        raise ValueError(f"CSVに列名（{'・'.join(REQUIRED_COLUMNS)}）が見つかりません")
    col = {name: rows[header_index].index(name) for name in REQUIRED_COLUMNS}

    assignments = []
    for line_no, row in enumerate(rows[header_index + 1:], start=header_index + 2):
        if not any(cell.strip() for cell in row):
            continue  # 空行
        if len(row) <= max(col.values()):
            raise ValueError(f"CSVの{line_no}行目の列が足りません")

        deadline_text = row[col["締切"]].strip()
        if not deadline_text:
            continue  # 締め切りのない教材は対象外

        try:
            deadline = datetime.strptime(deadline_text, DATETIME_FORMAT).replace(tzinfo=JST)
        except ValueError:
            raise ValueError(f"CSVの{line_no}行目の締切の形式が想定と違います") from None

        raw_course = row[col["コース名"]].strip()
        title = row[col["教材"]].strip()
        done_text = row[col["実施日"]].strip()
        assignments.append(Assignment(
            course=strip_course_suffix(raw_course),
            title=title,
            deadline=deadline,
            submitted=bool(done_text) and done_text != NOT_SUBMITTED,
            key=make_key(raw_course, title),
        ))
    return assignments


def _find_header(rows: list[list[str]]) -> int | None:
    """列名の行の位置（0始まり）を返す。見つからなければ None。"""
    for i, row in enumerate(rows):
        cells = [cell.strip() for cell in row]
        if all(name in cells for name in REQUIRED_COLUMNS):
            return i
    return None
