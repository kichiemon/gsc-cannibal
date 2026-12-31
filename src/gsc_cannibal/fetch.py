"""Optional direct fetch from the Search Console API (stdlib only).

Two auth modes, no Google SDK required:
  * an OAuth token JSON file (client_id + client_secret + refresh_token)
  * a raw short-lived access token (--access-token / $GSC_ACCESS_TOKEN)
"""

from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
from datetime import date, timedelta
from typing import List, Optional

from .core import Row

DEFAULT_TOKEN_PATH = os.path.expanduser("~/.gsc-cannibal/token.json")
API = "https://searchconsole.googleapis.com/webmasters/v3/sites/{site}/searchAnalytics/query"


def _load_access_token(token_path: Optional[str]) -> str:
    path = os.path.expanduser(token_path or os.environ.get("GSC_TOKEN_JSON") or DEFAULT_TOKEN_PATH)
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"token file not found: {path}\n"
            "Provide --access-token, set $GSC_ACCESS_TOKEN, or point --token-file at a "
            "token JSON with client_id/client_secret/refresh_token."
        )
    tok = json.load(open(path))
    if tok.get("access_token") and tok.get("expires_at", 0) > time.time() + 60:
        return tok["access_token"]
    if tok.get("token") and tok.get("expires_at", 0) > time.time() + 60:
        return tok["token"]
    if not all(tok.get(k) for k in ("client_id", "client_secret", "refresh_token")):
        raise ValueError(f"{path} has no refresh_token flow; pass --access-token instead")
    body = urllib.parse.urlencode({
        "client_id": tok["client_id"],
        "client_secret": tok["client_secret"],
        "refresh_token": tok["refresh_token"],
        "grant_type": "refresh_token",
    }).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=body)
    with urllib.request.urlopen(req, timeout=30) as r:
        new = json.loads(r.read().decode())
    tok["access_token"] = new["access_token"]
    tok["expires_at"] = time.time() + int(new.get("expires_in", 3600)) - 60
    try:
        os.chmod(path, 0o600)
        json.dump(tok, open(path, "w"), indent=2)
    except OSError:
        pass
    return tok["access_token"]


def fetch_rows(
    site: str,
    *,
    days: int = 90,
    access_token: Optional[str] = None,
    token_file: Optional[str] = None,
    data_state: str = "all",
    row_limit: int = 25000,
    end_date: Optional[date] = None,
) -> List[Row]:
    """Pull dimensions=[query, page] rows for the last `days` days.

    Google finalises data with a ~3 day lag, so the window ends 3 days back.
    """
    token = access_token or os.environ.get("GSC_ACCESS_TOKEN") or _load_access_token(token_file)
    end = end_date or (date.today() - timedelta(days=3))
    start = end - timedelta(days=max(days, 1) - 1)
    url = API.format(site=urllib.parse.quote(site, safe=""))
    rows: List[Row] = []
    start_row = 0
    while True:
        payload = {
            "startDate": start.isoformat(),
            "endDate": end.isoformat(),
            "dimensions": ["query", "page"],
            "rowLimit": row_limit,
            "startRow": start_row,
            "dataState": data_state,
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode(),
            headers={
                "Authorization": "Bearer " + token,
                "Content-Type": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=120) as r:
            batch = json.loads(r.read().decode()).get("rows", [])
        for item in batch:
            keys = item.get("keys", ["", ""])
            rows.append(
                Row(
                    query=str(keys[0]),
                    page=str(keys[1]) if len(keys) > 1 else "",
                    clicks=int(item.get("clicks", 0)),
                    impressions=int(item.get("impressions", 0)),
                    ctr=float(item.get("ctr", 0.0)),
                    position=float(item.get("position", 0.0)),
                )
            )
        if len(batch) < row_limit:
            break
        start_row += row_limit
    return [r for r in rows if r.query and r.page]
