from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from .evidence import sha256_text


@dataclass(frozen=True)
class ParseRules:
    hour_pattern: str
    date_pattern: str | None = None
    keywords: tuple[str, ...] = ()
    hour_divisor: float = 1.0


def normalize_date(value: str) -> str:
    for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f"unsupported date format: {value}")


def parse_message(message: dict[str, Any], rules: ParseRules, fallback_date: date | None = None) -> dict[str, Any] | None:
    text = str(message.get("text", ""))
    if rules.keywords and not any(keyword in text for keyword in rules.keywords):
        return None

    hour_match = re.search(rules.hour_pattern, text, re.IGNORECASE)
    if not hour_match:
        return None
    hours = float(hour_match.group("hours")) / rules.hour_divisor

    work_date = fallback_date.isoformat() if fallback_date else ""
    if rules.date_pattern:
        date_match = re.search(rules.date_pattern, text)
        if date_match:
            work_date = normalize_date(date_match.group("date"))
    if not work_date:
        ts = str(message.get("ts", ""))
        if ts:
            work_date = datetime.fromtimestamp(float(ts.split(".")[0])).date().isoformat()

    return {
        "date": work_date,
        "hours": hours,
        "description": extract_work_description(text),
        "user": message.get("user", ""),
        "channel_id": message.get("channel_id", ""),
        "ts": message.get("ts", ""),
        "permalink": message.get("permalink", ""),
        "text_sha256": sha256_text(text),
    }


def extract_work_description(text: str) -> str:
    lines = [line.strip() for line in text.splitlines()]
    if "作業内容" in lines:
        lines = lines[lines.index("作業内容") + 1 :]
    cleaned = [
        line
        for line in lines
        if line
        and line not in {"終わります", "終了", "はじめます", "作業内容"}
        and not re.search(r"稼働時間\s*[:：]", line)
        and line not in {"作業終了", "ワークフロー", "作業時間"}
        and not line.startswith("team-")
        and "本日の作業が終わりました" not in line
        and not re.fullmatch(r"\d{1,2}月\d{1,2}日 \d{1,2}:\d{2}", line)
        and not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", line)
    ]
    return " / ".join(cleaned) if cleaned else text.replace("\n", " ").strip()


def summarize_worklog(rows: list[dict[str, Any]]) -> dict[str, Any]:
    total_hours = sum(float(row["hours"]) for row in rows)
    by_date: dict[str, float] = {}
    for row in rows:
        day = str(row["date"])
        by_date[day] = by_date.get(day, 0.0) + float(row["hours"])
    return {
        "total_hours": round(total_hours, 2),
        "entry_count": len(rows),
        "by_date": dict(sorted(by_date.items())),
    }
