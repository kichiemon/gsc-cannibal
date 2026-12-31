# gsc-cannibal

[![CI](https://github.com/kichiemon/gsc-cannibal/actions/workflows/ci.yml/badge.svg)](https://github.com/kichiemon/gsc-cannibal/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.9%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

Find **keyword cannibalization** in Google Search Console data — pages that fight each other for the same query — and get a concrete fix per finding.

- **One job, no SaaS, no dependencies.** Pure Python stdlib.
- **Works on an export or the API.** Feed it a query+page CSV/TSV/JSON, or let it pull `dimensions=[query,page]` straight from the Search Console API.
- **Fixes anchor inflation.** Search Console reports `page#anchor` as separate pages. That alone makes a single article look like 10 cannibalizing pages — gsc-cannibal merges fragments by default.
- **Ranks by wasted impressions**, not raw impressions, so the top of the list is where the traffic actually leaks.

```
  #   SCORE    IMPR  KIND            QUERY                    WINNER / SHADOWS
  1     520    1520  close-rank      best espresso machine    /best-espresso-machine/  pos 4.2 (21 clk, 66%)
                                                              └ /espresso-guide/  pos 6.1 (9 clk, 34%)
  2      90     390  weak-shadow     cold brew ratio          /cold-brew-ratio/  pos 5.0 (12 clk, 77%)
                                                              └ /coffee-basics/  pos 18.4 (1 clk, 23%)
  3      35      75  duplicate-url   french press cleaning    /french-press-clean/  pos 8.0 (5 clk, 53%)
                                                              └ /french-press-clean-2/  pos 9.5 (4 clk, 47%)
```

## Install

```bash
pip install git+https://github.com/kichiemon/gsc-cannibal.git
# or, without installing:
pipx run --spec git+https://github.com/kichiemon/gsc-cannibal.git gsc-cannibal --help
```

Requires Python 3.9+. No third-party packages.

## Quick start

### 1. From a Search Console export (no API keys)

You need a file with **both** a query column and a page column. Any of these work:

- a Search Analytics API dump with `dimensions: ["query", "page"]` (JSON, as returned by the API),
- a CSV/TSV with headers like `Query, Top pages, Clicks, Impressions, CTR, Position`,
- Japanese headers (`検索クエリ, ページ, クリック数, 表示回数, CTR, 掲載順位`).

Column names are auto-detected, so a plain `query,page,clicks,impressions,position` CSV is fine too.

```bash
gsc-cannibal examples/sample-query-page.csv --expand
gsc-cannibal my-export.csv --min-impressions 20 --limit 50 --md > report.md
gsc-cannibal my-export.csv --json > findings.json
gsc-cannibal my-export.csv --csv > findings.csv
```

### 2. Straight from the Search Console API

```bash
# OAuth token JSON: {"client_id":..., "client_secret":..., "refresh_token":...}
gsc-cannibal --site sc-domain:example.com --days 90 --token-file ~/.gsc-cannibal/token.json

# or a short-lived bearer token (e.g. `gcloud auth print-access-token`)
GSC_ACCESS_TOKEN=$(gcloud auth print-access-token) \
  gsc-cannibal --site 'sc-domain:example.com' --days 90 --expand
```

Pulls `dimensions=["query","page"]` with `dataState=all` and paginates through all rows. The window ends 3 days back because Google finalises data with a lag.

## How it decides

Group by query → per page, sum impressions/clicks (impression-weighted position) → a query is a finding when:

1. total impressions ≥ `--min-impressions` (default 10),
2. at least two pages have ≥ `--min-page-impressions` (default 1) and rank within `--max-position` (default 100),
3. the runner-up holds ≥ `--min-share` of the query's impressions (default 0.05) and its clicks/impressions are real next to the winner.

- **winner** = page with most clicks, then most impressions, then best position.
- **score** = `total_impressions − winner_impressions`, i.e. impressions spent on pages that did not win the query. Sort key.
- **kind** tells you what to do:

| kind | trigger | fix |
| :--- | :--- | :--- |
| `duplicate-url` | URLs are near duplicates (`/a`, `/a-2`, `/a/amp`) | keep one, 301/canonical the other, retarget its title |
| `close-rank` | both rank in the top 10 within 3 positions | pick one target, merge or canonical the other, or split intents |
| `weak-shadow` | runner-up sits well behind the winner | link it to the winner as a supporting page, or consolidate + 301 |

Each kind ships with a one-line **Fix** in `--expand` and in the markdown/JSON output.

## Options

| flag | default | meaning |
| :--- | :--- | :--- |
| `--min-impressions` | 10 | minimum query impressions |
| `--min-page-impressions` | 1 | minimum impressions for a page to count as a competitor |
| `--min-share` | 0.05 | minimum share of query impressions per page |
| `--max-position` | 100 | ignore pages ranking worse than this |
| `--ignore-query-regex` | — | skip queries matching a regex (e.g. brand terms) |
| `--keep-fragments` | off | keep `#anchor` rows separate instead of merging |
| `--strip-params` | off | drop `?query` strings from page URLs |
| `--limit` | 20 | findings to show |
| `--expand` | off | list every page per finding plus the suggested fix |
| `--md` / `--json` / `--csv` | off | output format instead of the terminal table |
| `--site`, `--days`, `--token-file`, `--access-token` | — | pull live from the Search Console API |

## Caveats worth knowing

- **Query anonymisation.** Search Console withholds some long-tail query rows; the query dimension returns fewer rows than the page dimension. A "no cannibalization found" on a small page can mean "anonymised", not "no overlap". Check the page dimension before concluding.
- **`--min-share` and `--min-impressions` shape the list a lot.** The defaults are tuned for sites with decent volume; on small sites start at `--min-impressions 5 --min-share 0.02`.
- **The tool reads intent from URL shape only.** `duplicate-url` means the URLs *look* like near duplicates — confirm with the pages themselves before touching redirects.

## 日本語での使い方

```bash
# 1) Search Console API から直接引く（OAuth トークン JSON または access token）
gsc-cannibal --site sc-domain:example.com --days 90 --token-file ~/.gsc-cannibal/token.json --expand

# 2) CSV から。検索クエリ / ページ の2列があればヘッダ名は自動判定
gsc-cannibal export.csv --min-impressions 20 --md > report.md
```

- GSC は `ページ#アンカー` を別ページとして返すので、**デフォルトでフラグメントを統合**します（`--keep-fragments` で分けたままも可）。
- 出力の `score` は「勝ちページ以外に使われた表示回数」。上から潰すと効果が大きい順に並びます。
- `--md` でレポート、`--json` で機械可読、`--csv` で shadow ページ1行1件。

## Development

```bash
pip install -e ".[dev]"
pytest -q
python -m gsc_cannibal examples/sample-query-page.csv
```

## License

MIT
