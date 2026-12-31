import csv
import io
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from gsc_cannibal import core  # noqa: E402
from gsc_cannibal.cli import main  # noqa: E402
from gsc_cannibal.report import to_csv, to_markdown, to_pairs_table, to_table  # noqa: E402


def write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return str(p)


def test_load_rows_gsc_headers(tmp_path):
    p = write(tmp_path, "gsc.csv", "Query,Top pages,Clicks,Impressions,CTR,Position\n"
                                   "coffee grinder,https://a.com/g/,4,120,3.33%,7.2\n")
    rows = core.load_rows(p)
    assert len(rows) == 1
    assert rows[0].query == "coffee grinder"
    assert rows[0].page == "https://a.com/g/"
    assert rows[0].clicks == 4 and rows[0].impressions == 120
    assert rows[0].ctr == pytest.approx(0.0333, abs=1e-4)
    assert rows[0].position == pytest.approx(7.2)


def test_load_rows_japanese_headers(tmp_path):
    p = write(tmp_path, "ja.csv", "検索クエリ,ページ,クリック数,表示回数,CTR,掲載順位\n"
                                  "節約 レシピ,https://a.com/r/,2,90,2.2%,11.5\n")
    rows = core.load_rows(p)
    assert rows[0].query == "節約 レシピ" and rows[0].impressions == 90


def test_load_rows_api_json(tmp_path):
    payload = {"rows": [{"keys": ["q1", "https://a.com/1"], "clicks": 1,
                        "impressions": 10, "ctr": 0.1, "position": 3.5}]}
    p = write(tmp_path, "api.json", json.dumps(payload))
    rows = core.load_rows(p)
    assert [(r.query, r.page, r.impressions) for r in rows] == [("q1", "https://a.com/1", 10)]


def test_load_rows_missing_columns(tmp_path):
    p = write(tmp_path, "bad.csv", "a,b\n1,2\n")
    with pytest.raises(ValueError):
        core.load_rows(p)


def test_aggregate_dedupes_query_page_pairs():
    rows = [
        core.Row("q", "https://a.com/x/", 1, 10, 0.1, 4.0),
        core.Row("q", "https://a.com/x/", 2, 20, 0.1, 6.0),
    ]
    agg = core.aggregate(rows)
    assert len(agg["q"]) == 1
    page = agg["q"][0]
    assert page.clicks == 3 and page.impressions == 30
    # impression weighted position: (4*10 + 6*20) / 30 = 5.33
    assert page.position == pytest.approx(5.33, abs=0.01)


def test_url_relation():
    assert core.url_relation("https://a.com/x/", "https://www.a.com/x") == "same-url"
    assert core.url_relation("https://a.com/x/", "https://a.com/x/amp") == "mirror"
    assert core.url_relation("https://a.com/x/", "https://a.com/x/part-2") == "hierarchy"
    assert core.url_relation("https://a.com/x", "https://a.com/x-2") == "numbered"
    assert core.url_relation("https://a.com/x", "https://a.com/y") is None


def make_rows():
    return [
        # close-rank: two pages fighting
        core.Row("best espresso machine", "https://a.com/best-espresso/", 21, 900, 0.02, 4.2),
        core.Row("best espresso machine", "https://a.com/espresso-guide/", 9, 520, 0.02, 6.1),
        # weak shadow
        core.Row("cold brew ratio", "https://a.com/cold-brew/", 12, 300, 0.04, 5.0),
        core.Row("cold brew ratio", "https://a.com/coffee-basics/", 1, 90, 0.01, 18.4),
        # duplicate url shape
        core.Row("french press cleaning", "https://a.com/french-press-clean/", 5, 40, 0.1, 8.0),
        core.Row("french press cleaning", "https://a.com/french-press-clean-2/", 4, 35, 0.1, 9.5),
        # not cannibalization: single page, and tiny threshold case
        core.Row("pour over kettle", "https://a.com/pour-over/", 30, 400, 0.07, 2.0),
        core.Row("milk frother", "https://a.com/frother/", 0, 2, 0.0, 60.0),
        core.Row("milk frother", "https://a.com/frother-2/", 0, 1, 0.0, 70.0),
    ]


