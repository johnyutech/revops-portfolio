"""Account signals: the rules in docs/account-signals/RULES.md, as pure functions (unit tested, no database).

Everything is scored as of a date D, using nothing dated after D, so the same code serves today's list and the backtest.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from conversations.writeback import MIN_CONFIDENCE, TASK_WINDOW_DAYS, USAGE_DROP

IDLE_SHARE = 0.5             # half the seats or more idle
HIGH_TICKETS = 2             # High/Urgent tickets in 90 days
LOW_CSAT = 3.0
FULL_SEATS = 0.95            # expansion: nearly every seat in use
RENEWAL_DAYS = 120           # one signal plus a renewal this close is Call now
MIN_DAYS_FOR_RANK = 30
TOLD_US = {"champion_leaving", "budget_freeze", "evaluating_competitor"}

CALL_RISK, CALL_EXPANSION, WATCH, NONE = "call_now_risk", "call_now_expansion", "watch", "no_signal"
VERDICTS = [CALL_RISK, CALL_EXPANSION, WATCH, NONE]
LABEL = {CALL_RISK: "Call now: risk", CALL_EXPANSION: "Call now: expansion", WATCH: "Watch", NONE: "No signal"}
TYPES = ("usage", "support", "told_us")


@dataclass(frozen=True)
class Talk:
    """The parts of one conversation reading the rules use."""
    conversation_id: str
    occurred_at: date
    churn_risk: str | None
    risk_signals: tuple[str, ...]
    expansion: bool
    confidence: float
    reason: str | None = None


@dataclass
class Verdict:
    account_id: str
    verdict: str
    fired: dict[str, str] = field(default_factory=dict)    # signal type -> one dated line of evidence
    expansion: str | None = None
    days_left: int | None = None
    no_recent_talk: bool = True

    @property
    def is_call(self) -> bool:
        return self.verdict in (CALL_RISK, CALL_EXPANSION)

    def reason(self) -> str:
        """Short enough for a HubSpot field and a Slack line; every claim carries its date or window."""
        bits = list(self.fired.values())
        if self.expansion and self.verdict == CALL_EXPANSION:
            bits.append(self.expansion)
        head = f"{len(self.fired)} of 3 signal types" if self.fired else "No risk signal"
        if self.days_left is not None and self.days_left <= RENEWAL_DAYS:
            head += f", renews in {self.days_left} days"
        tail = ["No conversation in 45 days"] if self.no_recent_talk else []
        return f"{head}. " + ". ".join(b.rstrip(". ") for b in bits + tail)[:900] + "."


def usage_signal(h: dict) -> str | None:
    """h: an account_health row (utilization, usage_trend). None when it doesn't fire."""
    bits = []
    if h.get("usage_trend") is not None and float(h["usage_trend"]) <= 1 - USAGE_DROP:
        bits.append(f"active users down {1 - float(h['usage_trend']):.0%} vs a quarter earlier")
    if h.get("utilization") is not None and 1 - float(h["utilization"]) >= IDLE_SHARE:
        bits.append(f"{1 - float(h['utilization']):.0%} of seats idle")
    return f"Usage ({h['month']:%b %Y}): " + " and ".join(bits) if bits else None


def support_signal(h: dict) -> str | None:
    bits = []
    if (h.get("high_tickets_90d") or 0) >= HIGH_TICKETS:
        bits.append(f"{h['high_tickets_90d']} High/Urgent tickets")
    if h.get("csat_90d") is not None and float(h["csat_90d"]) < LOW_CSAT:
        bits.append(f"CSAT {float(h['csat_90d']):.1f}")
    return "Support (90 days): " + ", ".join(bits) if bits else None


def recent_talk(talks: list[Talk], as_of: date) -> Talk | None:
    """The latest conversation on or before as_of, if it's within the 45-day window."""
    past = [t for t in talks if t.occurred_at <= as_of]
    if not past:
        return None
    latest = max(past, key=lambda t: (t.occurred_at, t.conversation_id))
    return latest if latest.occurred_at >= as_of - timedelta(days=TASK_WINDOW_DAYS) else None


def told_us_signal(t: Talk | None) -> str | None:
    if t is None or t.confidence < MIN_CONFIDENCE:
        return None
    named = [s for s in t.risk_signals if s in TOLD_US]
    if t.churn_risk not in ("medium", "high") and not named:
        return None
    what = ", ".join(s.replace("_", " ") for s in named) or (t.reason or f"{t.churn_risk} churn risk")
    return f"Customer told us ({t.occurred_at:%b %-d}, {t.conversation_id}): {what}"


def expansion_signal(h: dict, t: Talk | None) -> str | None:
    if t is not None and t.expansion:
        return f"Expansion talk ({t.occurred_at:%b %-d}, {t.conversation_id})"
    if h.get("utilization") is not None and float(h["utilization"]) >= FULL_SEATS:
        return f"{float(h['utilization']):.0%} of seats in use ({h['month']:%b %Y})"
    return None


def score(account_id: str, health: dict | None, talks: list[Talk], days_left: int | None, as_of: date) -> Verdict:
    """One account as of as_of. health is that month's account_health row (None if it wasn't scored)."""
    h = health or {}
    t = recent_talk(talks, as_of)
    found = {"usage": usage_signal(h) if health else None, "support": support_signal(h) if health else None,
             "told_us": told_us_signal(t)}
    fired = {k: v for k, v in found.items() if v}
    soon = days_left is not None and days_left <= RENEWAL_DAYS
    if "told_us" in fired or len(fired) >= 2 or (fired and soon):
        verdict = CALL_RISK
    elif fired:
        verdict = WATCH
    else:
        verdict = NONE
    exp = expansion_signal(h, t)
    if verdict == NONE and exp:
        verdict = CALL_EXPANSION
    return Verdict(account_id, verdict, fired, exp, days_left, no_recent_talk=t is None)


def next_renewal(contract_start: date, as_of: date) -> date:
    """The first contract anniversary after as_of (all contracts are 12 months)."""
    for years in range(as_of.year - contract_start.year, as_of.year - contract_start.year + 2):
        try:
            d = contract_start.replace(year=contract_start.year + years)
        except ValueError:      # Feb 29
            d = date(contract_start.year + years, 3, 1)
        if d > as_of:
            return d
    raise ValueError("no renewal found")


def rank(verdicts: list[Verdict], arr: dict[str, float]) -> dict[str, int]:
    """Call now first, then Watch; within each, ARR per day to renewal (renewal list order). No signal: unranked."""
    order = {CALL_RISK: 0, CALL_EXPANSION: 0, WATCH: 1}
    ranked = sorted((v for v in verdicts if v.verdict in order),
                    key=lambda v: (order[v.verdict], -arr.get(v.account_id, 0) / max(v.days_left or 365, MIN_DAYS_FOR_RANK),
                                   v.account_id))
    return {v.account_id: k for k, v in enumerate(ranked, 1)}


def newly_called(now: list[Verdict], before: list[Verdict]) -> list[Verdict]:
    was = {v.account_id for v in before if v.is_call}
    return [v for v in now if v.is_call and v.account_id not in was]
