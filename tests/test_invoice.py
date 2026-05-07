from __future__ import annotations

import unittest

from invoice_ops.invoice import build_draft_payload, payload_for_freee_api


class InvoicePayloadTest(unittest.TestCase):
    def test_build_draft_payload_is_marked_unverified(self) -> None:
        payload = build_draft_payload(
            {
                "display_name": "Client A",
                "freee": {
                    "partner_id": 123,
                    "invoice_template_id": 456,
                    "line_item_name": "データ基盤支援",
                    "unit": "時間",
                    "unit_price": 10000,
                    "tax_rate": 0.1,
                },
            },
            {"total_hours": 12.5},
            "2026-05",
        )
        self.assertEqual(payload["partner_id"], 123)
        self.assertEqual(payload["invoice_contents"][0]["qty"], 12.5)
        self.assertEqual(payload["invoice_contents"][0]["amount"], 125000)
        self.assertIn("_invoice_ops_note", payload)

    def test_build_draft_payload_uses_worklog_rows(self) -> None:
        payload = build_draft_payload(
            {
                "display_name": "Client A",
                "freee": {
                    "line_item_mode": "daily",
                    "unit": "時間",
                    "unit_price": 5000,
                    "tax_rate": 0.1,
                },
            },
            {"total_hours": 16},
            "2026-04",
            [
                {"date": "2026-04-27", "hours": "8.0", "description": "スプシ出力対応", "ts": "2"},
                {"date": "2026-04-24", "hours": "8.0", "description": "MTG / スプシ出力対応", "ts": "1"},
            ],
        )
        self.assertEqual([item["transaction_date"] for item in payload["invoice_contents"]], ["2026-04-24", "2026-04-27"])
        self.assertEqual(payload["invoice_contents"][0]["name"], "MTG / スプシ出力対応")
        self.assertEqual(payload["invoice_contents"][0]["unit_price"], 5000)
        self.assertEqual(payload["invoice_contents"][0]["amount"], 40000)
        self.assertIsNone(payload["payment_date"])

    def test_build_draft_payload_defaults_to_summary_line(self) -> None:
        payload = build_draft_payload(
            {
                "display_name": "example",
                "freee": {
                    "line_item_name": "データ基盤支援",
                    "unit": "時間",
                    "unit_price": 10000,
                    "tax_rate": 0.1,
                },
            },
            {"total_hours": 16},
            "2026-04",
            [
                {"date": "2026-04-01", "hours": "8.0", "description": "作業A"},
                {"date": "2026-04-02", "hours": "8.0", "description": "作業B"},
            ],
        )
        self.assertEqual(len(payload["invoice_contents"]), 1)
        self.assertEqual(payload["invoice_contents"][0]["name"], "データ基盤支援")
        self.assertEqual(payload["invoice_contents"][0]["qty"], 16.0)

    def test_month_placeholders_and_due_day(self) -> None:
        payload = build_draft_payload(
            {
                "display_name": "example",
                "freee": {
                    "line_item_name": "データ基盤支援",
                    "unit": "時間",
                    "unit_price": 10000,
                    "tax_rate": 0.1,
                    "subject": "データ基盤整備",
                    "remarks": "{service_year}年{service_month}月分",
                    "payment_due_day": 25,
                },
            },
            {"total_hours": 16},
            "2026-12",
        )
        self.assertEqual(payload["subject"], "データ基盤整備")
        self.assertEqual(payload["remarks"], "2026年12月分")
        self.assertEqual(payload["payment_date"], "2027-01-25")

    def test_payload_for_freee_api_removes_private_and_null_fields(self) -> None:
        payload = payload_for_freee_api(
            {
                "company_id": 1,
                "partner_id": None,
                "_invoice_ops_note": "x",
                "invoice_contents": [{"name": "x", "transaction_date": None}],
            }
        )
        self.assertEqual(payload, {"company_id": 1, "invoice_contents": [{"name": "x"}]})


if __name__ == "__main__":
    unittest.main()
