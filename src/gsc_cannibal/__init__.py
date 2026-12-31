"""gsc-cannibal: find keyword cannibalization in Google Search Console data.

Pure stdlib. No API keys needed to analyse an exported CSV.
"""

from __future__ import annotations

from .core import (
    Finding,
    PageStat,
    PairCluster,
    Row,
    aggregate,
    classify,
    cluster_by_pair,
    find_cannibals,
    finding_key,
    load_rows,
    normalize_page,
    normalize_rows,
    url_relation,
)
from .report import to_csv, to_json, to_markdown, to_pairs_table, to_table

__version__ = "0.2.0"

__all__ = [
    "Finding",
    "PageStat",
    "PairCluster",
    "Row",
    "aggregate",
    "classify",
    "cluster_by_pair",
    "find_cannibals",
    "finding_key",
    "load_rows",
    "normalize_page",
    "normalize_rows",
    "url_relation",
    "to_csv",
    "to_json",
    "to_markdown",
    "to_pairs_table",
    "to_table",
    "__version__",
]
