"""Parsing, grouping and scoring logic for gsc-cannibal (stdlib only)."""

from __future__ import annotations

import csv
import io
import json
import os
import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urlsplit

# --------------------------------------------------------------------------
# data model
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Row:
    """One query/page pair from a Search Console export."""

    query: str
    page: str
    clicks: int = 0
    impressions: int = 0
    ctr: float = 0.0  # fraction, 0.04 == 4%
    position: float = 0.0


@dataclass
class PageStat:
    page: str
    clicks: int
    impressions: int
    position: float

    @property
    def ctr(self) -> float:
        return self.clicks / self.impressions if self.impressions else 0.0


@dataclass
class Finding:
    query: str
    total_impressions: int
    total_clicks: int
    pages: List[PageStat]
    winner: PageStat
    shadows: List[PageStat]
    wasted_impressions: int
    score: float
    kind: str
    suggestion: str
    potential_clicks: float = 0.0


@dataclass
class PairCluster:
    """One page pair that cannibalises across several queries."""

    pages: Tuple[str, str]
    queries: List[str]
    total_wasted: int
    potential_clicks: float
    kind: str
    suggestion: str
    findings: List[Finding]


def finding_key(f: Finding) -> Tuple[str, Tuple[str, str]]:
    """Stable identity of a finding: the query plus its primary page pair.

    Insensitive to which page currently wins, so a swap between runs is not
    reported as a brand new problem.
    """
    pair = tuple(sorted((f.winner.page, f.shadows[0].page)))
    return f.query, pair  # type: ignore[return-value]


# --------------------------------------------------------------------------
# tolerant parsing
# --------------------------------------------------------------------------

_QUERY_KEYS = (
    "query", "queries", "search query", "search queries", "top queries",
    "検索クエリ", "検索キーワード", "キーワード", "クエリ",
)
_PAGE_KEYS = (
    "page", "pages", "top pages", "landing page", "landing pages", "url",
    "ページ", "ランディング ページ", "トップ ページ", "url",
)
_CLICK_KEYS = ("clicks", "click", "クリック数", "クリック")
_IMPR_KEYS = ("impressions", "impression", "表示回数", "表示")
_CTR_KEYS = ("ctr", "ctr (%)", "ctr%", "ctr (ratio)", "ctr (小数)", "ctr (割合)")
_POS_KEYS = ("position", "avg position", "average position", "掲載順位", "平均掲載順位", "順位")

_NUM_RE = re.compile(r"-?\d+(?:[.,]\d+)*")


def _norm_key(k: str) -> str:
    k = (k or "").replace("\ufeff", "").strip().lower()
    return re.sub(r"\s+", " ", k)


def _to_int(v: object) -> int:
    if v is None:
        return 0
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float)):
        return int(round(v))
    s = str(v).strip().replace(",", "")
    if not s:
        return 0
    m = _NUM_RE.search(s)
    return int(round(float(m.group(0)))) if m else 0


def _to_float(v: object, default: float = 0.0) -> float:
    if v is None:
        return default
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    s = str(v).strip().replace(",", "")
    if not s:
        return default
    m = _NUM_RE.search(s)
    return float(m.group(0)) if m else default


def _to_ctr(v: object) -> float:
    """Accept '3.91%', '0.0391' and '3.91' (as percent) alike."""
    if v is None:
        return 0.0
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        f = float(v)
        return f / 100.0 if f > 1 else f
    s = str(v).strip()
    pct = s.endswith("%")
    f = _to_float(s.replace("%", ""), 0.0)
    if pct:
        return f / 100.0
    return f / 100.0 if f > 1 else f


