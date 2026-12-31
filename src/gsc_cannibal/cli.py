"""Command line interface for gsc-cannibal."""

from __future__ import annotations

import argparse
import sys
from typing import List, Optional

from . import __version__
from .core import Row, find_cannibals, load_rows, normalize_rows
from .report import to_csv, to_json, to_markdown, to_table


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
    p.add_argument("--md", action="store_true", help="markdown report")
    p.add_argument("--json", action="store_true", help="JSON report")
    p.add_argument("--csv", action="store_true", help="one row per shadow page")
    p.add_argument("-v", "--version", action="version", version=f"gsc-cannibal {__version__}")
    return p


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
    meta = {
        "rows": len(rows),
        "queries": unique_queries,
        "finding_count": len(findings),
        "source": args.site or args.input,
        "days": args.days if args.site else None,
        "min_impressions": args.min_impressions,
        "min_share": args.min_share,
    }

    if args.json:
        out = to_json(findings, **meta)
    elif args.csv:
        out = to_csv(findings)
    elif args.md:
        out = to_markdown(findings, total_rows=len(rows), total_queries=unique_queries,
                          limit=args.limit)
    else:
        out = to_table(findings, total_rows=len(rows), total_queries=unique_queries,
                       limit=args.limit, expand=args.expand)
    sys.stdout.write(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
