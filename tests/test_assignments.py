"""assignments.py のテスト。ダミーのCSV（tests/fixtures/）だけを使う。

実行：python -m unittest discover tests
"""

import unittest
from datetime import datetime, timedelta
from pathlib import Path

from assignments import read_assignments, strip_course_suffix

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE = FIXTURES / "dashboard_sample.csv"
NO_HEADER = FIXTURES / "dashboard_no_header.csv"


class ReadAssignmentsTest(unittest.TestCase):
    def setUp(self):
        self.assignments = read_assignments(SAMPLE)
        self.by_key = {a.key: a for a in self.assignments}

    def test_締め切りのある教材だけを取り出す(self):
        # ダミーには教材が6件あり、そのうち締め切りがあるのは4件
        self.assertEqual(len(self.assignments), 4)

    def test_締め切りが空欄の教材は含まれない(self):
        titles = [a.title for a in self.assignments]
        self.assertNotIn("授業資料", titles)
        self.assertNotIn("小テスト", titles)

    def test_コース名の括弧部分が外れている(self):
        courses = {a.course for a in self.assignments}
        self.assertEqual(courses, {"サンプル科目A", "サンプル科目B"})

    def test_識別キーは括弧付きのコース名と教材名(self):
        # 同じ科目名・同じ教材名でも、学期が違えば別の課題として区別する
        self.assertIn("サンプル科目A (2026-後期-月1) / 第1回課題", self.by_key)
        self.assertIn("サンプル科目A (2026-前期-月1) / 第1回課題", self.by_key)

    def test_教材名はCSVの表記のまま(self):
        self.assertIn("サンプル科目A (2026-後期-月1) / 第2回　課題", self.by_key)

    def test_実施日がハイフンなら未提出_日時なら提出済み(self):
        self.assertFalse(self.by_key["サンプル科目A (2026-後期-月1) / 第1回課題"].submitted)
        self.assertTrue(self.by_key["サンプル科目A (2026-後期-月1) / 第2回　課題"].submitted)
        self.assertFalse(self.by_key["サンプル科目B (2026-後期-火2) / レポート課題1"].submitted)

    def test_締め切りは日本時間の日時(self):
        deadline = self.by_key["サンプル科目B (2026-後期-火2) / レポート課題1"].deadline
        self.assertEqual(deadline.replace(tzinfo=None), datetime(2026, 12, 7, 12, 40))
        self.assertEqual(deadline.utcoffset(), timedelta(hours=9))

    def test_列名が見つからないときは0件ではなくエラー(self):
        with self.assertRaises(ValueError):
            read_assignments(NO_HEADER)


class StripCourseSuffixTest(unittest.TestCase):
    def test_末尾の括弧を外す(self):
        self.assertEqual(strip_course_suffix("サンプル科目A (2026-後期-月1)"), "サンプル科目A")

    def test_括弧がなければそのまま(self):
        self.assertEqual(strip_course_suffix("サンプル科目A"), "サンプル科目A")

    def test_途中の括弧は残す(self):
        self.assertEqual(strip_course_suffix("サンプル科目(演習)A (2026-後期-月1)"), "サンプル科目(演習)A")


if __name__ == "__main__":
    unittest.main()
