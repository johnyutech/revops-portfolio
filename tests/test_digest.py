from datetime import date

from hygiene.checks import Issue
from hygiene.digest import money, pipeline_at_risk, render_digest
from test_checks import deal


def iss(sid, kind):
    return Issue(sid, kind, "deals", "h", sid, None)


def test_pipeline_at_risk_counts_each_deal_once():
    deals = [deal("A", amount=100_000), deal("B", amount=50_000), deal("C", amount=None), deal("D", amount=200_000),
             deal("E", amount=999_999, is_open=False, is_lost=True)]
    issues = [iss("A", "stale"), iss("A", "past_due"), iss("B", "past_due"), iss("C", "stale"), iss("C", "no_amount")]
    r = pipeline_at_risk(deals, issues, {"A": "Derek", "B": "Maya"})
    assert r["at_risk"] == 150_000 and r["open_total"] == 350_000 and r["no_amount"] == 1
    assert r["by_rep"] == [("Derek", 100_000), ("Maya", 50_000)]


def test_render_digest_leads_with_money():
    deals = [deal("A", amount=100_000), deal("B", amount=50_000), deal("C", amount=None), deal("D", amount=200_000)]
    risk = pipeline_at_risk(deals, [iss("A", "stale"), iss("B", "past_due")], {"A": "Derek"})
    text = render_digest({"week": "Nov 30", "risk": risk, "queue_open": {"duplicate": 49, "stale": 31},
                          "new_tasks": 80, "resolved": 0, "reopened": 0, "needs_decision": 2, "merged": 0,
                          "fixes": {"state": 163, "title": 74}, "quality": 91.4, "quality_prev": 85.2,
                          "gaps": {"contact emails": 8}})
    lines = text.splitlines()
    assert lines[0].startswith("🧹 *CRM hygiene")
    assert lines[1].startswith("*$150k of $350k open pipeline (43%) can't be trusted*")
    assert "(+1 deals with no amount)" in lines[1]
    assert "2 need a MERGE/KEEP decision" in text and "↑ 6.2 pts" in text and "Auto-fixed:* 237" in text


def test_money():
    assert money(1_900_000) == "$1.9M" and money(520_000) == "$520k" and money(950) == "$950"
