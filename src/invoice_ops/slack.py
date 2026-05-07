from __future__ import annotations

import os
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from .http import ApiError, request_json

SLACK_API_BASE = "https://slack.com/api"


def token_from_env(env_name: str) -> str:
    token = os.environ.get(env_name, "")
    if not token:
        raise RuntimeError(f"Slack token env var is required: {env_name}")
    return token


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _timestamp(value: str, *, end: bool = False, timezone_name: str = "Asia/Tokyo") -> str:
    dt = datetime.strptime(value + ("-01" if len(value) == 7 else ""), "%Y-%m-%d")
    if end:
        year = dt.year + (1 if dt.month == 12 else 0)
        month = 1 if dt.month == 12 else dt.month + 1
        dt = dt.replace(year=year, month=month)
    return str(dt.replace(tzinfo=ZoneInfo(timezone_name)).timestamp())


def month_bounds(month: str, timezone_name: str = "Asia/Tokyo") -> tuple[str, str]:
    return _timestamp(month, timezone_name=timezone_name), _timestamp(month, end=True, timezone_name=timezone_name)


def api_get(token: str, method: str, query: dict[str, Any]) -> dict[str, Any]:
    data = request_json("GET", f"{SLACK_API_BASE}/{method}", headers=_headers(token), query=query)
    if not data.get("ok"):
        raise ApiError(f"Slack API error: {method}: {data.get('error')}", body=str(data))
    return data


def get_permalink(token: str, channel: str, ts: str) -> str:
    data = api_get(token, "chat.getPermalink", {"channel": channel, "message_ts": ts})
    return str(data.get("permalink", ""))


def export_channel_month(
    token: str,
    channel: str,
    month: str,
    user_ids: list[str] | None = None,
    timezone_name: str = "Asia/Tokyo",
) -> list[dict[str, Any]]:
    oldest, latest = month_bounds(month, timezone_name)
    cursor: str | None = None
    rows: list[dict[str, Any]] = []
    allowed_users = set(user_ids or [])
    while True:
        query = {
            "channel": channel,
            "oldest": oldest,
            "latest": latest,
            "limit": 200,
            "inclusive": "true",
        }
        if cursor:
            query["cursor"] = cursor
        data = api_get(token, "conversations.history", query)
        for message in data.get("messages", []):
            if allowed_users and message.get("user") not in allowed_users:
                continue
            ts = str(message.get("ts", ""))
            row = dict(message)
            row["channel_id"] = channel
            row["permalink"] = get_permalink(token, channel, ts) if ts else ""
            rows.append(row)
        cursor = data.get("response_metadata", {}).get("next_cursor") or None
        if not cursor:
            return rows
