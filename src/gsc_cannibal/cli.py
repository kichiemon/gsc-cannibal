"""Command line interface for gsc-cannibal."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Dict, List, Optional, Set, Tuple

from . import __version__
from .core import find_cannibals, load_rows, normalize_rows, finding_key, cluster_by_pair
from .report import to_csv, to_json, to_markdown, to_pairs_table, to_table

Key = Tuple[str, Tuple[str, str]]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="gsc-cannibal",
        description=(
            "Find keywords where two or more of your pages fight for the same "
            "Search Console impressions (keyword cannibalization)."
        ),
    )
    p.add_argument(
        "input", nargs="?",
        help="GSC export with query+page columns (.csv/.tsv/.json), or omit with --site",
    )
    p.add_argument("--site", help="GSC property to query live, e.g. sc-domain:example.com")
    p.add_argument("--days", type=int, default=90, help="days to pull with --site (default 90)")
    p.add_argument("--token-file", help="OAuth token JSON for --site")
    p.add_argument("--access-token", help="raw GSC access token for --site")
    p.add_argument("--min-impressions", type=int, default=10,
                   help="minimum impressions for a query to be considered (default 10)")
    p.add_argument("--min-page-impressions", type=int, default=1,
                   help="minimum impressions for a page to count as a competitor (default 1)")
    p.add_argument("--min-share", type=float, default=0.05,
                   help="minimum share of query impressions per page, 0-1 (default 0.05)")
    p.add_argument("--max-position", type=float, default=100.0,
                   help="ignore pages ranking worse than this (default 100)")
    p.add_argument("--ignore-query-regex", help="skip queries matching this regex")
    p.add_argument("--keep-fragments", action="store_true",
                   help="treat #anchor URLs as separate pages (default: merge them)")
    p.add_argument("--strip-params", action="store_true",
                   help="drop ?query strings from page URLs before grouping")
    p.add_argument("--limit", type=int, default=20, help="findings to show (default 20)")
    p.add_argument("--expand", action="store_true",
                   help="terminal output: list every page per finding + the fix")
    p.add_argument("--pairs", action="store_true",
                   help="group findings by page pair: one work item per pair")
    p.add_argument("--compare", metavar="BASELINE.json",
                   help="previous --json output; marks findings new since then")
    p.add_argument("--fail-on-new", action="store_true",
                   help="exit 3 when --compare finds new cannibalization")
    p.add_argument("--md", action="store_true", help="markdown report")
    p.add_argument("--json", action="store_true", help="JSON report")
    p.add_argument("--csv", action="store_true", help="one row per shadow page")
    p.add_argument("-v", "--version", action="version", version=f"gsc-cannibal {__version__}")
    return p


def _baseline_keys(path: str) -> Set[Key]:
    with open(os.path.expanduser(path), encoding="utf-8") as fh:
        data = json.load(fh)
    keys: Set[Key] = set()
    for f in data.get("findings", []):
        winner = (f.get("winner") or {}).get("page", "")
        shadows = f.get("shadows") or []
        shadow = shadows[0].get("page", "") if shadows else ""
        if f.get("query") and winner and shadow:
            keys.add((f["query"], tuple(sorted((winner, shadow)))))
    return keys


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)

    if args.site:
        from .fetch import fetch_rows

        try:
            rows = fetch_rows(
                args.site, days=args.days,
                access_token=args.access_token, token_file=args.token_file,
            )
        except Exception as exc:  # network / auth problems: report, don't traceback
            print(f"gsc-cannibal: fetch failed: {exc}", file=sys.stderr)
            return 2
    elif args.input:
        try:
            rows = load_rows(args.input)
        except (OSError, ValueError) as exc:
            print(f"gsc-cannibal: {exc}", file=sys.stderr)
            return 2
    else:
        build_parser().print_help()
        return 2

    if not rows:
        print("gsc-cannibal: no query/page rows found in the input", file=sys.stderr)
        return 1

    rows = normalize_rows(
        rows, keep_fragments=args.keep_fragments, strip_params=args.strip_params
    )

    findings = find_cannibals(
        rows,
        min_impressions=args.min_impressions,
        min_page_impressions=args.min_page_impressions,
        min_share=args.min_share,
        max_position=args.max_position,
        ignore_query_regex=args.ignore_query_regex,
    )
    unique_queries = len({r.query for r in rows})
    clusters = cluster_by_pair(findings)

    statuses: Dict[Key, str] = {}
    new_keys: Optional[Set[Key]] = None
    resolved: List[Key] = []
    if args.compare:
        try:
            prev = _baseline_keys(args.compare)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            print(f"gsc-cannibal: cannot read baseline: {exc}", file=sys.stderr)
            return 2
        cur = {finding_key(f) for f in findings}
        new_keys = cur - prev
        resolved = sorted(prev - cur)
        for f in findings:
            statuses[finding_key(f)] = "new" if finding_key(f) in new_keys else "persisting"

    meta = {
        "rows": len(rows),
        "queries": unique_queries,
        "finding_count": len(findings),
        "pair_count": len(clusters),
        "source": args.site or args.input,
        "days": args.days if args.site else None,
        "min_impressions": args.min_impressions,
        "min_share": args.min_share,
        "change": (
            {"new": len(new_keys or ()), "resolved": len(resolved)}
            if args.compare else None
        ),
    }

    if args.json:
        out = to_json(findings, statuses=statuses or None,
                      clusters=clusters if args.pairs else None, **meta)
    elif args.csv:
        out = to_csv(findings)
    elif args.pairs:
        out = to_pairs_table(clusters, limit=args.limit)
    elif args.md:
        out = to_markdown(findings, total_rows=len(rows), total_queries=unique_queries,
                          limit=args.limit)
    else:
        out = to_table(findings, total_rows=len(rows), total_queries=unique_queries,
                       limit=args.limit, expand=args.expand, new_keys=new_keys)

    if args.compare and not args.json and not args.csv and not args.pairs:
        out += (
            f"\nchange vs baseline: {len(new_keys or ())} new, "
            f"{len(resolved)} resolved\n"
        )
        for query, pair in resolved[:10]:
            out += f"  resolved: {query}  ({pair[0]} ⇄ {pair[1]})\n"

    sys.stdout.write(out)
    if args.fail_on_new and new_keys:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
