"""The renewal list and forecast, shared by the dashboard, the Slack alert and RENEWALS.md so they can't disagree.

Facts come from the v_upcoming_renewals view. The plan (signer, promises, next step, due date) is a person's work, kept in
analysis/retention/renewal_plan.csv until the team has CRM fields for it. An account without a plan shows "No plan yet".

Usage: python src/renewals.py     # rewrite analysis/retention/RENEWALS.md
"""
from __future__ import annotations

import csv
from datetime import date

import psycopg
from psycopg.rows import dict_row

from config import AS_OF, ROOT, require_env

HERE = ROOT / "analysis" / "retention"
PLAN = HERE / "renewal_plan.csv"
OUT = HERE / "RENEWALS.md"
NO_PLAN = {"signer": "Unknown", "evidence": "", "open_promise": "", "next_step": "No plan yet", "due": ""}


def load_plan(path=PLAN) -> dict[str, dict]:
    with open(path, newline="") as f:
        return {r.pop("account_id"): r for r in csv.DictReader(f)}


def attach_plan(rows: list[dict], plan: dict[str, dict]) -> list[dict]:
    """Add each account's plan. Order is kept: the query already puts the most urgent first."""
    return [{**r, **NO_PLAN, **plan.get(r["account_id"], {})} for r in rows]


def load_list(conn) -> list[dict]:
    """conn must return dict rows."""
    return attach_plan(conn.execute((HERE / "08_renewal_list.sql").read_text()).fetchall(), load_plan())


def load_forecast(conn) -> dict[str, dict]:
    return {r["risk_group"]: r for r in conn.execute((HERE / "11_renewal_forecast.sql").read_text()).fetchall()}


def why(r: dict) -> str:
    """Plain reason an account is listed. Never call a size-only account healthy: nobody has asked."""
    if r["why_listed"] == "red score":
        return r["health_reason"]
    if r["why_listed"] == "customer told us":
        return "Customer told us about a risk"
    return "Large renewal, no conversation on file" if r["last_conversation"] is None else "Large renewal, no known risk"


def usd(v) -> str:
    v = float(v)
    return f"${v / 1e6:.2f}M" if v >= 1e6 else f"${int(v / 1e3 + 0.5)}k" if v else "$0"


def day(d) -> str:
    d = date.fromisoformat(d) if isinstance(d, str) else d
    return f"{d:%b} {d.day}"


