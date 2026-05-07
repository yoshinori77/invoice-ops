from __future__ import annotations

import os
import urllib.parse
from dataclasses import dataclass
from typing import Any

from .http import request_json

AUTH_BASE = "https://accounts.secure.freee.co.jp/public_api"
API_BASE = "https://api.freee.co.jp"
IV_BASE = f"{API_BASE}/iv"


@dataclass(frozen=True)
class FreeeCredentials:
    client_id: str
    client_secret: str
    redirect_uri: str


def credentials_from_env(redirect_uri: str) -> FreeeCredentials:
    client_id = os.environ.get("FREEE_CLIENT_ID", "")
    client_secret = os.environ.get("FREEE_CLIENT_SECRET", "")
    if not client_id or not client_secret:
        raise RuntimeError("FREEE_CLIENT_ID and FREEE_CLIENT_SECRET are required")
    return FreeeCredentials(client_id=client_id, client_secret=client_secret, redirect_uri=redirect_uri)


def build_auth_url(client_id: str, redirect_uri: str, state: str) -> str:
    query = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "state": state,
        "prompt": "select_company",
    }
    return f"{AUTH_BASE}/authorize?{urllib.parse.urlencode(query)}"


def exchange_code(creds: FreeeCredentials, code: str) -> dict[str, Any]:
    return request_json(
        "POST",
        f"{AUTH_BASE}/token",
        form={
            "grant_type": "authorization_code",
            "client_id": creds.client_id,
            "client_secret": creds.client_secret,
            "code": code,
            "redirect_uri": creds.redirect_uri,
        },
    )


def refresh_token(creds: FreeeCredentials, refresh_token_value: str) -> dict[str, Any]:
    return request_json(
        "POST",
        f"{AUTH_BASE}/token",
        form={
            "grant_type": "refresh_token",
            "client_id": creds.client_id,
            "client_secret": creds.client_secret,
            "refresh_token": refresh_token_value,
        },
    )


def bearer_headers(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


def list_companies(access_token: str) -> dict[str, Any]:
    return request_json("GET", f"{API_BASE}/api/1/companies", headers=bearer_headers(access_token))


def list_invoice_templates(access_token: str) -> dict[str, Any]:
    return request_json("GET", f"{IV_BASE}/invoices/templates", headers=bearer_headers(access_token))


def list_invoices(access_token: str, query: dict[str, Any] | None = None) -> dict[str, Any]:
    return request_json("GET", f"{IV_BASE}/invoices", headers=bearer_headers(access_token), query=query)


def get_invoice(access_token: str, invoice_id: str) -> dict[str, Any]:
    return request_json("GET", f"{IV_BASE}/invoices/{invoice_id}", headers=bearer_headers(access_token))


def create_invoice(access_token: str, payload: dict[str, Any]) -> dict[str, Any]:
    return request_json("POST", f"{IV_BASE}/invoices", headers=bearer_headers(access_token), json_body=payload)
