"""Account signals: the rules in docs/account-signals/RULES.md."""
from datetime import date

from intel.rules import (CALL_EXPANSION, CALL_RISK, NONE, WATCH, Talk, Verdict, newly_called, next_renewal, rank,
                         score)

D = date(2026, 11, 30)
M = date(2026, 11, 1)


def health(**over) -> dict:
    h = {"month": M, "utilization": 0.80, "usage_trend": 1.0, "high_tickets_90d": 0, "csat_90d": None}
    h.update(over)
    return h


def talk(days_ago=10, risk="low", signals=(), expansion=False, confidence=0.8, cid="conv_c001") -> Talk:
    return Talk(cid, date.fromordinal(D.toordinal() - days_ago), risk, tuple(signals), expansion, confidence,
                "Champion leaves Dec 19")


def test_healthy_account_with_no_call_is_no_signal_and_says_the_call_is_missing():
    v = score("a", health(), [], 200, D)
    assert v.verdict == NONE and "No conversation in 45 days" in v.reason()


def test_one_signal_is_watch_far_from_renewal_and_call_now_close_to_it():
    assert score("a", health(usage_trend=0.7), [], 200, D).verdict == WATCH
    v = score("a", health(usage_trend=0.7), [], 60, D)
    assert v.verdict == CALL_RISK and "down 30%" in v.reason() and "renews in 60 days" in v.reason()


def test_a_renewal_date_alone_never_calls():
    assert score("a", health(), [], 5, D).verdict == NONE


def test_two_types_call_now_even_far_from_renewal():
    v = score("a", health(utilization=0.4, high_tickets_90d=2), [], 300, D)
    assert v.verdict == CALL_RISK and set(v.fired) == {"usage", "support"} and v.reason().startswith("2 of 3")


def test_usage_drop_and_idle_seats_are_one_type_not_two():
    v = score("a", health(utilization=0.3, usage_trend=0.5), [], 300, D)
    assert v.verdict == WATCH and list(v.fired) == ["usage"]


def test_customer_told_us_calls_now_on_its_own():
    v = score("a", health(), [talk(signals=["champion_leaving"])], 168, D)
    assert v.verdict == CALL_RISK and "champion leaving" in v.reason() and "No conversation" not in v.reason()


def test_low_confidence_or_old_calls_dont_count():
    assert score("a", health(), [talk(risk="high", confidence=0.5)], 200, D).verdict == NONE
    assert score("a", health(), [talk(days_ago=46, risk="high")], 200, D).verdict == NONE


def test_angry_but_fixed_is_not_a_risk_call():
    """An angry customer whose problem was fixed is read as low risk with no situation signal: no call from that."""
    assert score("a", health(), [talk(risk="low", signals=["unresolved_product_issue"])], 200, D).verdict == NONE


def test_latest_call_wins_and_future_calls_are_ignored():
    calm_after_risk = [talk(days_ago=30, risk="high", cid="c1"), talk(days_ago=5, risk="low", cid="c2")]
    assert score("a", health(), calm_after_risk, 200, D).verdict == NONE
    assert score("a", health(), [talk(days_ago=-3, risk="high")], 200, D).verdict == NONE


def test_expansion_is_separate_and_risk_wins():
    assert score("a", health(utilization=0.97), [], 200, D).verdict == CALL_EXPANSION
    assert score("a", health(), [talk(expansion=True)], 200, D).verdict == CALL_EXPANSION
    assert score("a", health(utilization=0.97, high_tickets_90d=3), [], 60, D).verdict == CALL_RISK


def test_low_csat_fires_support_and_missing_health_scores_only_the_call():
    assert "CSAT 2.5" in score("a", health(csat_90d=2.5), [], 60, D).reason()
    assert score("a", None, [], 60, D).verdict == NONE


def test_rank_puts_calls_first_then_arr_per_day():
    vs = [Verdict("w", WATCH, days_left=10), Verdict("small", CALL_RISK, days_left=10),
          Verdict("big", CALL_RISK, days_left=100), Verdict("n", NONE, days_left=1)]
    r = rank(vs, {"w": 1e6, "small": 10_000, "big": 400_000, "n": 1e6})
    assert r == {"big": 1, "small": 2, "w": 3}


def test_newly_called_and_next_renewal():
    now = [Verdict("a", CALL_RISK), Verdict("b", CALL_RISK), Verdict("c", WATCH)]
    assert [v.account_id for v in newly_called(now, [Verdict("a", CALL_EXPANSION)])] == ["b"]
    assert next_renewal(date(2023, 3, 15), date(2026, 11, 30)) == date(2027, 3, 15)
    assert next_renewal(date(2024, 12, 1), date(2026, 11, 30)) == date(2026, 12, 1)
    assert next_renewal(date(2024, 2, 29), date(2026, 11, 30)) == date(2027, 3, 1)
