from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from invoice_ops.chrome_snapshot import parse_dom_messages, parse_slack_snapshot, permalink_to_ts


class ChromeSnapshotTest(unittest.TestCase):
    def test_permalink_to_ts(self) -> None:
        self.assertEqual(permalink_to_ts("1777296441584179"), "1777296441.584179")

    def test_parse_thread_snapshot(self) -> None:
        text = '''
uid=1 link "4月27日 22:27:21 " url="https://example.slack.com/archives/C0123456789/p1777296441584179?thread_ts=1777251449.768619&cid=C0123456789"
  uid=2 StaticText "4月27日 22:27"
  uid=3 StaticText "終わります"
  uid=4 StaticText "稼働時間：8時間"
  uid=5 StaticText "作業内容"
  uid=6 StaticText "スプシ出力対応"
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "snapshot.txt"
            path.write_text(text, encoding="utf-8")
            rows = parse_slack_snapshot(path)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["channel_id"], "C0123456789")
        self.assertEqual(rows[0]["ts"], "1777296441.584179")
        self.assertEqual(rows[0]["thread_ts"], "1777251449.768619")
        self.assertIn("稼働時間：8時間", rows[0]["text"])
        self.assertIn("スプシ出力対応", rows[0]["text"])

    def test_parse_dom_messages(self) -> None:
        rows = parse_dom_messages(
            [
                {
                    "user": "Example User",
                    "permalink": "https://example.slack.com/archives/C0123456789/p1777296441584179?thread_ts=1777251449.768619&cid=C0123456789",
                    "text": "終わります\n稼働時間：8時間\n作業内容\n\nスプシ出力対応",
                    "datetime": "4月27日 22:27",
                }
            ]
        )
        self.assertEqual(rows[0]["source"], "chrome_dom")
        self.assertEqual(rows[0]["channel_id"], "C0123456789")
        self.assertEqual(rows[0]["ts"], "1777296441.584179")
        self.assertEqual(rows[0]["thread_ts"], "1777251449.768619")
        self.assertIn("稼働時間：8時間", rows[0]["text"])


if __name__ == "__main__":
    unittest.main()
