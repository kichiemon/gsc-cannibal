"""gsc-cannibal: find keyword cannibalization in Google Search Console data.

Pure stdlib. No API keys needed to analyse an exported CSV.
"""

from __future__ import annotations

from .core import (
    Finding,
    PageStat,
    Row,
    aggregate,
    classify,
    find_cannibals,
    load_rows,
    url_relation,
)
from .report import to_csv, to_json, to_markdown, to_table

__version__ = "0.1.0"

__all__ = [
    "Finding",
    "PageStat",
    "Row",
    "aggregate",
    "classify",
    "find_cannibals",
    "load_rows",
    "url_relation",
    "to_csv",
    "to_json",
    "to_markdown",
    "to_table",
    "__version__",
]
