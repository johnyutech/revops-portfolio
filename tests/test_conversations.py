"""Week 5: schema validation, quote grounding, redaction, scoring, and the write-back rules."""
import json
from datetime import date

import pytest

from conversations.metrics import accuracy, confusion, per_class, set_pr, wilson
from conversations.redact import redact
from conversations.schema import Insight, check_kind
from conversations.spec import build_spec, pick_label_sample
from conversations.writeback import (MIN_CONFIDENCE, due_date, follow_up_email, is_human_edit, needs_follow_up_note,
                                     plan_record, task_eligible)
from extract_insights import ungrounded_quotes, validate_answer

TRANSCRIPT = ("Dana (Acme): Honestly the price is more than we budgeted for 40 techs.\n"
              "Maya (Routelark): Understood.\nDana (Acme): We also looked at Truvane last year, before we chose Excel.")


def insight(**over) -> dict:
    base = {"summary": "Acme is evaluating Routelark for 40 technicians. Price is the open question.",
            "pain_points": ["missed SLAs"],
            "objections": [{"category": "price", "detail": "over budget", "quote": "the price is more than we budgeted",
                            "resolved": False}],
            "competitors_mentioned": [{"name": "Truvane", "context": "former", "quote": "We also looked at Truvane last year"}],
            "budget": None, "timeline": None, "decision_maker_identified": True, "deal_outlook": "open", "loss_driver": None,
            "next_steps": [{"action": "Send a revised proposal", "owner": "Maya", "due_date": "2026-11-20"}],
            "sentiment": 0.1, "churn_risk": None, "churn_risk_reason": None, "risk_signals": [],
            "expansion_signal": False, "product_feedback": [], "confidence": 0.8}
    base.update(over)
    return base


# ---------------------------------------------------------------- schema + validation
def test_valid_answer_passes():
    ins, err = validate_answer(json.dumps(insight()), "sales_call", TRANSCRIPT)
    assert err is None and ins.primary_objection() == "price" and ins.live_competitors() == set()


@pytest.mark.parametrize("bad", [
    {"sentiment": 1.4},                                                  # out of range
    {"objections": [{"category": "cost", "detail": "x y", "quote": "the price", "resolved": False}]},  # unknown category
    {"surprise": 1},                                                     # extra field
    {"summary": "Too short."},
])
def test_schema_rejects(bad):
    _, err = validate_answer(json.dumps(insight(**bad)), "sales_call", TRANSCRIPT)
    assert err and err.startswith("Schema errors")


def test_type_rules():
    ins = Insight.model_validate(insight(churn_risk="high", churn_risk_reason="x"))
    assert "churn_risk must be null for a sales call" in check_kind(ins, "sales_call")
    ins = Insight.model_validate(insight(deal_outlook=None, decision_maker_identified=None))
    assert any("required for a support" in e for e in check_kind(ins, "csm_call"))


def test_paraphrased_quote_is_rejected():
    ans = insight(objections=[{"category": "price", "detail": "over budget", "quote": "it's too expensive for us",
                               "resolved": False}])
    _, err = validate_answer(json.dumps(ans), "sales_call", TRANSCRIPT)
    assert "not verbatim" in err


def test_quote_matching_tolerates_case_punctuation_and_ellipses():
    ins = Insight.model_validate(insight(objections=[{"category": "price", "detail": "d d", "resolved": False,
                                                      "quote": "Honestly, the PRICE is more ... 40 techs"}]))
    assert ungrounded_quotes(ins, TRANSCRIPT) == []


def test_redaction():
    text, n = redact("Call me at (312) 555-0142 or dana.r+ops@acme.example.com. We run 2,000 jobs in 2026-11.")
    assert n == 2 and "[phone]" in text and "[email]" in text and "2,000 jobs in 2026-11" in text


# ---------------------------------------------------------------- the plan
def test_spec_is_deterministic_and_complete():
    a, b = build_spec(), build_spec()
    assert a == b and len(a) == 100
    assert sum(s["kind"] == "sales_call" for s in a) == 60
    labels = pick_label_sample(a)
    assert len(labels) == 20 and sum(i.startswith("conv_s") for i in labels) == 10


def test_control_feature_planted_evenly():
    sales = [s for s in build_spec() if s["kind"] == "sales_call"]
    rates = {}
    for o in ("won", "lost", "open"):
        g = [s for s in sales if s["outcome"] == o]
        rates[o] = sum("time_off_calendar" in s["feedback"] for s in g) / len(g)
    assert max(rates.values()) - min(rates.values()) < 0.06


