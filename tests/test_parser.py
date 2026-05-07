from __future__ import annotations

import unittest

from invoice_ops.parser import ParseRules, extract_work_description, parse_message, summarize_worklog


class ParserTest(unittest.TestCase):
    def test_extract_work_description_from_slack_report(self) -> None:
        self.assertEqual(
            extract_work_description("終わります\n稼働時間：8時間\n作業内容\n\nMTG\nスプシ出力対応"),
            "MTG / スプシ出力対応",
        )

    def test_parse_japanese_worklog(self) -> None:
        message = {
            "text": "2026-05-01 勤務報告 3.5時間 dbtモデル確認",
            "user": "U1",
            "channel_id": "C1",
            "ts": "1777600000.000100",
            "permalink": "https://example.slack.com/archives/C1/p1777600000000100",
        }
        parsed = parse_message(
            message,
            ParseRules(
                hour_pattern=r"(?P<hours>[0-9]+(?:\.[0-9]+)?)\s*(?:h|時間)",
                date_pattern=r"(?P<date>20[0-9]{2}[-/][0-9]{1,2}[-/][0-9]{1,2})",
                keywords=("勤務報告",),
            ),
        )
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed["date"], "2026-05-01")
        self.assertEqual(parsed["hours"], 3.5)
        self.assertEqual(len(parsed["text_sha256"]), 64)

    def test_parse_workflow_minutes(self) -> None:
        message = {
            "text": (
                "作業終了\nワークフロー\nteam-書籍売上データ_実装\n4月10日 22:42\n"
                "Exampleさんの本日の作業が終わりました。\n作業内容\n\n"
                "ダッシュボード修正\nリリース\n品切・絶版フラグ対応\n作業時間\n\n480"
            ),
            "ts": "1775828547.143959",
            "permalink": "https://example.slack.com/archives/C0123456789/p1775828547143959",
        }
        parsed = parse_message(
            message,
            ParseRules(
                hour_pattern=r"作業時間\s+(?P<hours>[0-9]+(?:\.[0-9]+)?)",
                keywords=("作業時間",),
                hour_divisor=60,
            ),
        )
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed["hours"], 8)
        self.assertEqual(parsed["description"], "ダッシュボード修正 / リリース / 品切・絶版フラグ対応")

    def test_keyword_filter(self) -> None:
        parsed = parse_message(
            {"text": "雑談 2時間", "ts": "1777600000.000100"},
            ParseRules(hour_pattern=r"(?P<hours>[0-9]+)時間", keywords=("勤務報告",)),
        )
        self.assertIsNone(parsed)

    def test_summarize(self) -> None:
        summary = summarize_worklog(
            [
                {"date": "2026-05-01", "hours": 1.5},
                {"date": "2026-05-01", "hours": 2},
                {"date": "2026-05-02", "hours": 3},
            ]
        )
        self.assertEqual(summary["total_hours"], 6.5)
        self.assertEqual(summary["entry_count"], 3)
        self.assertEqual(summary["by_date"]["2026-05-01"], 3.5)


if __name__ == "__main__":
    unittest.main()
