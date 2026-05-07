from __future__ import annotations

import argparse
import csv
import json
import os
import secrets
import subprocess
import sys
import urllib.parse
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from . import freee, slack
from .chrome_snapshot import parse_slack_dom_json, parse_slack_snapshot
from .config import AppConfig, load_config
from .evidence import audit_manifest, evidence_dir, read_jsonl, write_json, write_jsonl, write_private_json, write_worklog_csv
from .invoice import build_draft_payload, payload_for_freee_api
from .notify import macos_notify
from .parser import ParseRules, parse_message, summarize_worklog


def _config(args: argparse.Namespace) -> AppConfig:
    return load_config(args.config)


def _project_context(args: argparse.Namespace) -> tuple[AppConfig, dict[str, Any], Path]:
    cfg = _config(args)
    project = cfg.project(args.project)
    base = cfg.defaults.get("evidence_dir", "data/evidence")
    return cfg, project, evidence_dir(base, args.project, args.month)


def cmd_freee_auth_url(args: argparse.Namespace) -> int:
    cfg = _config(args)
    redirect_uri = args.redirect_uri or cfg.defaults.get("freee_redirect_uri")
    client_id = args.client_id or os.environ.get("FREEE_CLIENT_ID", "")
    if not client_id:
        print("FREEE_CLIENT_ID is required", file=sys.stderr)
        return 2
    print(freee.build_auth_url(client_id, redirect_uri, args.state))
    return 0


class _OAuthCallbackHandler(BaseHTTPRequestHandler):
    server: _OAuthServer

    def log_message(self, format: str, *args: object) -> None:
        return

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)
        self.server.oauth_code = params.get("code", [""])[0]
        self.server.oauth_state = params.get("state", [""])[0]
        self.server.oauth_error = params.get("error", [""])[0]
        if self.server.oauth_error:
            body = "freee OAuth failed. You can close this tab."
        else:
            body = "freee OAuth completed. You can close this tab."
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))


class _OAuthServer(HTTPServer):
    oauth_code: str = ""
    oauth_state: str = ""
    oauth_error: str = ""


def cmd_freee_oauth_login(args: argparse.Namespace) -> int:
    cfg = _config(args)
    redirect_uri = args.redirect_uri or cfg.defaults.get("freee_redirect_uri")
    creds = freee.credentials_from_env(redirect_uri)
    parsed = urllib.parse.urlparse(redirect_uri)
    if parsed.hostname not in {"localhost", "127.0.0.1"}:
        print("redirect URI must be localhost for oauth-login", file=sys.stderr)
        return 2
    port = parsed.port
    if not port:
        print("redirect URI must include a localhost port", file=sys.stderr)
        return 2

    state = args.state or secrets.token_urlsafe(24)
    auth_url = freee.build_auth_url(creds.client_id, redirect_uri, state)
    print("Open this URL in the freee logged-in browser:")
    print(auth_url)
    print("Waiting for callback. Tokens will not be printed.", file=sys.stderr)

    server = _OAuthServer(("127.0.0.1", port), _OAuthCallbackHandler)
    server.timeout = args.timeout
    server.handle_request()
    server.server_close()

    if server.oauth_error:
        print(f"OAuth error: {server.oauth_error}", file=sys.stderr)
        return 2
    if not server.oauth_code:
        print("OAuth callback was not received before timeout", file=sys.stderr)
        return 2
    if server.oauth_state != state:
        print("OAuth state mismatch; refusing token exchange", file=sys.stderr)
        return 2

    data = freee.exchange_code(creds, server.oauth_code)
    _write_token_file(Path(args.output), data)
    safe = {k: v for k, v in data.items() if k not in {"access_token", "refresh_token"}}
    print(json.dumps(safe, ensure_ascii=False, indent=2))
    print("token response stored securely; tokens were not printed.", file=sys.stderr)
    return 0


