from datetime import date

from gtm_metrics import (Account, anniversaries, quarter, red_precision, renewal_grr_by_quarter,
                         trailing_retention, wilson)

AS_OF = date(2026, 11, 30)
START = date(2024, 12, 1)


def seats(n, first=date(2024, 12, 1), last=date(2026, 11, 1), grow_at=None, to=None):
    out, m = {}, first
    while m <= last:
        out[m] = to if grow_at and m >= grow_at else n
        m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    return out


def acct(i, start, arr=12000, churn=None, s=None, seg="SMB"):
    return Account(i, seg, "churned" if churn else "active", arr, start, None, churn, s or seats(10))


def test_quarter_label():
    assert quarter(date(2026, 11, 30)) == "2026-Q4" and quarter(date(2025, 1, 1)) == "2025-Q1"


def test_anniversaries_stop_at_churn_and_window():
    a = acct("a", date(2021, 6, 26), churn=date(2025, 6, 26))
    assert anniversaries(a, START, AS_OF) == [date(2025, 6, 26)]
    b = acct("b", date(2024, 3, 10))
    assert anniversaries(b, START, AS_OF) == [date(2025, 3, 10), date(2026, 3, 10)]
    assert anniversaries(acct("c", date(2026, 5, 1)), START, AS_OF) == []      # first anniversary not reached


def test_renewal_grr_counts_churned_arr_against_arr_up_for_renewal():
    accts = [acct("keep", date(2023, 2, 1), arr=30000),
             acct("lost", date(2023, 2, 15), arr=10000, churn=date(2025, 2, 15))]
    q1 = next(r for r in renewal_grr_by_quarter(accts, START, AS_OF) if r["quarter"] == "2025-Q1")
    assert q1["renewals"] == 2 and q1["churns"] == 1
    assert abs(q1["grr"] - 0.75) < 1e-9 and q1["partial"] is False


def test_arr_up_for_renewal_is_rebuilt_from_seats_before_expansion():
    # grew from 10 to 20 seats at the 2026-03 renewal; ARR now 24k -> 12k before that renewal
    a = acct("x", date(2024, 3, 5), arr=24000, s=seats(10, grow_at=date(2026, 3, 1), to=20))
    q = {r["quarter"]: r for r in renewal_grr_by_quarter([a], START, AS_OF)}
    assert q["2025-Q1"]["up_arr"] == 12000 and q["2026-Q1"]["up_arr"] == 12000


def test_partial_quarters_are_marked():
    a = acct("p", date(2023, 10, 20))
    q = {r["quarter"]: r for r in renewal_grr_by_quarter([a], START, AS_OF)}
    assert q["2026-Q4"]["partial"] is True and q["2025-Q4"]["partial"] is False


def test_trailing_retention_cohort_grr_logo_churn_and_seat_proxy():
    accts = [acct("stay", date(2022, 1, 1), arr=40000, s=seats(10, grow_at=date(2026, 6, 1), to=20)),
             acct("gone", date(2022, 4, 1), arr=20000, churn=date(2026, 4, 1)),
             acct("gone_before", date(2021, 5, 1), arr=5000, churn=date(2025, 5, 1)),   # not in cohort
             acct("new", date(2026, 2, 1), arr=9000)]                                   # not in cohort
    r = trailing_retention(accts, AS_OF)
    assert r["start"] == "2025-12-01" and r["cohort"] == 2
    assert r["start_arr"] == 40000 and r["churned_arr"] == 20000      # 20k (stay, rebuilt) + 20k
    assert r["grr"] == 0.5 and r["logo_churn"] == 0.5
    assert r["nrr_seat_proxy"] == 1.0                                  # 40k now / 40k start


def test_wilson_interval():
    lo, hi = wilson(8, 66)
    assert 0.06 < lo < 0.08 and 0.19 < hi < 0.21
    assert wilson(0, 0) is None


def test_red_precision_needs_follow_up_window():
    bands = {"a": {date(2026, 6, 1): "red", date(2026, 7, 1): "red", date(2026, 10, 1): "red"},
             "b": {date(2026, 5, 1): "red"}, "c": {date(2026, 5, 1): "green"}}
    churn = {"a": date(2026, 8, 14), "b": None, "c": None}
    r = red_precision(bands, churn, last_month=date(2026, 11, 1))
    # a: Jun, Jul count (Oct has no 3-month follow-up); both churn within 3 months. b: May red, no churn.
    assert r == {"red_months": 3, "churned_within": 2, "precision": 2 / 3}
