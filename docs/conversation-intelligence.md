# Conversation intelligence

[← Back to the README](../README.md)

**5 accounts are green on the [health score](dashboard-and-health-score.md) but told their CSM something that puts a renewal at risk** (a champion leaving, a budget freeze, a competitive evaluation): $994k of ARR the usage-based score can't see. The pipeline reads every sales and CSM conversation into a fixed schema, puts the result on the HubSpot deal or company, and the weekly Slack digest leads with what it found.

```mermaid
flowchart LR
    S[spec.py<br/>seeded plan, tied to<br/>real deals and accounts] --> W[Claude Code subagents<br/>write 100 transcripts]
    W --> C[(Supabase<br/>conversations)]
    C --> X[extract_insights.py --export<br/>redact phones and emails,<br/>skip cached hashes]
    X --> R[Claude Code subagents<br/>read each transcript<br/>blind to the plan]
    R --> V[extract_insights.py --ingest<br/>Pydantic schema, type rules,<br/>verbatim quotes, 1 retry]
    V --> I[(conversation_insights<br/>+ views)]
    I --> H[crm_writeback.py<br/>rl_ai_* fields, tasks,<br/>drafted CSM notes]
    I --> E[eval_extraction.py<br/>EVAL.md]
    I --> N[insights_report.py<br/>INSIGHTS.md]
    I --> D[voc_digest.py<br/>weekly Slack digest]
    L[labels.json<br/>20 labels by a second<br/>Claude reader, not human] -.-> E
```

**What it found** ([INSIGHTS.md](../INSIGHTS.md), as of Nov 30, 2026):

| Question | Answer |
|---|---|
| Why do we lose? | Competitors 12 of 32 lost deals ($625k), the missing customer SMS ETA texts 7 ($766k), price 5 ($117k) |
| Can we trust the CRM loss reason? | It disagrees with the call on 5 lost deals and is blank on 4, so picklist reporting undercounts competitors and integration effort |
| What do customers object to? | Price leads in SMB (57% of calls); Mid-Market is split between integration effort (56%) and SMS ETAs (52%); Enterprise between SMS ETAs (50%) and integration effort (40%) |
| How do we do against competitors? | 0 of 8 against Truvane; 3 of 7 against Crewmetric, level with the 33% with no competitor. Small n, directional |
| What predicts churn? | Mobile app offline sync came up with 76% of churned or high-risk accounts vs 21% of the rest. 6 active accounts raising it ($490k) renew in the next 120 days |
| What doesn't matter? | The time-off calendar request: 31% of won and 31% of lost deals |

**Accuracy** ([EVAL.md](../EVAL.md)). The reader recovered what was planted: objections on sales calls P 0.94 / R 1.00, competitors under evaluation 1.00 / 1.00, churn risk 93% exact, and every trap (a former vendor isn't a live competitor, an angry customer whose issue was fixed is low risk, all 5 hidden-risk accounts flagged). **Not done yet:** no person has labeled any conversations. The labeling page for 20 blind labels is ready, and `EVAL.md` will compare them with the AI once I've filled it in. Until then, every score here compares the AI with the plan the transcripts were written from.

**Two things I got wrong and changed, both disclosed in EVAL.md.** Loss driver first scored 0.62: on deals lost to a competitor, the reader gave the reason the customer chose it (price, a missing feature) instead of "competitor". The reports now count a lost deal with a competitor under evaluation as lost to that competitor, the CRM picklist's definition (0.97). Next time it's two fields. And my summary check counted the period in "Inc." as a sentence end, which rejected 6 good answers until I fixed it.

**Write-back to HubSpot**, built so a rep can trust it:
- AI values go only into `rl_ai_*` properties in their own "AI conversation insights" group: primary objection, competitor, sentiment, churn risk, last summary, plus a source field naming the conversation, model, prompt version and date. A field a person has edited in HubSpot is never overwritten, and every write is logged with its before and after value in `crm_writeback_log`.
- Objection, competitor and churn risk below 0.6 confidence aren't written: they become an `[AI review]` task.
- A task per agreed next step with owner and due date, only for open deals and active customers with a conversation in the last 45 days, at most 25 open AI tasks, newest first.
- Every active high-risk account gets a drafted follow-up email as a note, marked `[AI draft — not sent]`, built from its real tickets, usage and renewal date. It apologizes for a product problem only when the customer reported one. An earlier version told a happy customer, whose champion was leaving, that "things haven't been working the way you need"; a test now guards against that.
- Idempotent: a second run wrote 0 values, created 0 tasks and attached 0 notes.

<details><summary>Example drafted CSM follow-up</summary>

```
Subject: Following up on offline sync in the mobile app

Hi Crystal,

Thanks for the candid conversation on September 17. I heard that work your techs complete offline isn't syncing reliably, and I don't want that to keep costing your team time.

Your recent tickets, so we're looking at the same list:
- Configuring job checklists (ticket tkt_01316, opened Oct 16)

I can also see active technicians in Routelark went from 77 to 32 over the last quarter, so I'd like to hear how crews are working today.

Your renewal is on March 10, 2027. Before then I'd like to book 30 minutes with you and our product lead to go through where this stands and what we can commit to. Does Tuesday or Thursday next week work?

Best,
Ethan Cho
```
</details>

**How the data was made.** `src/conversations/spec.py` decides every planted fact up front with a fixed seed: 60 sales calls on real lost, won and open deals (partner-sourced ones warmer), 40 support and CSM conversations on real accounts, churned accounts showing risk 60–90 days before churning. Three objections vary by segment, two fictional competitors (Truvane, Crewmetric) show up mostly in lost deals, and offline sync is the churn theme. It also plants traps: wrong and blank CRM loss reasons, green accounts with hidden risk, angry customers who aren't leaving, and a feature request planted at the same rate in won and lost deals as a control. The answers are in the conversation section of [ANSWER_KEY.md](../ANSWER_KEY.md).

**Honest notes.**
- **No API.** Claude Code subagents on my subscription wrote the transcripts and did the extraction, through files the scripts export and ingest. The pipeline is built the same way an API version would be (schema, retry, content-hash cache keyed by model and prompt version, run log), but there is no per-call cost. The run log records 540,974 subagent tokens for reading all 100 conversations.
- **Same model family on both sides.** Claude wrote the conversations and Claude read them, so the scores are an upper bound. Real Gong or Zoom transcripts are messier. The 20 labels in [EVAL.md](../EVAL.md) are a second Claude reading, not a human one: it agreed with the extractor on every sales-call field and every churn-risk call, which says the reading is consistent, not that it's right. Human labels from `labeling/index.html` are still the real test.
- **Small samples.** 32 lost deals and 8 head-to-heads with each competitor support directional conclusions only.
- **The transcripts reuse phrases.** Five separately written conversations contain "sometimes it shows up four hours later". Real customers would describe the problem in more varied ways.

## Run it
```bash
python src/generate_conversations.py --load        # plan -> spec.json, ANSWER_KEY section, load transcripts to Supabase
python src/extract_insights.py --export DIR        # task files for conversations not yet in the cache
#   (Claude Code subagents write DIR/<id>.json from each task file)
python src/extract_insights.py --ingest DIR        # validate, store, and queue retries; --status shows the runs
python src/label_tool.py                           # labeling/index.html for the 20 blind labels
python src/eval_extraction.py                      # EVAL.md
python src/insights_report.py                      # INSIGHTS.md
python src/crm_writeback.py --dry-run              # print the HubSpot plan; drop --dry-run to write
python src/voc_digest.py --dry-run                 # print the Slack digest; weekly_refresh.yml also posts it
```