def render(rows: list[dict], fc: dict[str, dict], backtest: list[dict]) -> str:
    risk = [r for r in rows if r["why_listed"] != "size only"]
    size = [r for r in rows if r["why_listed"] == "size only"]
    silent = [r for r in size if r["last_conversation"] is None]
    big = [r for r in rows if r["arr"] >= 250000]
    total = lambda rs: usd(sum(r["arr"] for r in rs))  # noqa: E731
    t, g = fc["Total"], {k[0]: v for k, v in fc.items()}
    low = sum(r["below_green"] for r in backtest)
    lost = sum(r["below_green_lost"] for r in backtest)
    kept = [r["pct_arr_kept"] for r in backtest]
    L = ["# Renewal list and forecast", "",
         "> **Synthetic data.** Every customer, name and quote is simulated. As of November 30, 2026.", "",
         f"**{len(rows)} renewals need a person now ({total(rows)}).** {len(risk)} show risk ({total(risk)}). The other "
         f"{len(size)} ({total(size)}) are $250k+ with no known problem, but {len(silent)} of them have no conversation on "
         "file, so nobody has asked.", "",
         f"**Forecast:** of the {usd(t['arr_up'])} renewing in the next 120 days, I'd call **{usd(t['my_call'])}** kept "
         f"({t['pct_kept_in_call']:.0f}%), with a range of {usd(t['low_case'])} to {usd(t['high_case'])}.", "",
         "Facts come from the data. **Next steps and due dates are my recommendations.** The dashboard and the Slack "
         "alert use this same list.", "", "## The list", "",
         "Most urgent first: ARR divided by days left.", "",
         "| # | Account | ARR | Renews | CSM | Why it's here | Who signs | Promise still open | Next step | Due |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        mark = {"red score": "**Red score.** ", "customer told us": "**Customer told us.** "}.get(r["why_listed"], "")
        L.append(f"| {i} | {r['account_name']} | {usd(r['arr'])} | {day(r['renewal_date'])} | {r['csm']} | {mark}"
                 f"{r['evidence'] or why(r)} | {r['signer']} | {r['open_promise']} | {r['next_step']} | "
                 f"{day(r['due']) if r['due'] else ''} |")
    L += ["", "\"Promise still open\" means the data has no record that it was kept. Check with the CSM first.", "",
          "**Running it**", "",
          f"- Review weekly. Start with the {len(big)} renewals of $250k+ ({total(big)}).",
          "- If an account of $50k+ goes 7 days without customer contact, it goes to the VP of Customer Success. Smaller "
          "ones stay with the CSM.",
          "- Don't promise a date for the offline sync fix unless Product gives one.",
          "- Record every outcome: renewed, reduced or lost, and why. No save history exists today.", "",
          "## Forecast: renewals from December 1 to March 30", "",
          *[x for r in rows if r["days_left"] > 120 for x in (f"{r['account_name']} is on the list but renews {day(r['renewal_date'])}, so it isn't in this table.", "")],
          "| Group | Renewals | ARR up | Low | My call | High |", "|---|---|---|---|---|---|"]
    for k in sorted(k for k in fc if k != "Total"):
        r = fc[k]
        L.append(f"| {k[3:]} | {r['renewals']} | {usd(r['arr_up'])} | {usd(r['low_case'])} | {usd(r['my_call'])} | {usd(r['high_case'])} |")
    L += [f"| **Total** | **{t['renewals']}** | **{usd(t['arr_up'])}** | **{usd(t['low_case'])}** | **{usd(t['my_call'])}** | **{usd(t['high_case'])}** |", "",
          "**How I set each group**", "",
          f"- **No known risk:** what accounts with a green score kept over five past 120-day windows. I use the average "
          f"({float(g['1']['my_call'] / g['1']['arr_up']):.0%}) for the call, and the worst and best windows for the range.",
          "- **Customer told us:** 75% kept is my judgment, because no history exists. The range runs from none to all.",
          f"- **Red score:** I count none of it, because {lost} of {low} accounts that were below green in the past windows were lost. "
          "The high case assumes we save half.", "",
          "**What would change it**", "",
          "- Summit is $327k and renews first in its group, so its answer moves the call most in December.",
          "- One surprise loss among the large accounts costs $258k to $484k. That is more than the whole allowance for "
          f"accounts with no known risk ({usd(g['1']['arr_up'] - g['1']['my_call'])}).",
          "- Seat cuts and discounts aren't in the data, so a real result would come in lower.", "",
          f"**Sanity check:** the same five windows kept {min(kept):.0f}% to {max(kept):.0f}% of renewing ARR. My call is below "
          "that range because it counts every red account as lost and takes a quarter off the accounts that told us about a "
          "risk. Red accounts are this predictable only because the simulation gives nearly every lost customer the same "
          "usage decline.", "",
          "**Queries:** [renewal list](08_renewal_list.sql) · [forecast](11_renewal_forecast.sql) · "
          "[backtest](12_forecast_backtest.sql) · [plan file](renewal_plan.csv)", ""]
    return "\n".join(L)


def main() -> None:
    with psycopg.connect(require_env("SUPABASE_DB_URL"), row_factory=dict_row) as conn:
        conn.read_only = True
        rows, fc = load_list(conn), load_forecast(conn)
        back = conn.execute((HERE / "12_forecast_backtest.sql").read_text()).fetchall()
    missing = [r["account_name"] for r in rows if r["next_step"] == NO_PLAN["next_step"]]
    OUT.write_text(render(rows, fc, back))
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(rows)} accounts as of {AS_OF}" + (f". No plan yet: {', '.join(missing)}" if missing else ""))


if __name__ == "__main__":
    main()
