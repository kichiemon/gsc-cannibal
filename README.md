# gsc-cannibal

[![CI](https://github.com/kichiemon/gsc-cannibal/actions/workflows/ci.yml/badge.svg)](https://github.com/kichiemon/gsc-cannibal/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.9%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

Find **keyword cannibalization** in Google Search Console data — pages that fight each other for the same query — and get a concrete fix per finding.

- **One job, no SaaS, no dependencies.** Pure Python stdlib.
- **Works on an export or the API.** Feed it a query+page CSV/TSV/JSON, or let it pull `dimensions=[query,page]` straight from the Search Console API.
- **Fixes anchor inflation.** Search Console reports `page#anchor` as separate pages. That alone makes a single article look like 10 cannibalizing pages — gsc-cannibal merges fragments by default.
- **Ranks by recoverable clicks (`+CLK`)** — wasted impressions × the query's CTR — so the top of the list is where traffic actually leaks, and a 1-click/2-impression fluke cannot inflate a finding.

```
  #   +CLK  WASTED  KIND            QUERY                    WINNER / SHADOWS
  1   10.3     520  close-rank      best espresso machine    /best-espresso-machine/  pos 4.2 (21 clk, 66%)
                                                              └ /espresso-guide/  pos 6.1 (9 clk, 34%)
  2    4.2      35  duplicate-url   french press cleaning    /french-press-clean/  pos 8.0 (5 clk, 53%)
                                                              └ /french-press-clean-2/  pos 9.5 (4 clk, 47%)
  3    3.0      90  weak-shadow     cold brew ratio          /cold-brew-ratio/  pos 5.0 (12 clk, 77%)
                                                              └ /coffee-basics/  pos 18.4 (1 clk, 23%)
```

**`+CLK`** = clicks you could recover if the shadow pages stopped taking impressions (wasted impressions × the query's CTR). **`WASTED`** = impressions spent on non-winning pages.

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

## Measured on real Search Console data

Run against three live properties (90 days, `dimensions=[query,page]`, `dataState=all`):

| property | query/page rows | queries | findings | page pairs |
| :--- | ---: | ---: | ---: | ---: |
| codesnavi.com | 4,718 | 3,540 | 54 | 23 |
| hawaii-pocket.com | 2,386 | 2,180 | 39 | 24 |
| pqc.observer | 7 | 7 | 0 | 0 |

What this showed, and what it changed in the tool:

- **54 findings were only 23 real problems.** One pair of URLs was eating 15
  different queries; another pair 8. That's why `--pairs` exists — findings are
  the evidence, pairs are the to-do list.
- **Search Console reports `page#anchor` as separate pages.** Before fragment
  merging, a single article showed up as 10 competing pages. Fragments are now
  merged by default.
- **Ranking by page CTR was wrong.** A page with 1 click and 2 impressions has
  a 50% CTR and beat real problems. The score is now
  `wasted impressions × the query's CTR` (`+CLK`).
- **Picking the winner by clicks was wrong too.** It flipped on a single
  click. The winner is the page with the most impressions.

On a 90-day window the recoverable clicks (`+CLK` summed over all findings) were
small — 13.6 clicks on codesnavi, 3.5 on hawaii-pocket. That number only counts
impressions being reallocated between the pages that already exist; it does
**not** count the ranking gain from consolidating two partial pages into one
strong one, which is the larger effect and is not measurable from a single
export. Treat `+CLK` as a prioritisation key, not a forecast.

## How it compares

Closest neighbours, as of Dec 2026 (descriptions from their own READMEs):

| | gsc-cannibal | [gsc-cannibalization-finder](https://github.com/LucasFerrazSEO/gsc-cannibalization-finder) | [gsc-hub](https://github.com/izzipizzy/gsc-hub) | [queryloom](https://github.com/publicusdijital-ai/queryloom) |
| :--- | :--- | :--- | :--- | :--- |
| form | CLI | CLI | self-hosted dashboard | GSC mining toolkit |
| dependencies | none (stdlib) | none | needs a server/db | not stated |
| query+page export input | yes | yes | via GSC connection | via GSC connection |
| pulls from GSC API directly | yes | not stated | yes | yes |
| merges `page#anchor` by default | **yes** | not stated | not stated | not stated |
| ranks by recoverable clicks (`+CLK`) | **yes** | severity label | not stated | not stated |
| one-line fix per finding | **yes** | not stated | not stated | not stated |
| collapses to page pairs | yes | yes | not stated | not stated |
| baseline diff (`--compare`) / CI gate | **yes** | `--strict` exit 1 | not stated | not stated |
| report language | English | Brazilian Portuguese | English | English |

So: the dedicated CLIs overlap on detection; the differences are
fragment merging, click-based scoring, and the fix/diff workflow.

## How it decides

Group by query → per page, sum impressions/clicks (impression-weighted position) → a query is a finding when:

1. total impressions ≥ `--min-impressions` (default 10),
2. at least two pages have ≥ `--min-page-impressions` (default 1) and rank within `--max-position` (default 100),
3. the runner-up holds ≥ `--min-share` of the query's impressions (default 0.05) and its clicks/impressions are real next to the winner.

- **winner** = page with most impressions, then most clicks, then best position.
- **score** = `wasted_impressions × query CTR` = `+CLK`, the clicks recoverable if the shadow pages stopped taking impressions. Sort key.
- **kind** tells you what to do:

| kind | trigger | fix |
| :--- | :--- | :--- |
| `duplicate-url` | URLs are near duplicates (`/a`, `/a-2`, `/a/amp`) | keep one, 301/canonical the other, retarget its title |
| `close-rank` | both rank in the top 10 within 3 positions | pick one target, merge or canonical the other, or split intents |
| `weak-shadow` | runner-up sits well behind the winner | link it to the winner as a supporting page, or consolidate + 301 |

Each kind ships with a one-line **Fix** in `--expand` and in the markdown/JSON output.

## Work list: one fix per page pair

The same two URLs often cannibalise on a dozen queries (and the "winner" flips between them). `--pairs` collapses findings into **page pairs** — one work item each, ranked by summed `+CLK`:

```bash
gsc-cannibal export.csv --pairs
```

```
23 page pairs are cannibalising

  #   +CLK  WASTED    Q  KIND            PAIR
  1    6.7     359    2  duplicate-url   /jre-bank-4waribiki-ken-charge/  ⇄  /jre-bank-4waribiki-ken/
       queries: 累計5,000円以上のチャージによる口座引落, ⓐ累計5,000円以上のチャージによる口座引落
       fix: URLs look like near duplicates. Keep one, 301/canonical the other, and rewrite the duplicate's title to target a different query.
```

## Track fixes over time

Save a JSON run as a baseline and compare the next one against it:

```bash
gsc-cannibal export-today.csv --json > cannibal-2026-12-01.json
# a month later
gsc-cannibal export-next.csv --json --compare cannibal-2026-12-01.json > cannibal-2027-01-01.json
gsc-cannibal export-next.csv --compare cannibal-2026-12-01.json        # marks * new, lists resolved
gsc-cannibal export-next.csv --compare cannibal-2026-12-01.json --fail-on-new   # exit 3 if anything is new
```

A finding's identity is `(query, sorted page pair)`, so a winner swap between runs is not reported as a new problem. `--fail-on-new` makes it usable as a CI/cron gate.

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
| `--pairs` | off | collapse findings into page pairs (one work item per pair) |
| `--compare BASELINE.json` | — | compare against a previous `--json` run: mark new, list resolved |
| `--fail-on-new` | off | with `--compare`: exit 3 when new cannibalization appears |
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
- 出力の `+CLK` は「勝ちページ以外に使われた表示回数 × クエリCTR」＝取り戻せるクリック数の目安。上から潰すと効果が大きい順に並びます。
- `--pairs` で **ページペア単位の作業リスト**（同じ2ページが何クエリでも1件に集約）。
- `--compare 前回.json` で前回との差分（新規/解消）を表示。`--fail-on-new` で新規発生時に exit 3。
- `--md` でレポート、`--json` で機械可読、`--csv` で shadow ページ1行1件。

## Development

```bash
pip install -e ".[dev]"
pytest -q
python -m gsc_cannibal examples/sample-query-page.csv
```

## License

MIT
