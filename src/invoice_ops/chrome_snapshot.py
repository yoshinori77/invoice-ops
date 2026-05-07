from __future__ import annotations

import re
import urllib.parse
from pathlib import Path
from typing import Any

LINK_RE = re.compile(r'link "([^"]*)"\s+url="(https://[^"]+/archives/([^/]+)/p(\d+)(?:\?([^"]+))?)"')
TEXT_RE = re.compile(r'StaticText "([^"]*)"')
UI_TEXT = {
    "1 件の返信",
    "作業内容",
    "以下にも投稿する :",
}


def permalink_to_ts(value: str) -> str:
    if len(value) <= 10:
        return value
    return f"{value[:10]}.{value[10:]}"


def _is_ui_text(value: str) -> bool:
    text = value.strip()
    if not text or text in UI_TEXT:
        return True
    if re.fullmatch(r"\d{1,2}月\d{1,2}日 \d{2}:\d{2}", text):
        return True
    if re.fullmatch(r"\d{2}:\d{2}", text):
        return True
    return False


def parse_slack_snapshot(path: str | Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    text_parts: list[str] = []

    def flush() -> None:
        nonlocal current, text_parts
        if current is None:
            return
        text = "\n".join(part for part in text_parts if part).strip()
        if text:
            current["text"] = text
            rows.append(current)
        current = None
        text_parts = []

    for line in Path(path).read_text(encoding="utf-8").splitlines():
        link_match = LINK_RE.search(line)
        if link_match:
            flush()
            url = link_match.group(2)
            channel_id = link_match.group(3)
            ts = permalink_to_ts(link_match.group(4))
            query = urllib.parse.parse_qs(link_match.group(5) or "")
            current = {
                "type": "message",
                "source": "chrome_mcp",
                "channel_id": channel_id,
                "ts": ts,
                "permalink": url,
            }
            if "thread_ts" in query:
                current["thread_ts"] = query["thread_ts"][0]
            text_parts = []
            continue
        if current is None:
            continue
        text_match = TEXT_RE.search(line)
        if text_match:
            text = text_match.group(1).replace("\\n", "\n").strip()
            if not _is_ui_text(text):
                text_parts.append(text)

    flush()
    return rows


def parse_dom_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for message in messages:
        permalink = str(message.get("permalink") or "")
        channel_id = str(message.get("channel_id") or _channel_from_permalink(permalink))
        ts = str(message.get("ts") or _ts_from_permalink(permalink))
        text = str(message.get("text") or "").strip()
        if not permalink or not channel_id or not ts or not text:
            continue
        row = {
            "type": "message",
            "source": "chrome_dom",
            "channel_id": channel_id,
            "ts": ts,
            "permalink": permalink,
            "text": text,
        }
        if message.get("user"):
            row["user"] = message["user"]
        thread_ts = message.get("thread_ts") or _thread_ts_from_permalink(permalink)
        if thread_ts:
            row["thread_ts"] = thread_ts
        if message.get("datetime"):
            row["datetime"] = message["datetime"]
        rows.append(row)
    return rows


def parse_slack_dom_json(path: str | Path) -> list[dict[str, Any]]:
    import json

    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        messages = raw.get("messages", [])
    else:
        messages = raw
    if not isinstance(messages, list):
        raise ValueError("DOM JSON must be a list or an object with messages")
    return parse_dom_messages(messages)


def _channel_from_permalink(permalink: str) -> str:
    match = re.search(r"/archives/([^/]+)/p", permalink)
    return match.group(1) if match else ""


def _ts_from_permalink(permalink: str) -> str:
    match = re.search(r"/p(\d+)", permalink)
    return permalink_to_ts(match.group(1)) if match else ""


def _thread_ts_from_permalink(permalink: str) -> str:
    parsed = urllib.parse.urlparse(permalink)
    query = urllib.parse.parse_qs(parsed.query)
    return query.get("thread_ts", [""])[0]