def _detect(headers: Sequence[str]) -> Optional[Dict[str, int]]:
    norm = [_norm_key(h) for h in headers]

    def pick(cands: Sequence[str]) -> Optional[int]:
        for c in cands:
            if c in norm:
                return norm.index(c)
        # substring fallback ("top pages" in "top pages by clicks")
        for i, h in enumerate(norm):
            for c in cands:
                if len(c) > 3 and c in h:
                    return i
        return None

    q, p = pick(_QUERY_KEYS), pick(_PAGE_KEYS)
    if q is None or p is None or q == p:
        return None
    return {
        "query": q,
        "page": p,
        "clicks": pick(_CLICK_KEYS),
        "impressions": pick(_IMPR_KEYS),
        "ctr": pick(_CTR_KEYS),
        "position": pick(_POS_KEYS),
    }


def _row_from_cells(cells: Sequence[object], idx: Dict[str, int]) -> Optional[Row]:
    def get(key: str) -> object:
        j = idx.get(key)
        return cells[j] if j is not None and j < len(cells) else None

    query = str(get("query") or "").strip()
    page = str(get("page") or "").strip()
    if not query or not page:
        return None
    return Row(
        query=query,
        page=page,
        clicks=_to_int(get("clicks")),
        impressions=_to_int(get("impressions")),
        ctr=_to_ctr(get("ctr")),
        position=_to_float(get("position"), 0.0),
    )


