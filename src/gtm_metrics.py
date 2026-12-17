"""GTM metric definitions for the Week 4 dashboard. Pure functions, unit-tested in tests/test_gtm_metrics.py.

Data limits these definitions respect (see generate_data.py):
- Contracts are annual; renewals and churn fall on contract anniversaries, so churn = a lost renewal.
- Accounts carry CURRENT ARR only. ARR at an earlier date is rebuilt from seats:
  arr_then = arr_now * seats_then / seats_now (seats by month from product usage). Churned ARR is frozen at churn.
- There is no downsell in the data, so seat-based expansion is upside only.
- Open deals' stage is synthetic (set from cycle progress) and closed deals keep no stage history,
  so nothing here weights pipeline by stage.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from math import sqrt

from health.score import add_months


@dataclass
class Account:
    id: str
    segment: str
    status: str                  # active | churned
    arr: float
    contract_start: date
    renewal: date | None         # next renewal (active) or the anniversary it churned on (churned)
    churn: date | None
    seats: dict[date, int] = field(default_factory=dict)   # month -> seats purchased

    def seats_at(self, d: date) -> int | None:
        """Seats in the last usage month at or before d (first month if d precedes the data)."""
        months = sorted(self.seats)
        if not months:
            return None
        before = [m for m in months if m <= d]
        return self.seats[before[-1]] if before else self.seats[months[0]]

    def arr_at(self, d: date) -> float:
        ref = self.seats[max(self.seats)] if self.seats else None
        then = self.seats_at(d)
        return self.arr if not ref or not then else self.arr * then / ref


def quarter(d: date) -> str:
    return f"{d.year}-Q{(d.month - 1) // 3 + 1}"


def anniversaries(a: Account, start: date, end: date) -> list[date]:
    """Contract anniversaries in [start, end] (renewal events), at least one year after the start date."""
    out, k = [], 1
    while True:
        try:
            d = a.contract_start.replace(year=a.contract_start.year + k)
        except ValueError:                                   # Feb 29
            d = date(a.contract_start.year + k, 3, 1)
        if d > end or (a.churn and d > a.churn):
            return out
        if d >= start:
            out.append(d)
        k += 1


def renewal_grr_by_quarter(accounts: list[Account], start: date, end: date) -> list[dict]:
    """Per quarter: 1 - churned ARR / ARR up for renewal. Cohort = every account-anniversary in the quarter;
    ARR up = ARR the month before the anniversary (rebuilt from seats). Quarters only partly inside
    [start, end] are marked partial."""
    q: dict[str, dict] = {}
    for a in accounts:
        for d in anniversaries(a, start, end):
            row = q.setdefault(quarter(d), {"quarter": quarter(d), "up_arr": 0.0, "churned_arr": 0.0,
                                            "renewals": 0, "churns": 0})
            arr = a.arr_at(add_months(d.replace(day=1), -1))
            row["up_arr"] += arr
            row["renewals"] += 1
            if a.churn == d:
                row["churned_arr"] += arr
                row["churns"] += 1
    out = []
    for k in sorted(q):
        r = q[k]
        y, n = int(k[:4]), int(k[-1])
        qs, qe = date(y, 3 * n - 2, 1), add_months(date(y, 3 * n - 2, 1), 3) - timedelta(days=1)
        r["partial"] = qs < start or qe > end
        r["grr"] = 1 - r["churned_arr"] / r["up_arr"] if r["up_arr"] else None
        out.append(r)
    return out


def trailing_retention(accounts: list[Account], as_of: date, months: int = 12) -> dict:
    """Cohort = accounts under contract at the window start. GRR = 1 - churned ARR / starting ARR;
    logo churn = churned accounts / cohort; seat-proxy NRR = ARR now of survivors / starting ARR."""
    start = add_months(as_of.replace(day=1), -(months - 1))           # e.g. 2025-12-01 for as_of 2026-11-30
    cohort = [a for a in accounts if a.contract_start < start and (a.churn is None or a.churn >= start)]
    start_arr = sum(a.arr_at(start) for a in cohort)
    churned = [a for a in cohort if a.churn is not None and a.churn <= as_of]
    churned_arr = sum(a.arr_at(start) for a in churned)
    survivors_now = sum(a.arr for a in cohort if a.churn is None)
    return {"start": start.isoformat(), "cohort": len(cohort), "start_arr": start_arr,
            "churned": len(churned), "churned_arr": churned_arr,
            "grr": 1 - churned_arr / start_arr if start_arr else None,
            "logo_churn": len(churned) / len(cohort) if cohort else None,
            "nrr_seat_proxy": survivors_now / start_arr if start_arr else None}


def wilson(wins: int, n: int, z: float = 1.645) -> tuple[float, float] | None:
    """Wilson score interval (90% by default) for a win rate."""
    if not n:
        return None
    p = wins / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def is_stale(last_activity: date, as_of: date, days: int = 30) -> bool:
    return last_activity < as_of - timedelta(days=days)


def red_precision(bands: dict[str, dict[date, str]], churn: dict[str, date | None], last_month: date,
                  horizon: int = 3) -> dict:
    """Of all account-months scored red (with `horizon` months of follow-up observable), the share whose
    account churned within the next `horizon` months."""
    red = hits = 0
    for acc, by_month in bands.items():
        for m, band in by_month.items():
            if band != "red" or add_months(m, horizon) > last_month:
                continue
            red += 1
            c = churn.get(acc)
            if c is not None and m < c.replace(day=1) <= add_months(m, horizon):
                hits += 1
    return {"red_months": red, "churned_within": hits, "precision": hits / red if red else None}
