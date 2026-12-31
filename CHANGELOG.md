# Changelog

## 0.2.0

Learned from running it on 3 real Search Console properties (one site's 90-day
query×page export, 4,718 rows → 54 findings behind only 23 page pairs):

- **Score is now recoverable clicks (`+CLK`)** = wasted impressions × the
  query's CTR, instead of raw wasted impressions. A single page with 1 click /
  2 impressions no longer floats to the top on a noisy CTR.
- **Winner is the page with the most impressions** (clicks and position as
  tie-breakers). Picking by clicks let a 1-click fluke outrank the page Google
  actually shows for the query.
- **`--pairs`**: collapse findings into page pairs. 15 queries hitting the
  same two URLs is one fix, not 15 findings.
- **`--compare BASELINE.json` / `--fail-on-new`**: diff against a previous
  `--json` run — new findings are marked `*`, resolved ones listed, and
  `--fail-on-new` exits 3 so it can gate a cron/CI job. Identity is
  `(query, sorted page pair)`, so a winner swap is not reported as new.
- JSON gains `potential_clicks`, `status`, `pairs`; CSV gains
  `potential_clicks` and `wasted_impressions`.

## 0.1.0

- Initial release: query+page CSV/TSV/JSON loading, anchor-fragment merging,
  cannibalization kinds (`duplicate-url`, `close-rank`, `weak-shadow`),
  terminal/markdown/JSON/CSV output, direct Search Console API fetch.
