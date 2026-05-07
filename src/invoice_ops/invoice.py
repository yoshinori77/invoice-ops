from __future__ import annotations

from datetime import date, timedelta
from typing import Any


def build_draft_payload(
    project: dict[str, Any],
    summary: dict[str, Any],
    month: str,
    worklog_rows: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    freee = project.get("freee", {})
    total_hours = float(summary["total_hours"])
    unit_price = int(freee["unit_price"])
    issue_date = date.today()
    due_date = _payment_date(freee, issue_date, month)
    rows = sorted(worklog_rows or [], key=lambda row: (str(row.get("date", "")), str(row.get("ts", ""))))
    use_daily_lines = freee.get("line_item_mode") == "daily"
    contents = [_line_item(row, freee, unit_price) for row in rows] if use_daily_lines else []
    contents = contents or [
        {
            "name": freee.get("line_item_name", "業務委託費"),
            "qty": total_hours,
            "unit": freee.get("unit", "時間"),
            "unit_price": unit_price,
            "amount": int(round(total_hours * unit_price)),
            "tax_rate": freee.get("tax_rate", 0.1),
        }
    ]

    # This is intentionally conservative. Confirm against a real past invoice
    # response before executing POST /iv/invoices.
    return {
        "company_id": None,
        "partner_id": freee.get("partner_id"),
        "invoice_template_id": freee.get("invoice_template_id"),
        "issue_date": issue_date.isoformat(),
        "payment_date": due_date.isoformat() if due_date else None,
        "subject": _format_month_value(freee.get("subject"), month),
        "remarks": _format_month_value(freee.get("remarks"), month),
        "memo": f"{project.get('display_name', '')} {month} 稼働分",
        "invoice_contents": contents,
        "_invoice_ops_note": "Dry-run candidate. Verify schema against freee past invoice/template before execute.",
    }


def _payment_date(freee: dict[str, Any], issue_date: date, month: str) -> date | None:
    if freee.get("payment_date"):
        return date.fromisoformat(str(freee["payment_date"]))
    if freee.get("payment_due_day") is not None:
        year, month_number = (int(part) for part in month.split("-", 1))
        if month_number == 12:
            year += 1
            month_number = 1
        else:
            month_number += 1
        return date(year, month_number, int(freee["payment_due_day"]))
    if freee.get("payment_due_days") is not None:
        return issue_date + timedelta(days=int(freee["payment_due_days"]))
    return None


def _line_item(row: dict[str, Any], freee: dict[str, Any], unit_price: int) -> dict[str, Any]:
    hours = float(row["hours"])
    return {
        "name": row.get("description") or freee.get("line_item_name", "業務委託費"),
        "qty": hours,
        "unit": freee.get("unit", "時間"),
        "unit_price": unit_price,
        "amount": int(round(hours * unit_price)),
        "tax_rate": freee.get("tax_rate", 0.1),
        "transaction_date": row.get("date", ""),
    }


def _format_month_value(value: Any, month: str) -> Any:
    if not isinstance(value, str):
        return value
    year, month_number = month.split("-", 1)
    return value.format(service_year=year, service_month=int(month_number), service_month_padded=month_number)


def payload_for_freee_api(payload: dict[str, Any]) -> dict[str, Any]:
    return _strip_private_and_null(payload)


def _strip_private_and_null(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _strip_private_and_null(item)
            for key, item in value.items()
            if not key.startswith("_") and item is not None
        }
    if isinstance(value, list):
        return [_strip_private_and_null(item) for item in value]
    return value
