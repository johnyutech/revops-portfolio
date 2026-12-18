"""Draw the retention charts from the Supabase views into docs/retention/.

Usage: python src/build_retention_charts.py
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import psycopg  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from matplotlib.patches import Patch, Rectangle  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

from config import ROOT, require_env  # noqa: E402

OUT = ROOT / "docs" / "retention"
INK, MUTED, GRID, EMPTY = "#191919", "#666666", "#e6e6e6", "#f3f3f3"
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
GRAY = "#b5bcc6"
RAMP = LinearSegmentedColormap.from_list("blue", ["#e4f0fe", "#9dc8f7", "#338ced", "#1b64be", "#0e3d7e"])
MONTHS = [0, 3, 6, 9, 12, 18, 24]
SOURCE = "Synthetic data for a fictional company, Dec 2024 to Nov 2026."

plt.rcParams.update({"font.family": ["Helvetica Neue", "Arial", "DejaVu Sans"], "font.size": 11, "text.color": INK,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": GRID,
                     "figure.facecolor": "white", "savefig.facecolor": "white"})


def frame(fig, title, subtitle, note):
    fig.text(0.03, 0.955, title, fontsize=16, fontweight="bold", va="top")
    fig.text(0.03, 0.895, subtitle, fontsize=11, color=MUTED, va="top")
    fig.text(0.03, 0.025, f"{note} {SOURCE}", fontsize=9, color=MUTED, va="bottom")


def clean(ax):
    for s in ax.spines.values():
        s.set_visible(False)
    ax.tick_params(length=0)


def heat(ax, rows, labels, title):
    """rows: {row key: {month: (share, complete)}}. Missing = not reached yet."""
    worst = 0.20          # 20% lost or more gets the darkest shade
    for i, key in enumerate(rows):
        for j, m in enumerate(MONTHS):
            cell = rows[key].get(m)
            share, complete = cell if cell else (None, True)
            t = 0.0 if share is None else float(min(1, (1 - share) / worst))     # float: the colormap reads ints as indexes
            ax.add_patch(Rectangle((j + 0.02, i + 0.04), 0.96, 0.92, lw=0, fc=EMPTY if share is None else RAMP(t)))
            if share is not None:
                ax.text(j + 0.5, i + 0.5, f"{100 * share:.0f}%" + ("" if complete else "*"), ha="center", va="center",
                        fontsize=10.5, color="white" if t > 0.42 else INK)
    ax.set(xlim=(0, len(MONTHS)), ylim=(len(rows), 0))
    ax.set_xticks([j + 0.5 for j in range(len(MONTHS))], MONTHS)
    ax.set_yticks([i + 0.5 for i in range(len(rows))], labels)
    ax.set_title(title, loc="left", fontsize=11.5, fontweight="bold", pad=10)
    clean(ax)


def cohort_heatmap(conn):
    new, size, legacy, lsize = {}, {}, {}, {}
    for r in conn.execute("select * from v_retention_cohort order by cohort, months"):
        new.setdefault(r["cohort"], {})[r["months"]] = (float(r["gross_retention"]), r["is_complete"])
        size[r["cohort"]] = (r["cohort_customers"])
    for r in conn.execute("select * from v_retention_cohort_legacy order by start_year, months"):
        legacy.setdefault(r["start_year"], {})[r["months"]] = (float(r["gross_retention"]), True)
        lsize[r["start_year"]] = r["customers"]
    done = [(float(r["initial_arr"]), float(r["gross_retention"])) for r in conn.execute(
        "select initial_arr, gross_retention from v_retention_cohort where months = 12 and is_complete")]
    kept = sum(a * g for a, g in done) / sum(a for a, _ in done)

    fig, (a, b) = plt.subplots(1, 2, figsize=(14, 6.4), gridspec_kw={"width_ratios": [1, 1], "wspace": 0.32})
    fig.subplots_adjust(left=0.13, right=0.98, top=0.76, bottom=0.18)
    heat(a, new, [f"{c}  (n={size[c]})" for c in new], "Signed since Dec 2024: full history")
    a.set(xlabel="Months since contract start", ylabel="Contract-start quarter")
    heat(b, legacy, [f"{y}  (n={lsize[y]})" for y in legacy], "Signed earlier: survivors, indexed to Nov 30, 2024")
    b.set(xlabel="Months since Nov 30, 2024", ylabel="Contract-start year")
    a.yaxis.labelpad = b.yaxis.labelpad = 10
    frame(fig, f"Revenue holds until the first renewal, then new cohorts keep {kept:.0%} of it",
          "Share of starting ARR still under contract, before expansion. Darker = more lost.",
          "* Only part of the cohort has reached that month. Gray = not reached. Annual contracts make months 3-9 100% by design.")
    fig.savefig(OUT / "cohort_heatmap.png", dpi=160)


def waterfall(conn):
    rows = conn.execute("select * from v_arr_waterfall_quarterly order by quarter_start").fetchall()
    fig, ax = plt.subplots(figsize=(14, 6.8))
    fig.subplots_adjust(left=0.07, right=0.98, top=0.76, bottom=0.17)
    m = lambda v: float(v) / 1e6  # noqa: E731
    x, ticks = 0.0, []
    ax.hlines(m(rows[0]["start_arr"]), -1.25, -0.4, color=INK, lw=2.5)
    ax.text(-0.82, m(rows[0]["start_arr"]) - 0.18, f"${m(rows[0]['start_arr']):.1f}M", ha="center", va="top", fontsize=10, fontweight="bold")
    for r in rows:
        level = m(r["start_arr"])
        for k, (col, color) in enumerate((("new_arr", BLUE), ("expansion_arr", AQUA), ("churn_arr", ORANGE))):
            d = m(r[col])
            if d:
                ax.bar(x + k * 0.8, d, bottom=level, width=0.66, color=color, lw=0, zorder=3)
                if col == "churn_arr" and abs(d) >= 0.1:
                    ax.text(x + k * 0.8, level + d - 0.08, f"-${abs(d) * 1000:.0f}k", ha="center", va="top", fontsize=9.5)
            level += d
        end = m(r["end_arr"])
        ax.hlines(end, x + 2.6, x + 3.3, color=INK, lw=2.5, zorder=4)
        ax.text(x + 2.95, end + 0.13, f"${end:.1f}M", ha="center", va="bottom", fontsize=10, fontweight="bold")
        ticks.append((x + 1.3, r["quarter"].replace("-", " ") + ("\n(partial)" if r["is_partial"] else "")))
        x += 4.0
    ax.set_xticks([t for t, _ in ticks], [t for _, t in ticks])
    ax.set(ylabel="ARR", ylim=(16.5, 26.4), xlim=(-1.6, x - 0.3))
    ax.yaxis.set_major_formatter(lambda v, _: f"${v:.0f}M")
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    clean(ax)
    ax.legend(handles=[Patch(color=BLUE, label="New customers"), Patch(color=AQUA, label="Expansion at renewal"),
                       Patch(color=ORANGE, label="Churn")], loc="upper left", frameon=False, ncol=3, bbox_to_anchor=(0, 1.09))
    frame(fig, "ARR grew every quarter, but churn climbed through 2026 as three large customers left",
          "Each step starts where the last one ended. Black lines mark ARR at quarter end.",
          "Axis starts at $16.5M. No contraction appears because the data records no seat reductions. 2024 Q4 is 1 month, 2026 Q4 is 2.")
    fig.savefig(OUT / "arr_waterfall.png", dpi=160)


def segments(conn):
    rows = {r["value"]: r for r in conn.execute("select * from v_retention_ttm where dimension = 'Segment'")}
    order = ["SMB", "Mid-Market", "Enterprise"]
    total = sum(float(r["churn_arr"]) for r in rows.values())
    start = sum(float(r["start_arr"]) for r in rows.values())
    smb_lost, smb_arr = float(rows["SMB"]["churn_arr"]) / total, float(rows["SMB"]["start_arr"]) / start
    fig, (a, b) = plt.subplots(1, 2, figsize=(14, 5.2), gridspec_kw={"wspace": 0.12})
    fig.subplots_adjust(left=0.16, right=0.97, top=0.70, bottom=0.21)
    nrr = [100 * float(rows[s]["end_arr"]) / float(rows[s]["start_arr"]) for s in order]
    lost = [-float(rows[s]["churn_arr"]) / 1e3 for s in order]
    for ax, vals, fmt, title, label, top in (
            (a, nrr, lambda v: f"{v:.1f}%", "Net revenue retention (rate)", "NRR, trailing 12 months (%)", 128),
            (b, lost, lambda v: f"${v:,.0f}k", "ARR lost to churn (dollars)", "Churned ARR, trailing 12 months ($ thousands)", 1080)):
        ax.barh(range(3), vals, height=0.42, color=BLUE, lw=0, zorder=3)
        for i, v in enumerate(vals):
            inside = ax is a          # NRR labels would run into the 100% line
            ax.text(v + top * 0.012 * (-1 if inside else 1), i, fmt(v), va="center", ha="right" if inside else "left",
                    fontweight="bold", color="white" if inside else INK)
        ax.set(xlim=(0, top), ylim=(2.6, -0.6), xlabel=label)
        ax.set_title(title, loc="left", fontsize=11.5, fontweight="bold", pad=10)
        ax.grid(axis="x", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        clean(ax)
    a.axvline(100, color=MUTED, lw=1.5, ls=(0, (6, 4)), zorder=2)
    a.text(101.5, -0.5, "100% = no net loss", ha="left", va="bottom", fontsize=9, color=MUTED)
    a.set_xticks(range(0, 101, 20))
    a.set_yticks(range(3), [f"{s}\n{rows[s]['churned_customers']} of {rows[s]['start_customers']} customers left" for s in order], color=INK)
    b.set_yticks([])
    frame(fig, f"SMB retains worst, but it is only {smb_arr:.0%} of ARR and {smb_lost:.0%} of the dollars lost",
          "Customers under contract on Dec 1, 2025, followed to Nov 30, 2026.",
          "Few customers left in each segment, so treat the ranking as directional.")
    fig.savefig(OUT / "nrr_by_segment.png", dpi=160)


def loss_by_size(conn):
    rows = conn.execute((ROOT / "analysis" / "retention" / "10_loss_by_size.sql").read_text()).fetchall()
    fig, (a, b) = plt.subplots(1, 2, figsize=(14, 5.2), gridspec_kw={"wspace": 0.12})
    fig.subplots_adjust(left=0.16, right=0.97, top=0.70, bottom=0.21)
    for i, r in enumerate(rows):
        for dy, v, color in ((-0.17, float(r["pct_of_start_arr"]), GRAY), (0.17, float(r["pct_of_arr_lost"]), BLUE)):
            a.barh(i + dy, v, height=0.3, color=color, lw=0, zorder=3)
            a.text(v + 0.8, i + dy, f"{v:.0f}%", va="center", fontweight="bold", color=INK)
        v = float(r["arr_lost"]) / r["lost"] / 1e3
        b.barh(i, v, height=0.42, color=BLUE, lw=0, zorder=3)
        b.text(v + 4, i, f"${v:,.0f}k", va="center", fontweight="bold", color=INK)
    a.set_yticks(range(len(rows)), [f"{r['size_band'][3:].replace('$', chr(92) + '$')}\n{r['lost']} of {r['customers']} customers left" for r in rows], color=INK)
    b.set_yticks([])
    a.set(xlim=(0, 72), ylim=(2.6, -0.6), xlabel="Share of total (%)")
    b.set(xlim=(0, 380), ylim=(2.6, -0.6), xlabel="Average ARR per lost customer ($ thousands)")
    for ax, title in ((a, "Share of starting ARR and of ARR lost"), (b, "What one lost customer costs")):
        ax.set_title(title, loc="left", fontsize=11.5, fontweight="bold", pad=10)
        ax.grid(axis="x", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        clean(ax)
    a.legend(handles=[Patch(color=GRAY, label="Share of starting ARR"), Patch(color=BLUE, label="Share of ARR lost")],
             loc="lower right", frameon=False)
    frame(fig, "Large customers don't leave more often. Each one just costs far more",
          "Customers under contract on Dec 1, 2025, by their ARR that day, followed to Nov 30, 2026.",
          "Only three $250k+ customers left, so one more or fewer would move that share a lot.")
    fig.savefig(OUT / "loss_by_size.png", dpi=160)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with psycopg.connect(require_env("SUPABASE_DB_URL"), row_factory=dict_row) as conn:
        conn.read_only = True
        for draw in (cohort_heatmap, waterfall, segments, loss_by_size):
            draw(conn)
    print(f"Wrote {', '.join(sorted(p.name for p in OUT.glob('*.png')))} to {OUT.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