def test_find_cannibals_ranks_by_recoverable_clicks():
    findings = core.find_cannibals(make_rows(), min_impressions=10, min_share=0.05)
    # score is wasted impressions * winner CTR (clicks you could recover)
    assert findings[0].query == "best espresso machine"
    assert findings[0].wasted_impressions == 520
    assert findings[0].potential_clicks == pytest.approx(520 * 30 / 1420, abs=0.05)
    # high-CTR pair outranks a bigger but low-CTR one
    assert [f.query for f in findings][:2] == ["best espresso machine", "french press cleaning"]
    assert findings[0].winner.page == "https://a.com/best-espresso/"
    # tiny-impression query excluded by min_impressions
    assert "milk frother" not in [f.query for f in findings]
    # single-page query excluded
    assert "pour over kettle" not in [f.query for f in findings]


def test_pair_clusters_collapse_repeated_pairs():
    rows = [
        core.Row("q one", "https://a.com/a/", 5, 300, 0.02, 4.0),
        core.Row("q one", "https://a.com/b/", 2, 200, 0.01, 5.0),
        core.Row("q two", "https://a.com/b/", 4, 250, 0.02, 6.0),
        core.Row("q two", "https://a.com/a/", 1, 150, 0.01, 7.0),
        core.Row("q three", "https://a.com/c/", 3, 200, 0.02, 3.0),
        core.Row("q three", "https://a.com/d/", 2, 100, 0.01, 8.0),
    ]
    findings = core.find_cannibals(rows, min_impressions=10)
    clusters = core.cluster_by_pair(findings)
    assert len(clusters) == 2
    top = clusters[0]
    assert tuple(sorted(top.pages)) == ("https://a.com/a/", "https://a.com/b/")
    assert sorted(top.queries) == ["q one", "q two"]  # winner flips between queries
    assert top.total_wasted == 200 + 150
    assert top.potential_clicks == pytest.approx(sum(f.potential_clicks for f in top.findings))


def test_finding_key_is_winner_flip_agnostic():
    a = core.Finding("q", 1, 1, [], core.PageStat("https://a.com/a/", 1, 10, 1.0),
                     [core.PageStat("https://a.com/b/", 0, 5, 2.0)], 5, 0.0, "close-rank", "")
    b = core.Finding("q", 1, 1, [], core.PageStat("https://a.com/b/", 1, 10, 1.0),
                     [core.PageStat("https://a.com/a/", 0, 5, 2.0)], 5, 0.0, "close-rank", "")
    assert core.finding_key(a) == core.finding_key(b)


def test_classify_kinds():
    findings = {f.query: f for f in core.find_cannibals(make_rows(), min_impressions=10)}
    assert findings["best espresso machine"].kind == "close-rank"
    assert findings["cold brew ratio"].kind == "weak-shadow"
    assert findings["french press cleaning"].kind == "duplicate-url"


def test_min_share_filters_trivial_shadows():
    rows = [
        core.Row("q", "https://a.com/a/", 10, 1000, 0.01, 3.0),
        core.Row("q", "https://a.com/b/", 0, 20, 0.0, 40.0),
    ]
    assert core.find_cannibals(rows, min_impressions=10, min_share=0.05) == []
    assert len(core.find_cannibals(rows, min_impressions=10, min_share=0.01)) == 1


def test_ignore_query_regex():
    rows = make_rows()
    out = core.find_cannibals(rows, min_impressions=10, ignore_query_regex="cold brew")
    assert "cold brew ratio" not in [f.query for f in out]


def test_fragments_are_merged_by_default():
    rows = [
        core.Row("q", "https://a.com/x/#intro", 1, 100, 0.01, 5.0),
        core.Row("q", "https://a.com/x/#faq", 1, 100, 0.01, 6.0),
        core.Row("q", "https://a.com/x/", 10, 300, 0.03, 4.0),
    ]
    merged = core.normalize_rows(rows)
    assert {r.page for r in merged} == {"https://a.com/x/"}
    # one page left -> not cannibalization
    assert core.find_cannibals(merged, min_impressions=10) == []
    # opting out exposes the anchors as separate pages
    kept = core.normalize_rows(rows, keep_fragments=True)
    assert len({r.page for r in kept}) == 3


def test_strip_params_and_index_html():
    rows = [core.Row("q", "https://a.com/x/?utm_source=gb#top", 1, 5)]
    assert core.normalize_rows(rows, strip_params=True)[0].page == "https://a.com/x/"
    assert core.normalize_page("https://a.com/x/index.html") == "https://a.com/x/"