def cmd_freee_exchange_code(args: argparse.Namespace) -> int:
    cfg = _config(args)
    redirect_uri = args.redirect_uri or cfg.defaults.get("freee_redirect_uri")
    creds = freee.credentials_from_env(redirect_uri)
    data = freee.exchange_code(creds, args.code)
    if args.output:
        _write_token_file(Path(args.output), data)
    safe = {k: v for k, v in data.items() if k not in {"access_token", "refresh_token"}}
    print(json.dumps(safe, ensure_ascii=False, indent=2))
    print("token response received. Store tokens securely; tokens were not printed.", file=sys.stderr)
    return 0


def cmd_freee_refresh_token(args: argparse.Namespace) -> int:
    cfg = _config(args)
    redirect_uri = args.redirect_uri or cfg.defaults.get("freee_redirect_uri")
    refresh = args.refresh_token or os.environ.get("FREEE_REFRESH_TOKEN", "")
    if not refresh:
        print("FREEE_REFRESH_TOKEN is required", file=sys.stderr)
        return 2
    creds = freee.credentials_from_env(redirect_uri)
    data = freee.refresh_token(creds, refresh)
    if args.output:
        _write_token_file(Path(args.output), data)
    safe = {k: v for k, v in data.items() if k not in {"access_token", "refresh_token"}}
    print(json.dumps(safe, ensure_ascii=False, indent=2))
    print("new token response received. Store rotated refresh token securely; tokens were not printed.", file=sys.stderr)
    return 0


def _access_token(args: argparse.Namespace) -> str:
    if getattr(args, "token_file", None):
        token_data = json.loads(Path(args.token_file).read_text(encoding="utf-8"))
        token = token_data.get("access_token", "")
        if token:
            return str(token)
    token = args.access_token or os.environ.get("FREEE_ACCESS_TOKEN", "")
    if not token:
        raise RuntimeError("FREEE_ACCESS_TOKEN or --access-token is required")
    return token


def _write_token_file(path: Path, data: dict[str, Any]) -> None:
    resolved = path.expanduser().resolve()
    for protected_root in _token_file_protected_roots():
        if resolved == protected_root or protected_root in resolved.parents:
            raise RuntimeError(f"refusing to store token file under repo/workdir: {resolved}")
    write_private_json(resolved, data)
    print(f"token response stored with mode 600: {resolved}", file=sys.stderr)


def _token_file_protected_roots() -> list[Path]:
    roots = {Path.cwd().resolve(), Path(__file__).resolve().parents[2]}
    config_path = Path(os.environ.get("INVOICE_OPS_CONFIG", "config/projects.json")).expanduser()
    if config_path.exists():
        roots.add(config_path.resolve().parent.parent)
    return list(roots)


def cmd_freee_list_templates(args: argparse.Namespace) -> int:
    data = freee.list_invoice_templates(_access_token(args))
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


def cmd_freee_list_invoices(args: argparse.Namespace) -> int:
    query = {"company_id": args.company_id or os.environ.get("FREEE_COMPANY_ID")}
    data = freee.list_invoices(_access_token(args), query=query)
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


def cmd_freee_save_reference(args: argparse.Namespace) -> int:
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    token = _access_token(args)
    templates = freee.list_invoice_templates(token)
    write_json(out_dir / "invoice_templates.json", templates)
    query = {"company_id": args.company_id or os.environ.get("FREEE_COMPANY_ID")}
    invoices = freee.list_invoices(token, query=query)
    write_json(out_dir / "recent_invoices.json", invoices)
    print(out_dir)
    return 0


