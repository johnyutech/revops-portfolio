# Tableau build guide: Routelark revenue & renewals

Rebuild the [code dashboard](https://johnyutech.github.io/revops-portfolio/dashboard/) in Tableau Public from the CSVs in this folder. Same questions, same numbers. Plan on about 3–4 hours.

**Contents:** [1 Extracts](#1-the-extracts) · [2 Connect](#2-connect-the-data) · [3 Parameters](#3-parameters) · [4 Calculated fields](#4-calculated-fields) · [5 Sheets](#5-the-sheets) · [6 Dashboard](#6-assemble-the-dashboard) · [7 Check the numbers](#7-check-the-numbers) · [8 Publish](#8-publish) · [9 Refresh](#9-refresh-later)

All data is the synthetic Routelark dataset, as of **Nov 30, 2026**.

---

## 1. The extracts

Written by `python src/export_tableau.py` from the Supabase views `v_deal_facts` and `v_account_health` (Tableau Public can't connect to Postgres, so the workbook runs on files).

| File | Grain | Used for |
|---|---|---|
| `deals.csv` | one row per opportunity (500) | pipeline, reps, sources, losses, bookings |
| `account_health.csv` | one row per active account, latest score (250) | hero tile, renewal call list |
| `health_history.csv` | active account × month, last 12 months | "when did they start sliding" line chart |
| `renewal_quarters.csv` | segment × quarter (`All` is a segment row) | gross revenue retention by quarter |
| `kpis.csv` | segment × metric | 12-month GRR tile, and the answers for section 7 |
| `rep_scorecard.csv` | one row per rep | reference only, for checking the rep calcs in section 7 |

Two things are precomputed because they don't belong in Tableau calcs: retention (ARR on a past date is rebuilt from seat history) and the Wilson 90% range.

## 2. Connect the data

1. Open Tableau Public → **Connect → To a File → Text file** → `deals.csv`.
2. Add the other files as **separate data sources** (Data → New Data Source), not joins or relationships. Each sheet uses one source; a parameter (next section) filters them all at once, which is simpler than cross-source filters.
3. On each source, check the field types:
   - `is_closed`, `is_won`, `partial` → **Boolean** (Tableau reads `True`/`False` as booleans; if it shows them as strings, change the type).
   - all `*_date` fields and `month` → **Date**.
   - `amount`, `arr`, `up_arr`, `churned_arr`, `value` → **Number (decimal)**.
   - In `deals.csv`, `amount` is empty for 3 open deals. Leave it null, don't replace it with 0.
4. Rename the sources so sheets are easy to read: **Deals, Health, Health History, Renewal Quarters, KPIs**.

## 3. Parameters

| Name | Type | Value | Notes |
|---|---|---|---|
| `As Of` | Date | 2026-11-30 | "Today" for the dataset. Every stale, past-due and days-left calc uses it. |
| `Segment Param` | String, list | All, SMB, Mid-Market, Enterprise | Show the parameter control on the dashboard. (Not just `Segment`: that name is taken by the field.) |

Segment filter calcs, one per source. Put each on **Filters → True** in every sheet of that source.

```
// Deals, Health, Health History:  [Segment Match]
[Segment Param] = "All" OR [Segment] = [Segment Param]

// Renewal Quarters, KPIs (these files have an "All" row of their own):  [Segment Match]
[Segment] = [Segment Param]
```

## 4. Calculated fields

### Deals

```
// Is Open
NOT [Is Closed] AND NOT ISNULL([Amount])

// Needs Cleanup: no activity in 30+ days, or past its close date. Every past-due deal is also stale.
[Is Open] AND ( [Last Activity Date] < DATEADD('day', -30, [As Of]) OR [Close Date] < [As Of] )

// Pipeline Status
IF NOT [Is Open] THEN NULL ELSEIF [Needs Cleanup] THEN "Needs cleanup" ELSE "Healthy" END

// Close Bucket  (past-due deals collapse into one bar before the first open month)
IF [Close Date] < [As Of] THEN DATEADD('month', -1, DATETRUNC('month', [As Of]))
ELSE DATETRUNC('month', [Close Date]) END

// Win Rate
SUM(INT([Is Won])) / SUM(INT([Is Closed]))

// Median Days to Win
MEDIAN(IF [Is Won] THEN [Cycle Days] END)

// Rest of Segment Win Rate  (the other reps in the same segment, excluding this rep)
( MIN({FIXED [Segment]: SUM(INT([Is Won]))})    - MIN({FIXED [Rep]: SUM(INT([Is Won]))}) ) /
( MIN({FIXED [Segment]: SUM(INT([Is Closed]))}) - MIN({FIXED [Rep]: SUM(INT([Is Closed]))}) )

// Gap vs Segment (pts)
([Win Rate] - [Rest of Segment Win Rate]) * 100

// Loss Reason (clean)
IF [Is Closed] AND NOT [Is Won] THEN IFNULL([Loss Reason], "Unrecorded") END

// Won Amount
IF [Is Won] THEN [Amount] END

// Quarter Is Partial
[Close Yq] = "2026-Q4"
```

### Health

```
// Days to Renewal
DATEDIFF('day', [As Of], [Renewal Date])

// In Renewal Window
[Days to Renewal] > 0 AND [Days to Renewal] <= 120

// Red Renewing
[In Renewal Window] AND [Band] = "red"

// Red ARR Renewing      → the hero number
SUM(IF [Red Renewing] THEN [Arr] END)

// ARR Renewing
SUM(IF [In Renewal Window] THEN [Arr] END)

// Priority  (ARR at risk per day left; sort the call list by this, descending)
[Arr] * (1 - [Score] / 100) / MAX(1, [Days to Renewal])

// Next Step (rule-based)
(IF [Days to Renewal] <= 45 THEN "Exec call this week · " ELSE "" END) +
(IF STARTSWITH([Reason], "Active users down") THEN "Usage review: who stopped logging in"
 ELSEIF STARTSWITH([Reason], "Only") THEN "Seat review: re-onboard or right-size"
 ELSEIF STARTSWITH([Reason], "Feature adoption") THEN "Enablement on unused features"
 ELSEIF STARTSWITH([Reason], "Support strain") THEN "Clear open tickets first"
 ELSE "Check in" END)

// Band Label  (status colour is always paired with a word and an icon)
CASE [Band] WHEN "red" THEN "✕ Red" WHEN "yellow" THEN "! Yellow" ELSE "✓ Green" END
```

### Renewal Quarters

```
// GRR (weighted, so an "All" or multi-quarter total is right)
1 - SUM([Churned Arr]) / SUM([Up Arr])
```

### Colours

Use the same colours as the code dashboard (Format → or Edit Colors → each value):

| Use | Hex |
|---|---|
| Main series, Healthy, positive gap | `#257de0` |
| Needs cleanup | `#f47230` |
| Negative gap | `#ec4647` |
| Red band | `#dc3c3d` |
| Yellow band | `#fbb315` |
| Green band | `#0aac23` |
| Gridlines | `#e7e7e7`, thin; drop row and column dividers |

## 5. The sheets

Make each sheet a question, the same as the code dashboard. Turn off borders and use thin bars (Size slider about a third).

| # | Sheet (title) | Source | Build |
|---|---|---|---|
| 1 | **Red ARR renewing in the next 120 days** (hero tile) | Health | Text mark: `Red ARR Renewing`, formatted `$#,##0,K`, about 48pt. Second line: `CNT` of accounts where `Red Renewing` + " of " + accounts in window. |
| 2–4 | **Active ARR**, **Healthy open pipeline**, **Q4 2026 bookings to date** (tiles) | Health, Deals, Deals | `SUM(Arr)`; `SUM(IF [Pipeline Status]="Healthy" THEN [Amount] END)` with "of" `SUM(IF [Is Open] THEN [Amount] END)`; `SUM([Won Amount])` filtered to `Close Yq = 2026-Q4`, with 2025-Q4 alongside. |
| 5 | **Gross revenue retention, last 12 months** (tile) | KPIs | Filter `Metric = grr_12m`; text `SUM(Value)` as a percent. Add `logo_churn_12m` and `nrr_seat_proxy_12m` as a second line, labelled "seat-based NRR proxy". |
| 6 | **Which renewals need a call this week?** | Health | Text table. Filter `Red Renewing = True`. Rows: Account Name, Segment, Renewal Date, Days to Renewal, Band Label, Reason, High Tickets 90d, Last Csat, Last Csat Date, Csm, Next Step. Measure: `SUM(Arr)`. Sort Account Name by `Priority` descending. Turn on Analysis → Totals → Column grand totals for ARR. |
| 7 | **Watch list** | Health | Same table, filter `Band = yellow`. |
| 8 | **Are we keeping the revenue that comes up for renewal?** | Renewal Quarters | Columns: `Quarter`; Rows: `GRR`. Line with circle markers. Put `Partial` on Shape (filled vs open circle) and add "Q4 2026 to date" as an annotation. Fix the axis to start at 80% and say so in the subtitle. Tooltip: up_arr, churned_arr, renewals, churns. |
| 9 | **When did the red accounts start sliding?** | Health History | Columns: `MONTH(Month)`; Rows: `AVG(Score)`; Colour: `Group` (Red today `#dc3c3d`, Others `#257de0`). Reference lines at 70 ("Green 70+") and 50 ("Red below 50"), dashed. Label line ends. |
| 10 | **How much open pipeline can we trust, and when does it close?** | Deals | Filter `Is Open`. Columns: `MONTH(Close Bucket)` (discrete). Rows: `SUM(Amount)`. Colour: `Pipeline Status` (Healthy blue, Needs cleanup orange), stacked. Alias the first month "Past due". |
| 11 | **How is each rep converting against the rest of their segment?** | Deals | Rows: Rep, Segment. Columns: `Gap vs Segment (pts)`. Colour: diverging blue/red on the sign. Add the table version below with Win Rate, Rest of Segment Win Rate, and closed deals. Add the Wilson range from `rep_scorecard.csv` as a note: Sofia Lindqvist and Marcus Bell are within chance; don't rank them. |
| 12 | **Which sources should we invest in?** | Deals | Two bar charts side by side: `Win Rate` by Source and `Median Days to Win` by Source. Sort Partner first. |
| 13 | **Why do we lose?** | Deals | Rows: `Loss Reason (clean)` (exclude null). Columns: `CNT(Id)`. Sort descending, put Unrecorded last and lighter. |
| 14 | **How do bookings run through the year?** | Deals | Filter `Is Won` and `Close Date >= 2025-01-01`. Columns: `Close Yq`. Rows: `SUM(Amount)`. Colour opacity on `Quarter Is Partial` (Q4 2026 lighter), label it "to date". |

## 6. Assemble the dashboard

1. **Size:** Fixed, 1200 × 2600 (desktop). Add a Phone layout and let Tableau stack the sheets.
2. **Top:** title "Routelark · Revenue & renewals", subtitle "Synthetic data as of Nov 30, 2026", and the `Segment Param` control.
3. **Tile row:** sheet 1 wide, then 2–5.
4. **Renewals & retention:** sheet 6 full width with 7 collapsed below it (or as a show/hide container), then 8 and 9 side by side.
5. **Pipeline:** 10 full width, 11 full width, 12 and 13 side by side, 14 full width.
6. **Footer** text box with the definitions (copy them from the bottom of the code dashboard) and the honest caveat: the dataset plants a 3-month usage decline before every churn, so the score recovers a planted signal; real data would be noisier.
7. Leave the tooltip **View Data** command on: it does the job of the code dashboard's "Show table" links.

## 7. Check the numbers

Each number must match the [live dashboard](https://johnyutech.github.io/revops-portfolio/dashboard/) and `kpis.csv`. Check with the segment parameter on **All** first, then each segment.

| Number | All | SMB | Mid-Market | Enterprise |
|---|---|---|---|---|
| Red ARR renewing in 120 days | $684,400 (10 accounts) | $142,400 (6) | $204,100 (3) | $337,900 (1) |
| Active ARR | $25,449,600 | $1,812,700 | $9,090,400 | $14,546,500 |
| 12-month GRR | 91.8% | 83.9% | 91.0% | 93.0% |
| Open pipeline (with an amount) | $9,668,700 | $314,900 | $2,614,900 | $6,738,900 |
| Healthy pipeline | $6,018,800 | $172,500 | $1,462,500 | $4,383,800 |
| Q4 2026 bookings to date | $1,015,500 | $88,100 | $623,600 | $303,800 |

Also:
- **Renewal GRR by quarter (All):** Q1 2025 99.7% · Q2 95.5% · Q3 97.2% · Q4 96.9% · Q1 2026 95.1% · Q2 89.1% · Q3 90.5% · Q4 2026 88.7% (partial).
- **Rep gaps vs the rest of their segment:** Priya Raman +29.0 · Maya Okafor +13.5 · Luis Fernandez +12.7 · Sofia Lindqvist +1.1 · Marcus Bell −1.1 · Owen Gallagher −11.1 · Hannah Brooks −18.9 · Derek Holloway −25.3. Check these against `rep_scorecard.csv`.
- **Call list:** Jimenez Mechanical first, then Ironwood Alarm & Monitoring and Le & Garcia Facility Services LLC.

If a pipeline number is off, the usual cause is a missing `Is Open` filter (the 3 deals without an amount) or the `As Of` parameter left at today's date.

## 8. Publish

1. **File → Save to Tableau Public As…** → name it "Routelark Revenue & Renewals". Sign in when Tableau asks (do this yourself).
2. On the Tableau Public page: turn **off** "Show sheets as tabs", add a description that links back to the GitHub repo, and make sure **Allow access** for downloads is set the way you want.
3. Send me the link and I'll add it to the README next to the code dashboard, with a screenshot.

## 9. Refresh later

Tableau Public doesn't refresh from local files by itself. When the data changes: run `python src/export_tableau.py`, open the workbook, **Data → Refresh** each source, check section 7, and save to Tableau Public again.