def test_fragment_merge_feeds_aggregate():
    rows = core.normalize_rows([
        core.Row("q", "https://a.com/x/#a", 2, 100, 0.02, 5.0),
        core.Row("q", "https://a.com/x/#b", 0, 100, 0.0, 7.0),
    ])
    page = core.aggregate(rows)["q"][0]
    assert page.impressions == 200 and page.clicks == 2
    assert page.position == pytest.approx(6.0)


def test_renderers_smoke():
    findings = core.find_cannibals(make_rows(), min_impressions=10)
    table = to_table(findings, total_rows=9, total_queries=5)
    assert "best espresso machine" in table and "+CLK" in table
    md = to_markdown(findings, total_rows=9, total_queries=5)
    assert md.startswith("## Keyword cannibalization report") and "| page |" in md
    assert "Work list: page pairs" in md
    csv_text = to_csv(findings)
    parsed = list(csv.DictReader(io.StringIO(csv_text)))
    assert parsed[0]["query"] == "best espresso machine"
    assert parsed[0]["shadow_page"] in ("https://a.com/espresso-guide/",)
    pairs = core.cluster_by_pair(findings)
    pairs_out = to_pairs_table(pairs)
    assert "⇄" in pairs_out and "fix:" in pairs_out


def test_cli_pairs_and_compare(tmp_path, capsys):
    p = write(
        tmp_path, "s.csv",
        "Query,Top pages,Clicks,Impressions,CTR,Position\n"
        "q1,https://a.com/a/,5,300,1.7%,4.0\n"
        "q1,https://a.com/b/,3,200,1.5%,5.5\n"
        "q1-alias,https://a.com/b/,4,250,1.6%,6.0\n"
        "q1-alias,https://a.com/a/,1,150,0.7%,7.0\n"
        "q2,https://a.com/c/,9,500,1.8%,2.0\n",
    )
    assert main([p, "--json"]) == 0
    first = capsys.readouterr().out
    base = tmp_path / "base.json"
    base.write_text(first, encoding="utf-8")

    # same data again -> everything persists, nothing new
    assert main([p, "--json", "--compare", str(base)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["meta"]["change"] == {"new": 0, "resolved": 0}
    assert all(f["status"] == "persisting" for f in data["findings"])

    # pairs view collapses both queries of the same page pair into one entry
    assert main([p, "--pairs"]) == 0
    out = capsys.readouterr().out
    assert "1 page pairs are cannibalising" in out and "q1, q1-alias" in out

    # empty baseline -> everything is new, --fail-on-new exits 3
    empty = tmp_path / "empty.json"
    empty.write_text('{"findings": []}', encoding="utf-8")
    assert main([p, "--json", "--compare", str(empty), "--fail-on-new"]) == 3
    capsys.readouterr()

    # a baseline that had an extra finding -> it shows as resolved
    stale = json.loads(first)
    stale["findings"].append({
        "query": "old query",
        "winner": {"page": "https://a.com/x/"},
        "shadows": [{"page": "https://a.com/y/"}],
    })
    stale_path = tmp_path / "stale.json"
    stale_path.write_text(json.dumps(stale), encoding="utf-8")
    assert main([p, "--compare", str(stale_path)]) == 0
    out = capsys.readouterr().out
    assert "1 resolved" in out and "old query" in out


def test_cli_end_to_end(tmp_path, capsys):
    p = write(
        tmp_path, "sample.csv",
        "Query,Top pages,Clicks,Impressions,CTR,Position\n"
        "q1,https://a.com/a/,5,300,1.7%,4.0\n"
        "q1,https://a.com/b/,3,200,1.5%,5.5\n"
        "q2,https://a.com/c/,9,500,1.8%,2.0\n",
    )
    assert main([p, "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["meta"]["rows"] == 3
    assert data["findings"][0]["query"] == "q1"
    assert data["findings"][0]["kind"] == "close-rank"

    assert main([p, "--limit", "1", "--expand"]) == 0
    assert "q1" in capsys.readouterr().out

    assert main(["--min-impressions", "10"]) == 2  # no input -> usage, exit 2
    assert main([str(tmp_path / "nope.csv")]) == 2
