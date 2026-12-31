"""Renderings: terminal table, markdown, json, csv."""

from __future__ import annotations

import csv
import io
import json
import unicodedata
from typing import List, Sequence

from .core import Finding, PageStat

# --------------------------------------------------------------------------
# terminal helpers (CJK-aware)
# --------------------------------------------------------------------------


def _w(s: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in s)


def _fit(s: str, width: int) -> str:
    if _w(s) <= width:
        return s + " " * (width - _w(s))
    out, total = [], 0
    for ch in s:
        cw = 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
        if total + cw > width - 1:
            break
        out.append(ch)
        total += cw
    return "".join(out) + "…" + " " * (width - total - 1)


def _pad_left(s: str, width: int) -> str:
    return " " * max(0, width - _w(s)) + s


def _short_page(page: str) -> str:
    """Show path only when it is a URL."""
    if "://" in page:
        rest = page.split("://", 1)[1]
        slash = rest.find("/")
        return rest[slash:] if slash >= 0 else rest
    return page


def _pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def to_table(
    findings: Sequence[Finding],
    *,
    total_rows: int = 0,
    total_queries: int = 0,
    limit: int = 20,
    expand: bool = False,
) -> str:
    lines: List[str] = []
    head = (
        f"{len(findings)} queries served by 2+ pages"
        + (f" (from {total_queries:,} queries / {total_rows:,} rows)" if total_rows else "")
    )
    lines.append(head)
    if not findings:
        lines.append("")
        lines.append("No cannibalization above the thresholds. Try --min-impressions 5.")
        return "\n".join(lines) + "\n"

    shown = findings[:limit]
    code_w = 8
    lines.append("")
    lines.append(
        f"{'#':>3}  {'SCORE':>6}  {'IMPR':>6}  {'KIND':<14}  {'QUERY':<34}  WINNER / SHADOWS"
    )
    for i, f in enumerate(shown, 1):
        lines.append(
            f"{i:>3}  {f.score:>6.0f}  {f.total_impressions:>6}  "
            f"{f.kind:<14}  {_fit(f.query, 34)}  "
            f"{_short_page(f.winner.page)}  pos {f.winner.position:.1f} "
            f"({f.winner.clicks} clk, {_pct(f.winner.impressions / f.total_impressions)})"
        )
        shadow_list = f.pages if expand else f.shadows
        for p in shadow_list:
            if p is f.winner:
                continue
            lines.append(
                f"{'':>3}  {'':>6}  {'':>6}  {'':<14}  {'':<34}  └ "
                f"{_short_page(p.page)}  pos {p.position:.1f} "
                f"({p.clicks} clk, {_pct(p.impressions / f.total_impressions)})"
            )
        if expand:
            lines.append(f"{'':>3}  → {f.suggestion}")
    if len(findings) > limit:
        lines.append("")
        lines.append(f"... and {len(findings) - limit} more (use --limit or --md/--csv)")
    return "\n".join(lines) + "\n"


def to_markdown(
    findings: Sequence[Finding],
    *,
    total_rows: int = 0,
    total_queries: int = 0,
    limit: int = 50,
) -> str:
    out: List[str] = ["## Keyword cannibalization report", ""]
    out.append(
        f"- queries served by 2+ pages: **{len(findings)}**"
        + (f" (from {total_queries:,} queries, {total_rows:,} query/page rows)" if total_rows else "")
    )
    out.append("")
    for i, f in enumerate(findings[:limit], 1):
        out.append(f"### {i}. {f.query} — {f.kind}")
        out.append("")
        out.append(f"*{f.total_impressions:,} impressions · {f.total_clicks:,} clicks · "
                   f"{f.wasted_impressions:,} impressions spent on non-winning pages*")
        out.append("")
        out.append("| page | clicks | impressions | share | position | role |")
        out.append("| :--- | ---: | ---: | ---: | ---: | :--- |")
        for p in f.pages:
            role = "winner" if p is f.winner else ("shadow" if p in f.shadows else "-")
            share = p.impressions / f.total_impressions if f.total_impressions else 0
            out.append(
                f"| {_short_page(p.page)} | {p.clicks} | {p.impressions} | "
                f"{_pct(share)} | {p.position:.1f} | {role} |"
            )
        out.append("")
        out.append(f"**Fix**: {f.suggestion}")
        out.append("")
    return "\n".join(out) + "\n"


def to_json(findings: Sequence[Finding], **meta) -> str:
    payload = {
        "meta": {k: v for k, v in meta.items() if v is not None},
        "findings": [
            {
                "query": f.query,
                "kind": f.kind,
                "score": f.score,
                "total_impressions": f.total_impressions,
                "total_clicks": f.total_clicks,
                "wasted_impressions": f.wasted_impressions,
                "suggestion": f.suggestion,
                "winner": _page_dict(f.winner, f.total_impressions),
                "shadows": [_page_dict(p, f.total_impressions) for p in f.shadows],
                "pages": [_page_dict(p, f.total_impressions) for p in f.pages],
            }
            for f in findings
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def _page_dict(p: PageStat, total: int) -> dict:
    return {
        "page": p.page,
        "clicks": p.clicks,
        "impressions": p.impressions,
        "share": round(p.impressions / total, 4) if total else 0.0,
        "position": p.position,
        "ctr": round(p.ctr, 4),
    }


def to_csv(findings: Sequence[Finding]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow([
        "query", "kind", "score", "query_impressions", "query_clicks",
        "winner_page", "winner_position", "winner_impressions",
        "shadow_page", "shadow_position", "shadow_impressions", "shadow_share",
        "suggestion",
    ])
    for f in findings:
        for s in f.shadows:
            w.writerow([
                f.query, f.kind, f"{f.score:.0f}", f.total_impressions, f.total_clicks,
                f.winner.page, f"{f.winner.position:.1f}", f.winner.impressions,
                s.page, f"{s.position:.1f}", s.impressions,
                f"{s.impressions / f.total_impressions:.3f}" if f.total_impressions else "",
                f.suggestion,
            ])
    return buf.getvalue()