def cmd_freee_build_draft(args: argparse.Namespace) -> int:
    _cfg, project, out_dir = _project_context(args)
    summary_path = out_dir / "monthly_summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    worklog_path = out_dir / "normalized_worklog.csv"
    rows = _read_csv(worklog_path) if worklog_path.exists() else []
    payload = build_draft_payload(project, summary, args.month, rows)
    if args.company_id or os.environ.get("FREEE_COMPANY_ID"):
        payload["company_id"] = args.company_id or os.environ["FREEE_COMPANY_ID"]
    write_json(out_dir / "freee_draft_payload.json", payload)
    print(out_dir / "freee_draft_payload.json")
    return 0


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _thread_start_dates(messages: list[dict[str, Any]]) -> dict[str, Any]:
    dates = {}
    for message in messages:
        ts = str(message.get("ts", ""))
        text = str(message.get("text", ""))
        if not ts or message.get("thread_ts") or "はじめ" not in text:
            continue
        dates[ts] = datetime.fromtimestamp(float(ts.split(".")[0])).date()
    return dates


def cmd_freee_create_draft(args: argparse.Namespace) -> int:
    _cfg, project, out_dir = _project_context(args)
    if not args.execute or os.environ.get("INVOICE_OPS_ALLOW_FREEE_WRITE") != "1":
        print("blocked: use --execute and INVOICE_OPS_ALLOW_FREEE_WRITE=1 after human approval", file=sys.stderr)
        return 3
    payload_path = out_dir / "freee_draft_payload.json"
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    if payload.get("_invoice_ops_note") and not project.get("freee", {}).get("payload_verified"):
        print("blocked: payload is still marked as unverified draft candidate", file=sys.stderr)
        return 3
    data = freee.create_invoice(_access_token(args), payload_for_freee_api(payload))
    write_json(out_dir / "freee_response.json", data)
    write_json(out_dir / "freee_created_draft.json", _created_draft_summary(args.project, args.month, payload, data))
    print(out_dir / "freee_response.json")
    return 0


def cmd_slack_export(args: argparse.Namespace) -> int:
    cfg, project, out_dir = _project_context(args)
    workspace = cfg.slack_workspace(project["slack_workspace"])
    token = slack.token_from_env(workspace["token_env"])
    rows = slack.export_channel_month(
        token,
        project["slack_channel_id"],
        args.month,
        project.get("slack_user_ids"),
        cfg.defaults.get("timezone", "Asia/Tokyo"),
    )
    write_jsonl(out_dir / "raw_slack_messages.jsonl", rows)
    print(out_dir / "raw_slack_messages.jsonl")
    return 0


