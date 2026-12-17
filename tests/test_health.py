from datetime import date

from health.score import Ticket, Usage, add_months, band, score_account

NOV = date(2026, 11, 1)


def usage(active_by_month: dict[int, int], seats=50, adoption=0.7):
    """active_by_month: months back from NOV (0 = NOV) -> active users."""
    return [Usage(add_months(NOV, -k), seats, a, adoption) for k, a in active_by_month.items()]


def steady(n=40, adoption=0.7):
    return usage({k: n for k in range(7)}, adoption=adoption)


def test_add_months_crosses_years():
    assert add_months(date(2026, 1, 1), -1) == date(2025, 12, 1)
    assert add_months(date(2026, 11, 1), 2) == date(2027, 1, 1)


def test_healthy_account_is_green_with_full_points():
    h = score_account(steady(), [], NOV)
    assert h.score == 100 and h.band == "green" and h.reason == "Healthy usage and support"


def test_sliding_account_is_red_and_names_the_drop():
    # 40 active a quarter earlier, then 0.82 -> 0.62 -> 0.44 as in the planted decline
    u = usage({6: 40, 5: 40, 4: 40, 3: 40, 2: 33, 1: 25, 0: 18}, adoption=0.35)
    h = score_account(u, [Ticket(date(2026, 11, 3), "High", 2)], NOV)
    assert h.band == "red"
    assert h.usage_trend == 0.45
    assert h.reason in ("Active users down 55% vs a quarter earlier", "Only 36% of seats active")


def test_new_account_without_baseline_is_not_penalized_for_trend():
    h = score_account(usage({1: 40, 0: 40}), [], NOV)
    assert h.usage_trend is None and h.score == 100


def test_no_usage_in_month_returns_none():
    assert score_account(usage({1: 40}), [], NOV) is None


def test_only_tickets_in_the_90_days_to_month_end_count():
    t = [Ticket(date(2026, 11, 30), "Urgent", 1),     # in window
         Ticket(date(2026, 9, 2), "High", None),      # in window: 90 days before Dec 1
         Ticket(date(2026, 9, 1), "Urgent", 1),       # too old
         Ticket(date(2026, 12, 1), "Urgent", 1)]      # after the month
    h = score_account(steady(), t, NOV)
    assert h.tickets_90d == 2 and h.high_tickets_90d == 2 and h.csat_90d == 1.0
    # support: 20 - 2*4 (high) - 0 (only 2 tickets) - 5*(4-1) -> clamped at 0
    assert h.score == 80 and h.band == "green"


def test_support_strain_is_named_when_it_is_the_worst_part():
    t = [Ticket(date(2026, 11, d), "Urgent", 1) for d in (2, 5, 9, 12)]
    h = score_account(steady(), t, NOV)
    assert h.score == 80
    assert h.reason == "Healthy usage and support"          # still green: no alarm
    h2 = score_account(steady(n=30, adoption=0.45), t, NOV)
    assert h2.band != "green" and h2.reason.startswith("Support strain: 4 tickets, 4 High/Urgent, CSAT 1.0")


def test_band_edges():
    assert band(70) == "green" and band(69) == "yellow" and band(50) == "yellow" and band(49) == "red"