def _from_json(data: object) -> List[Row]:
    """Handle the Search Analytics API shape: {"rows":[{keys:[q,p], ...}]}."""
    if isinstance(data, dict):
        for key in ("rows", "results"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            data = [data]
    if not isinstance(data, list):
        return []
    rows: List[Row] = []
    for item in data if isinstance(data, list) else []:
        if isinstance(item, dict) and isinstance(item.get("rows"), list):
            rows.extend(_from_json(item["rows"]))
            continue
        if isinstance(item, dict):
            keys = item.get("keys")
            if isinstance(keys, list) and len(keys) >= 2:
                query, page = str(keys[0]), str(keys[1])
            else:
                query = str(item.get("query") or item.get("Query") or "")
                page = str(item.get("page") or item.get("Page") or item.get("url") or "")
            if not query or not page:
                continue
            rows.append(
                Row(
                    query=query,
                    page=page,
                    clicks=_to_int(item.get("clicks")),
                    impressions=_to_int(item.get("impressions")),
                    ctr=_to_ctr(item.get("ctr")),
                    position=_to_float(item.get("position"), 0.0),
                )
            )
    return rows


def load_rows(path: str) -> List[Row]:
    """Load query/page rows from a CSV, TSV or JSON export."""
    with open(os.path.expanduser(path), "rb") as fh:
        raw = fh.read()
    text = raw.decode("utf-8-sig", errors="replace")

    if path.lower().endswith(".json") or text.lstrip()[:1] in "[{":
        try:
            rows = _from_json(json.loads(text))
            if rows:
                return rows
        except json.JSONDecodeError:
            pass

    sample = text[:4096]
    delim = "\t" if (sample.count("\t") > sample.count(",")) else ","
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    rows: List[Row] = []
    idx: Optional[Dict[str, int]] = None
    for cells in reader:
        if not any(str(c).strip() for c in cells):
            continue
        if idx is None:
            found = _detect(cells)
            if found:
                idx = found
            continue
        row = _row_from_cells(cells, idx)
        if row:
            rows.append(row)
    if idx is None:
        raise ValueError(
            "Could not find query + page columns. Expected headers such as "
            "'Query' and 'Top pages' (or 'query'/'page')."
        )
    return rows


# --------------------------------------------------------------------------
# aggregation + scoring
# --------------------------------------------------------------------------

# URL-shape relations between two pages that hint at duplicate intent
_PREFIX_SEPS = ("/", "-", "_", ".")


def normalize_page(page: str, *, keep_fragments: bool = False, strip_params: bool = False) -> str:
    """Canonicalise a page URL for grouping.

    Search Console reports `#anchor` fragments as separate pages, so the same
    article can show up 10+ times for one query. Fragments are dropped by
    default; pass keep_fragments=True to see anchor-level rows.
    """
    p = page.strip()
    if not keep_fragments:
        p = p.split("#", 1)[0]
    if strip_params and "?" in p:
        p = p.split("?", 1)[0]
    if p.endswith("/index.html"):
        p = p[: -len("index.html")]
    return p


def normalize_rows(
    rows: Iterable[Row],
    *,
    keep_fragments: bool = False,
    strip_params: bool = False,
) -> List[Row]:
    out: List[Row] = []
    for r in rows:
        page = normalize_page(r.page, keep_fragments=keep_fragments, strip_params=strip_params)
        if not page or not r.query:
            continue
        out.append(
            Row(
                query=r.query.strip(),
                page=page,
                clicks=r.clicks,
                impressions=r.impressions,
                ctr=r.ctr,
                position=r.position,
            )
        )
    return out


def _path(url: str) -> str:
    parts = urlsplit(url if "://" in url else "//" + url)
    host = parts.netloc.lower().removeprefix("www.")
    path = parts.path.rstrip("/").lower()
    return (host + path) if host else path


def url_relation(a: str, b: str) -> Optional[str]:
    """Describe how two page URLs relate, or None if unrelated."""
    pa, pb = _path(a), _path(b)
    if pa == pb:
        return "same-url"
    for suffix in ("/amp", "/print", "/index.html"):
        sa = pa[:-len(suffix)] if pa.endswith(suffix) else pa
        sb = pb[:-len(suffix)] if pb.endswith(suffix) else pb
        if sa == sb:
            return "mirror"
    if pa.startswith(pb + "/") or pb.startswith(pa + "/"):
        return "hierarchy"
    if pa.startswith(pb) or pb.startswith(pa):
        tail = pa[len(pb):] if pa.startswith(pb) else pb[len(pa):]
        if tail[:1] in _PREFIX_SEPS and tail[1:].isdigit():
            return "numbered"
        if tail[:1] == "/":
            return "hierarchy"
        if tail[:1] in _PREFIX_SEPS and len(tail) > 1:
            return "slug-variant"
    return None


def aggregate(rows: Iterable[Row]) -> Dict[str, List[PageStat]]:
    """Group rows by query, summing duplicate query/page pairs."""
    buckets: Dict[str, Dict[str, List[float]]] = {}
    for r in rows:
        per_query = buckets.setdefault(r.query, {})
        acc = per_query.setdefault(r.page, [0.0, 0.0, 0.0])  # clicks, impr, pos*impr
        acc[0] += r.clicks
        acc[1] += r.impressions
        acc[2] += (r.position or 0.0) * max(r.impressions, 1)
    out: Dict[str, List[PageStat]] = {}
    for query, pages in buckets.items():
        stats = []
        for page, (clicks, impr, pos_imp) in pages.items():
            stats.append(
                PageStat(
                    page=page,
                    clicks=int(round(clicks)),
                    impressions=int(round(impr)),
                    position=round(pos_imp / max(impr, 1), 2),
                )
            )
        stats.sort(key=lambda p: (-p.clicks, p.position or 999))
        out[query] = stats
    return out


def _shadow_kind(winner: PageStat, shadow: PageStat) -> str:
    rel = url_relation(winner.page, shadow.page)
    if rel in ("same-url", "mirror", "numbered", "slug-variant"):
        return "duplicate-url"
    gap = abs(shadow.position - winner.position)
    if shadow.position <= 10 and gap <= 3:
        return "close-rank"
    return "weak-shadow"


_SUGGESTIONS = {
    "duplicate-url": (
        "URLs look like near duplicates. Keep one, 301/canonical the other, "
        "and rewrite the duplicate's title to target a different query."
    ),
    "close-rank": (
        "Both pages rank side by side for the same query. Pick one target and "
        "fold the other into it (consolidate or canonical), or make the intents "
        "clearly different."
    ),
    "weak-shadow": (
        "Shadow page sits well behind the winner. Either link it to the winner "
        "as a supporting page, or consolidate its unique content and 301 it."
    ),
}


def classify(winner: PageStat, shadows: Sequence[PageStat]) -> Tuple[str, str]:
    kinds = [_shadow_kind(winner, s) for s in shadows]
    for preferred in ("duplicate-url", "close-rank", "weak-shadow"):
        if preferred in kinds:
            return preferred, _SUGGESTIONS[preferred]
    return "weak-shadow", _SUGGESTIONS["weak-shadow"]


def find_cannibals(
    rows: Iterable[Row],
    *,
    min_impressions: int = 10,
    min_page_impressions: int = 1,
    min_share: float = 0.05,
    max_position: float = 100.0,
    ignore_query_regex: Optional[str] = None,
) -> List[Finding]:
    """Return queries served by 2+ pages, highest wasted impressions first."""
    ignore = re.compile(ignore_query_regex, re.I) if ignore_query_regex else None
    findings: List[Finding] = []
    for query, pages in aggregate(rows).items():
        if ignore and ignore.search(query):
            continue
        total_impr = sum(p.impressions for p in pages)
        total_clicks = sum(p.clicks for p in pages)
        if len(pages) < 2 or total_impr < min_impressions:
            continue
        eligible = [
            p for p in pages
            if p.impressions >= min_page_impressions
            and p.position > 0
            and p.position <= max_position
        ]
        if len(eligible) < 2:
            continue
        winner = max(eligible, key=lambda p: (p.impressions, p.clicks, -p.position))
        shadows = [
            p for p in eligible
            if p is not winner and p.impressions / total_impr >= min_share
        ]
        # the winner itself must carry real weight; ignore noise rows
        if not shadows or winner.impressions / total_impr < min_share:
            continue
        wasted = total_impr - winner.impressions
        kind, suggestion = classify(winner, shadows)
        # what those wasted impressions would be worth at the query's observed
        # CTR: a click-denominated score ranks by traffic you can recover.
        # Query-level CTR (not one page's) so 1 click / 2 impressions cannot
        # inflate a finding.
        ctr = (total_clicks / total_impr) if total_impr else 0.0
        findings.append(
            Finding(
                query=query,
                total_impressions=total_impr,
                total_clicks=total_clicks,
                pages=pages,
                winner=winner,
                shadows=shadows,
                wasted_impressions=wasted,
                score=round(wasted * ctr, 2),
                kind=kind,
                suggestion=suggestion,
                potential_clicks=round(wasted * ctr, 2),
            )
        )
    findings.sort(
        key=lambda f: (-f.potential_clicks, -f.wasted_impressions, f.query)
    )
    return findings


def cluster_by_pair(findings: Sequence[Finding]) -> List[PairCluster]:
    """Collapse findings that share the same page pair into one fix target.

    One page pair can cannibalise on 15 queries; acting on it is a single job,
    so the pair view sums the damage and lists the queries.
    """
    buckets: Dict[Tuple[str, str], List[Finding]] = {}
    for f in findings:
        key = tuple(sorted((f.winner.page, f.shadows[0].page)))
        buckets.setdefault(key, []).append(f)  # type: ignore[arg-type]
    clusters: List[PairCluster] = []
    for pages, fs in buckets.items():
        fs.sort(key=lambda f: (-f.potential_clicks, -f.wasted_impressions))
        kinds = [f.kind for f in fs]
        kind = max(("duplicate-url", "close-rank", "weak-shadow"), key=kinds.count)
        clusters.append(
            PairCluster(
                pages=pages,  # type: ignore[arg-type]
                queries=[f.query for f in fs],
                total_wasted=sum(f.wasted_impressions for f in fs),
                potential_clicks=round(sum(f.potential_clicks for f in fs), 2),
                kind=kind,
                suggestion=fs[0].suggestion,
                findings=fs,
            )
        )
    clusters.sort(key=lambda c: (-c.potential_clicks, -c.total_wasted, c.pages))
    return clusters