def cmd_worklog_summarize(args: argparse.Namespace) -> int:
    _cfg, project, out_dir = _project_context(args)
    raw_path = out_dir / "raw_slack_messages.jsonl"
    messages = read_jsonl(raw_path)
    thread_dates = _thread_start_dates(messages)
    rules = ParseRules(
        hour_pattern=project["hour_pattern"],
        date_pattern=project.get("date_pattern"),
        keywords=tuple(project.get("report_keywords", [])),
        hour_divisor=float(project.get("hour_divisor", 1)),
    )
    rows = [
        parsed
        for message in messages
        if (
            parsed := parse_message(
                message,
                rules,
                fallback_date=thread_dates.get(str(message.get("thread_ts", ""))),
            )
        )
    ]
    write_worklog_csv(out_dir / "normalized_worklog.csv", rows)
    summary = summarize_worklog(rows)
    write_json(out_dir / "monthly_summary.json", summary)
    write_json(
        out_dir / "audit_manifest.json",
        audit_manifest(
            args.project,
            args.month,
            [raw_path, out_dir / "normalized_worklog.csv", out_dir / "monthly_summary.json"],
        ),
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def cmd_chrome_import_snapshot(args: argparse.Namespace) -> int:
    _cfg, _project, out_dir = _project_context(args)
    rows = parse_slack_snapshot(args.snapshot)
    out_path = out_dir / "raw_slack_messages.jsonl"
    write_jsonl(out_path, rows)
    write_json(
        out_dir / "chrome_capture_manifest.json",
        {
            "source": "chrome_mcp",
            "snapshot": str(Path(args.snapshot).resolve()),
            "message_count": len(rows),
            "limitations": [
                "Chrome snapshot captures visible UI only.",
                "Use Slack search or per-thread capture to cover a full month.",
            ],
        },
    )
    print(out_path)
    return 0


def cmd_chrome_import_dom(args: argparse.Namespace) -> int:
    _cfg, _project, out_dir = _project_context(args)
    rows = parse_slack_dom_json(args.input)
    out_path = out_dir / "raw_slack_messages.jsonl"
    write_jsonl(out_path, rows)
    write_json(
        out_dir / "chrome_capture_manifest.json",
        {
            "source": "chrome_dom",
            "input": str(Path(args.input).resolve()),
            "message_count": len(rows),
            "limitations": [
                "Chrome DOM capture includes currently rendered Slack messages only.",
                "Use Slack search, date navigation, or per-thread capture to cover a full month.",
            ],
        },
    )
    print(out_path)
    return 0


def _created_draft_summary(project_key: str, month: str, payload: dict[str, Any], response: dict[str, Any]) -> dict[str, Any]:
    invoice = response.get("invoice") if isinstance(response.get("invoice"), dict) else response
    contents = payload.get("invoice_contents", [])
    subtotal = sum(int(item.get("amount", 0)) for item in contents)
    tax = int(round(subtotal * 0.1))
    invoice_id = invoice.get("id") if isinstance(invoice, dict) else None
    return {
        "project": project_key,
        "month": month,
        "invoice_id": invoice_id,
        "invoice_number": invoice.get("invoice_number") if isinstance(invoice, dict) else None,
        "invoice_url": f"https://invoice.secure.freee.co.jp/reports/invoices/{invoice_id}" if invoice_id else None,
        "issue_date": payload.get("issue_date"),
        "payment_due_date": payload.get("payment_date"),
        "subject": payload.get("subject"),
        "line_item_count": len(contents),
        "total_hours": sum(float(item.get("qty", 0)) for item in contents),
        "subtotal_excluding_tax": subtotal,
        "estimated_tax": tax,
        "estimated_total": subtotal + tax,
        "status": "draft_created",
    }


def _previous_month(today: date) -> str:
    year = today.year
    month = today.month - 1
    if month == 0:
        year -= 1
        month = 12
    return f"{year:04d}-{month:02d}"


def _resolve_month(value: str, timezone_name: str) -> str:
    if value != "previous":
        return value
    return _previous_month(datetime.now(ZoneInfo(timezone_name)).date())


def _parse_project_list(raw: str, cfg: AppConfig) -> list[str]:
    if raw == "all":
        return list(cfg.raw.get("projects", {}).keys())
    return [item.strip() for item in raw.split(",") if item.strip()]


def _refresh_token_file_if_requested(cfg: AppConfig, token_file: str | None, refresh: bool) -> None:
    if not refresh or not token_file:
        return
    path = Path(token_file).expanduser()
    data = json.loads(path.read_text(encoding="utf-8"))
    refresh_value = data.get("refresh_token")
    if not refresh_value:
        raise RuntimeError(f"refresh_token is missing in token file: {path}")
    redirect_uri = cfg.defaults.get("freee_redirect_uri")
    refreshed = freee.refresh_token(freee.credentials_from_env(redirect_uri), str(refresh_value))
    _write_token_file(path, refreshed)


def _ensure_automation_ready(project_key: str, project: dict[str, Any], create_draft: bool) -> None:
    if project.get("slack_source") not in {None, "slack_api", "chrome_cdp"}:
        raise RuntimeError(f"{project_key}: unsupported slack_source for monthly automation: {project.get('slack_source')}")
    if not project.get("slack_channel_id"):
        raise RuntimeError(f"{project_key}: slack_channel_id is required")
    if create_draft:
        freee_cfg = project.get("freee", {})
        if not freee_cfg.get("payload_verified"):
            raise RuntimeError(f"{project_key}: freee.payload_verified=true is required before automatic draft creation")
        if not freee_cfg.get("partner_id"):
            raise RuntimeError(f"{project_key}: freee.partner_id is required before automatic draft creation")


def _check_summary_threshold(project_key: str, project: dict[str, Any], summary: dict[str, Any]) -> None:
    automation = project.get("automation", {})
    min_entries = int(automation.get("min_entries", 1))
    min_hours = float(automation.get("min_hours", 0.1))
    if int(summary.get("entry_count", 0)) < min_entries:
        raise RuntimeError(f"{project_key}: entry_count is below threshold: {summary.get('entry_count')} < {min_entries}")
    if float(summary.get("total_hours", 0)) < min_hours:
        raise RuntimeError(f"{project_key}: total_hours is below threshold: {summary.get('total_hours')} < {min_hours}")


def _build_project_payload(cfg: AppConfig, project_key: str, project: dict[str, Any], month: str, out_dir: Path) -> dict[str, Any]:
    raw_path = out_dir / "raw_slack_messages.jsonl"
    if project.get("slack_source") == "chrome_cdp":
        _export_slack_chrome_cdp(cfg, project_key, month, raw_path)
    else:
        workspace = cfg.slack_workspace(project["slack_workspace"])
        token = slack.token_from_env(workspace["token_env"])
        rows = slack.export_channel_month(
            token,
            project["slack_channel_id"],
            month,
            project.get("slack_user_ids"),
            cfg.defaults.get("timezone", "Asia/Tokyo"),
        )
        write_jsonl(raw_path, rows)

    messages = read_jsonl(raw_path)
    thread_dates = _thread_start_dates(messages)
    rules = ParseRules(
        hour_pattern=project["hour_pattern"],
        date_pattern=project.get("date_pattern"),
        keywords=tuple(project.get("report_keywords", [])),
        hour_divisor=float(project.get("hour_divisor", 1)),
    )
    worklog_rows = [
        parsed
        for message in messages
        if (
            parsed := parse_message(
                message,
                rules,
                fallback_date=thread_dates.get(str(message.get("thread_ts", ""))),
            )
        )
    ]
    worklog_path = out_dir / "normalized_worklog.csv"
    summary_path = out_dir / "monthly_summary.json"
    write_worklog_csv(worklog_path, worklog_rows)
    summary = summarize_worklog(worklog_rows)
    write_json(summary_path, summary)
    write_json(out_dir / "audit_manifest.json", audit_manifest(project_key, month, [raw_path, worklog_path, summary_path]))
    _check_summary_threshold(project_key, project, summary)

    payload = build_draft_payload(project, summary, month, worklog_rows)
    company_id = cfg.defaults.get("freee_company_id") or os.environ.get("FREEE_COMPANY_ID")
    if company_id:
        payload["company_id"] = int(company_id)
    write_json(out_dir / "freee_draft_payload.json", payload)
    return payload


def _export_slack_chrome_cdp(cfg: AppConfig, project_key: str, month: str, raw_path: Path) -> None:
    script = Path(__file__).resolve().parents[2] / "tools" / "slack-browser-export.mjs"
    if not script.exists():
        raise RuntimeError(f"Slack Chrome exporter not found: {script}")
    subprocess.run(
        [
            "node",
            str(script),
            "--config",
            str(cfg.path),
            "--project",
            project_key,
            "--month",
            month,
            "--output",
            str(raw_path),
        ],
        check=True,
    )


def _maybe_create_monthly_draft(
    args: argparse.Namespace,
    project_key: str,
    project: dict[str, Any],
    month: str,
    out_dir: Path,
    payload: dict[str, Any],
) -> str:
    if not args.create_draft:
        return "dry-run"
    if os.environ.get("INVOICE_OPS_ALLOW_FREEE_WRITE") != "1":
        raise RuntimeError("INVOICE_OPS_ALLOW_FREEE_WRITE=1 is required for --create-draft")
    if not payload.get("company_id"):
        raise RuntimeError("FREEE_COMPANY_ID or defaults.freee_company_id is required for --create-draft")
    marker = out_dir / "freee_created_draft.json"
    if marker.exists() and not args.force:
        return "skipped_existing_evidence"
    data = freee.create_invoice(_access_token(args), payload_for_freee_api(payload))
    write_json(out_dir / "freee_response.json", data)
    write_json(marker, _created_draft_summary(project_key, month, payload, data))
    return "created"


def cmd_monthly_run(args: argparse.Namespace) -> int:
    cfg = _config(args)
    month = _resolve_month(args.month, cfg.defaults.get("timezone", "Asia/Tokyo"))
    projects = _parse_project_list(args.projects, cfg)
    base = cfg.defaults.get("evidence_dir", "data/evidence")
    results: list[dict[str, Any]] = []
    if args.create_draft:
        try:
            _refresh_token_file_if_requested(cfg, args.token_file, args.refresh_freee_token)
        except Exception as exc:
            results = [
                {"project": project_key, "status": "failed", "error": f"freee token refresh failed: {exc}"}
                for project_key in projects
            ]
            report = {
                "month": month,
                "created_at": datetime.now(ZoneInfo(cfg.defaults.get("timezone", "Asia/Tokyo"))).isoformat(),
                "results": results,
            }
            report_dir = Path(base) / "_monthly_runs"
            report_dir.mkdir(parents=True, exist_ok=True)
            write_json(report_dir / f"{month}.json", report)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            if args.notify:
                macos_notify("invoice-ops monthly failed", f"{month}: freee token refresh failed")
            return 1

    for project_key in projects:
        out_dir = evidence_dir(base, project_key, month)
        try:
            project = cfg.project(project_key)
            _ensure_automation_ready(project_key, project, args.create_draft)
            payload = _build_project_payload(cfg, project_key, project, month, out_dir)
            status = _maybe_create_monthly_draft(args, project_key, project, month, out_dir, payload)
            summary = json.loads((out_dir / "monthly_summary.json").read_text(encoding="utf-8"))
            results.append(
                {
                    "project": project_key,
                    "status": status,
                    "hours": summary.get("total_hours"),
                    "entries": summary.get("entry_count"),
                }
            )
        except Exception as exc:
            results.append({"project": project_key, "status": "failed", "error": str(exc)})

    report = {
        "month": month,
        "created_at": datetime.now(ZoneInfo(cfg.defaults.get("timezone", "Asia/Tokyo"))).isoformat(),
        "results": results,
    }
    report_dir = Path(base) / "_monthly_runs"
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"{month}.json"
    write_json(report_path, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))

    failed = [result for result in results if result["status"] == "failed"]
    created = [result for result in results if result["status"] == "created"]
    skipped = [result for result in results if str(result["status"]).startswith("skipped")]
    if args.notify:
        if failed:
            macos_notify("invoice-ops monthly failed", f"{month}: failed={len(failed)} created={len(created)}")
        else:
            macos_notify("invoice-ops monthly done", f"{month}: created={len(created)} skipped={len(skipped)}")
    return 1 if failed else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="invoice-ops")
    parser.add_argument("--config", default="config/projects.json")
    sub = parser.add_subparsers(required=True)

    freee_parser = sub.add_parser("freee")
    freee_sub = freee_parser.add_subparsers(required=True)
    auth = freee_sub.add_parser("auth-url")
    auth.add_argument("--client-id")
    auth.add_argument("--redirect-uri")
    auth.add_argument("--state", required=True)
    auth.set_defaults(func=cmd_freee_auth_url)

    oauth_login = freee_sub.add_parser("oauth-login")
    oauth_login.add_argument("--redirect-uri")
    oauth_login.add_argument("--state")
    oauth_login.add_argument("--timeout", type=int, default=300)
    oauth_login.add_argument("--output", default="~/.config/invoice-ops/freee-token.json")
    oauth_login.set_defaults(func=cmd_freee_oauth_login)

    exchange = freee_sub.add_parser("exchange-code")
    exchange.add_argument("--code", required=True)
    exchange.add_argument("--redirect-uri")
    exchange.add_argument("--output", help="repo外のtoken保存先。例: ~/.config/invoice-ops/freee-token.json")
    exchange.set_defaults(func=cmd_freee_exchange_code)

    refresh = freee_sub.add_parser("refresh-token")
    refresh.add_argument("--refresh-token")
    refresh.add_argument("--redirect-uri")
    refresh.add_argument("--output", help="repo外のtoken保存先。例: ~/.config/invoice-ops/freee-token.json")
    refresh.set_defaults(func=cmd_freee_refresh_token)

    templates = freee_sub.add_parser("list-templates")
    templates.add_argument("--access-token")
    templates.add_argument("--token-file")
    templates.set_defaults(func=cmd_freee_list_templates)

    invoices = freee_sub.add_parser("list-invoices")
    invoices.add_argument("--access-token")
    invoices.add_argument("--token-file")
    invoices.add_argument("--company-id")
    invoices.set_defaults(func=cmd_freee_list_invoices)

    build = freee_sub.add_parser("build-draft")
    build.add_argument("--project", required=True)
    build.add_argument("--month", required=True)
    build.add_argument("--company-id")
    build.set_defaults(func=cmd_freee_build_draft)

    reference = freee_sub.add_parser("save-reference")
    reference.add_argument("--access-token")
    reference.add_argument("--token-file")
    reference.add_argument("--company-id")
    reference.add_argument("--output-dir", default="data/freee_reference")
    reference.set_defaults(func=cmd_freee_save_reference)

    create = freee_sub.add_parser("create-draft")
    create.add_argument("--project", required=True)
    create.add_argument("--month", required=True)
    create.add_argument("--access-token")
    create.add_argument("--token-file")
    create.add_argument("--execute", action="store_true")
    create.set_defaults(func=cmd_freee_create_draft)

    slack_parser = sub.add_parser("slack")
    slack_sub = slack_parser.add_subparsers(required=True)
    export = slack_sub.add_parser("export")
    export.add_argument("--project", required=True)
    export.add_argument("--month", required=True)
    export.set_defaults(func=cmd_slack_export)

    worklog = sub.add_parser("worklog")
    worklog_sub = worklog.add_subparsers(required=True)
    summarize = worklog_sub.add_parser("summarize")
    summarize.add_argument("--project", required=True)
    summarize.add_argument("--month", required=True)
    summarize.set_defaults(func=cmd_worklog_summarize)

    chrome = sub.add_parser("chrome")
    chrome_sub = chrome.add_subparsers(required=True)
    import_snapshot = chrome_sub.add_parser("import-snapshot")
    import_snapshot.add_argument("--project", required=True)
    import_snapshot.add_argument("--month", required=True)
    import_snapshot.add_argument("--snapshot", required=True)
    import_snapshot.set_defaults(func=cmd_chrome_import_snapshot)

    import_dom = chrome_sub.add_parser("import-dom")
    import_dom.add_argument("--project", required=True)
    import_dom.add_argument("--month", required=True)
    import_dom.add_argument("--input", required=True)
    import_dom.set_defaults(func=cmd_chrome_import_dom)

    monthly = sub.add_parser("monthly")
    monthly_sub = monthly.add_subparsers(required=True)
    run = monthly_sub.add_parser("run")
    run.add_argument("--month", default="previous", help="YYYY-MM or previous")
    run.add_argument("--projects", default="all", help="comma-separated project keys or all")
    run.add_argument("--create-draft", action="store_true")
    run.add_argument("--force", action="store_true", help="ignore local created marker and create again")
    run.add_argument("--access-token")
    run.add_argument("--token-file", default=os.path.expanduser("~/.config/invoice-ops/freee-token.json"))
    run.add_argument("--refresh-freee-token", action="store_true")
    run.add_argument("--notify", action="store_true")
    run.set_defaults(func=cmd_monthly_run)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