# ---------------------------------------------------------------- metrics
def test_set_pr_and_wilson():
    m = set_pr([({"price"}, {"price", "other"}), ({"integration_effort"}, set())])
    assert (m.tp, m.fp, m.fn) == (1, 1, 1) and m.precision == 0.5 and m.recall == 0.5
    lo, hi = wilson(2, 10)
    assert 0.05 < lo < 0.06 and 0.50 < hi < 0.52


def test_single_label_scores():
    t, p = ["high", "low", "low"], ["high", "high", "low"]
    assert accuracy(t, p) == pytest.approx(2 / 3)
    assert per_class(t, p, ["low", "high"])["high"].precision == 0.5
    assert confusion(t, p, ["low", "high"])[("low", "high")] == 1


# ---------------------------------------------------------------- write-back rules
def test_low_confidence_judgments_go_to_review():
    plan = plan_record("deals", "opp_1", "conv_s001", insight(confidence=MIN_CONFIDENCE - 0.1), "src")
    assert set(plan.review) == {"rl_ai_primary_objection", "rl_ai_competitor"}
    assert "rl_ai_summary" in plan.values and "rl_ai_primary_objection" not in plan.values


def test_former_vendor_is_not_written_as_competitor():
    plan = plan_record("deals", "opp_1", "conv_s001", insight(), "src")
    assert plan.values["rl_ai_competitor"] == "None"


def test_human_edits_are_respected():
    assert is_human_edit([{"value": "price", "sourceType": "CRM_UI"}])
    assert not is_human_edit([{"value": "price", "sourceType": "INTEGRATION"}])
    assert not is_human_edit([])


def test_tasks_only_for_open_recent_work():
    as_of = date(2026, 11, 30)
    open_recent = {"kind": "sales_call", "occurred_at": date(2026, 11, 20), "is_closed": False}
    assert task_eligible(open_recent, as_of)
    assert not task_eligible({**open_recent, "is_closed": True}, as_of)
    assert not task_eligible({**open_recent, "occurred_at": date(2026, 9, 1)}, as_of)
    assert not task_eligible({"kind": "csm_call", "occurred_at": date(2026, 11, 20), "account_status": "churned"}, as_of)
    assert due_date({"due_date": None}, date(2026, 11, 20), as_of) == date(2026, 11, 30)    # never in the past
    assert due_date({"due_date": "2026-12-05"}, date(2026, 11, 20), as_of) == date(2026, 12, 5)


def test_follow_up_draft_uses_real_facts():
    conv = {"kind": "csm_call", "churn_risk": "high", "account_status": "active", "occurred_at": date(2026, 10, 7),
            "renewal_date": date(2027, 1, 16)}
    assert needs_follow_up_note(conv)
    ins = insight(product_feedback=[{"theme": "offline_sync", "detail": "Jobs don't sync when techs are offline",
                                     "quote": "x y z"}])
    draft = follow_up_email(conv, ins, "Richard Gibson", "Jasmine Patel",
                            [{"id": "tkt_00042", "subject": "Jobs not syncing to mobile app", "created_at": date(2026, 9, 2)}],
                            (9, 15))
    for fact in ("Subject: Following up on offline sync", "Hi Richard", "tkt_00042", "from 15 to 9", "January 16, 2027", "Jasmine Patel"):
        assert fact in draft


def test_follow_up_draft_never_invents_a_complaint():
    """A happy customer whose champion is leaving must not be told that things aren't working."""
    conv = {"occurred_at": date(2026, 11, 3), "renewal_date": date(2027, 2, 14)}
    ins = insight(product_feedback=[], risk_signals=["champion_leaving"])
    ticket = [{"id": "tkt_1", "subject": "Adding a new technician seat", "created_at": date(2026, 11, 6)}]
    draft = follow_up_email(conv, ins, "Amy Nelson", "Rachel Moreno", ticket, (269, 283))
    assert "handover" in draft and "February 14, 2027" in draft
    for wrong in ("working the way", "costing your team", "workaround", "fix", "283", "tkt_1"):
        assert wrong not in draft
    # feedback about a feature they like isn't a complaint either
    liked = insight(risk_signals=["budget_freeze"], product_feedback=[{"theme": "route_optimization", "detail": "saves time", "quote": "x y z"}])
    assert "route planning" not in follow_up_email(conv, liked, "Cynthia Robbins", "Rachel Moreno", [], None)


def test_sentence_count_ignores_abbreviations_and_decimals():
    from conversations.schema import count_sentences
    assert count_sentences("Fowler Elevator Inc. is weighing a $32.7k deal. Price is open.") == 2
    assert count_sentences("One. Two! Three? Four. Five.") == 5
