# Routelark: keeping and growing revenue at a B2B software company

A portfolio project for **sales analytics, customer success and GTM operations** roles. Routelark is a fictional company that sells scheduling software to field-service teams ([company profile](COMPANY.md)). All of its data is synthetic.

**Start here:** [the one-page memo](analysis/retention/MEMO.md) · [the renewal list and forecast](analysis/retention/RENEWALS.md) · [the live dashboard](https://johnyutech.github.io/revops-portfolio/dashboard/)

## What I found, and what I'd do

| Question | Answer | What I'd do |
|---|---|---|
| **Where are we losing revenue?** | $1.78M of ARR in 12 months; gross retention fell from 97.4% to 91.8%. Large customers don't leave more often, but each one costs about $320k | Work large renewals by hand and keep small ones low-touch |
| **Which renewals need us now?** | 25 accounts, $5.24M. Six of $250k+ renew by January 2, and five of those have no conversation on file | Call those six this week, starting with a $388k customer six days from renewal |
| **How much will we keep?** | I'd call $6.61M of the $7.69M renewing in 120 days, with a range of $5.70M to $7.29M | Review weekly and record every outcome |
| **What does our health score miss?** | Five accounts ($994k) score healthy, but the customer told us about a risk | Add what customers say to the renewal list |
| **Can we trust the pipeline?** | $3.65M of the $9.67M open has had no activity for 30+ days | Clean it up before the forecast call |

![Large customers don't leave more often; each one costs far more](docs/retention/loss_by_size.png)

## What I built

| Piece | What it does |
|---|---|
| [Retention analysis](docs/retention-analysis.md) | SQL for retention, a waterfall that reconciles every quarter, a renewal list and a forecast |
| [Dashboard and health score](docs/dashboard-and-health-score.md) | One page for pipeline and renewals, plus a weekly Slack alert with the same list |
| [Account signals](docs/account-signals.md) | One call list for every customer: risk, expansion or watch, with dated evidence, in HubSpot. Backtested on past churns |
| [Conversation intelligence](docs/conversation-intelligence.md) | Turns 100 sales and customer calls into CRM fields, tasks and drafted emails |
| [CRM hygiene bot](docs/hygiene-bot.md) | Fixes safe formatting problems in HubSpot and sends risky ones to a person |
| [Lead routing](docs/lead-routing.md) | Scores new leads, assigns a rep and tells them in Slack |
| [Data foundation](docs/data-foundation.md) | The data model, how it loads into Supabase and HubSpot, and setup steps |

**Tools:** SQL (Postgres on Supabase), Python, HubSpot, n8n, Slack and GitHub Actions.

## What to know before you trust it

- **I planted the patterns, then found them.** The [answer key](ANSWER_KEY.md) lists every one. Finding them shows that the method works, not that it would do as well on real customers.
- **The data is simpler than real life.** It has no seat reductions, discounts, notice periods or sales quotas. [More limits](analysis/retention/EXEC_QUESTIONS.md#what-looks-unrealistic-in-the-data).
- **The AI's readings haven't been checked by a person yet.** They are scored only against the plan the calls were written from.
- **I used AI to build this.** Claude Code wrote much of the code, the synthetic calls and the readings of them.

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env    # add your Supabase and HubSpot keys
python run_all.py       # generate, load and check the data
```

Keys, scopes and single steps are in [Data foundation](docs/data-foundation.md#how-to-run). Each page above ends with its own commands.
