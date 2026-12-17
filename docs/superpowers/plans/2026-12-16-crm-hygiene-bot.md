# CRM Hygiene Bot Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A weekly Python bot that auto-fixes safe formatting problems in HubSpot, raises one HubSpot review task per risky issue (merging duplicates only on a written `Decision: MERGE`), posts a Slack digest that leads with pipeline dollars at risk, and is scored against `ANSWER_KEY.md`.

**Architecture:** Pure logic (rules, checks, duplicate matching, queue planning, digest) lives in `src/hygiene/` and is unit-tested with fixtures. `src/hygiene_bot.py` loads a snapshot from HubSpot + Supabase, plans, applies the safety brake, then writes (HubSpot updates, associations, tasks, merges) and logs every write to Supabase. `src/validate_hygiene.py` produces the scorecard. GitHub Actions runs the bot weekly.

**Tech Stack:** Python 3.12 (`.venv`), requests, psycopg 3, python-dotenv, pytest (new, test-only), HubSpot CRM v3/v4 APIs, Supabase Postgres, Slack incoming webhook, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-16-crm-hygiene-bot-design.md`

## Global Constraints

- Credentials only from `.env` / environment via `config.require_env()`; never print or log secrets (repo and Actions logs are public).
- Use `src/hubspot.py`'s `HubSpot.request()` for every call (it throttles ~8 req/s and retries 429/5xx). Read with list/batch endpoints, not search.
- "Today" = `config.AS_OF` (2026-11-30). Stale = open deal with `rl_last_activity_date` more than 30 days before AS_OF; past-due = open deal with `closedate` before AS_OF.
- Auto-fix principle: only predictable formatting or additive links; money, ownership and identity go to a person.
- Never merge without `Decision: MERGE` read from the task's last `Decision:` line.
- Safety brake: `--max-changes` default 500, or more than 40% of any object type → write nothing, Slack "safety brake", exit code 2.
- Task due date (`hs_timestamp`) = run date + 7 days; task association type ids: task→contact 204, task→deal 216, task→company 192.
- Task subject format: `[Hygiene] <issue> — <record> (<rep>)`.
- Slack via `SLACK_WEBHOOK_URL`; `--no-slack` and missing env var both skip posting without failing.
- Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- **Second run in the same week** → plans 0 auto-fixes and creates 0 new tasks (idempotency). Test in Task 6 (`test_plan_sync_is_idempotent`) and Task 8 (live re-run check).
- **Task deleted in HubSpot** (absent from batch read) → queue row becomes `rejected` with a timestamp, never an error, never re-raised. Test in Task 6.
- **Chained duplicates** (A~B and B~C, or a survivor already merged away) → merge only pairs whose both records still exist; the other becomes `no_longer_needed`. Test in Task 6.
- **Decision written loosely** (`merge`, `Decision:MERGE&nbsp;`, decision inside `<p>` tags, the instructions themselves containing "MERGE") → only the last `Decision:` line counts, case-insensitive, HTML stripped. Test in Task 6.
- **Missing or odd property values** (null amount, empty state, `closedate` with time, unmapped state like `Ontario`) → treated as missing/untouched, never a crash or a guessed fix. Tests in Tasks 2 and 4.

---

### Task 1: Prove merge behaviour (spike, no product code)

The design's reset story depends on what HubSpot does after a merge. Settle it first with throwaway records, not planted data.

**Files:**
- Create (scratch, not committed): a script in the session scratchpad
- Modify: `docs/superpowers/specs/2026-12-16-crm-hygiene-bot-design.md` (Decisions → "Reset story")

- [ ] **Step 1:** With the HubSpot client, create two contacts: `supabase_id` `spike_a` / `spike_b`, emails `spike.a@spike-test.example.com` / `spike.b@spike-test.example.com`. Create one task associated with `spike_a` (type 204) with `hs_timestamp` set, to confirm the token can write tasks.
- [ ] **Step 2:** `POST /crm/v3/objects/contacts/merge` with `primaryObjectId` = spike_a's id, `objectIdToMerge` = spike_b's id. Read the survivor: record its `supabase_id`, `email`, `hs_additional_emails`.
- [ ] **Step 3:** Batch-upsert `spike_b` again by `supabase_id` with its original email. Record whether it is re-created or rejected (status + message).
- [ ] **Step 4:** Clean up: archive the spike contacts and task (`DELETE /crm/v3/objects/{obj}/{id}`).
- [ ] **Step 5:** Write the observed behaviour into the design's "Reset story" decision. If re-creation fails, add to the plan's Task 8 a `--reset-merges` helper in `src/hygiene_bot.py` that, for each `merged` queue row, archives the survivor and lets `load_hubspot.py` re-create both. Commit: `docs: record HubSpot merge behaviour for hygiene bot`.

### Task 2: Test harness and normalization rules

**Files:**
- Modify: `requirements.txt` (add `pytest>=8.0`)
- Create: `tests/conftest.py` (puts `src/` on `sys.path`)
- Create: `src/hygiene/__init__.py`, `src/hygiene/rules.py`
- Test: `tests/test_rules.py`

**Interfaces:**
- Produces (in `hygiene.rules`):
  - `normalize_state(value: str | None) -> str | None` — 2-letter code if the value maps to exactly one state, the input unchanged if already a valid code, `None` if unmappable or empty.
  - `normalize_title(value: str | None) -> str | None` — fixed title, or `None` when no fix applies (mixed case and not an exact expansion).
  - `normalize_name(value: str | None) -> str | None` — fixed name, or `None` when no fix applies.
  - `email_domain(email: str | None) -> str | None`, `is_personal_domain(domain: str) -> bool`.
  - `canonical_email(email: str | None) -> str | None` — lowercased, trimmed, `+alias` stripped.
  - `canonical_first_name(name: str | None) -> str | None` — lowercased; nickname → formal (`bob`→`robert`, `bill`/`will`→`william`, `jim`→`james`, `mike`→`michael`, `liz`/`beth`→`elizabeth`, `kate`/`katie`→`katherine`, `tom`→`thomas`, `dan`→`daniel`, `chris`→`christopher`, `matt`→`matthew`, `jen`/`jenny`→`jennifer`, `rob`/`bobby`→`robert`, `dave`→`david`, `steve`→`steven`, `tony`→`anthony`, `joe`→`joseph`, `sam`→`samuel`, `nick`→`nicholas`, `alex`→`alexander`, `pat`→`patricia`, `sue`→`susan`, `meg`→`margaret`; extend from the nickname variant in `src/generate_data.py`).
- Maps mirror `n8n/code/normalize_and_score.js`: `STATES`, `TITLE_EXPANSIONS`, `ACRONYMS`, `SMALL_WORDS`, `PERSONAL_DOMAINS` (copy the values; add a comment naming the JS file as the twin).

- [ ] **Step 1: Write failing tests** in `tests/test_rules.py`:
  - `normalize_state`: `"texas"`→`"TX"`, `"Tx."`→`"TX"`, `"New York"`→`"NY"`, `"CA"`→`"CA"`, `"Ontario"`→`None`, `""`→`None`, `None`→`None`.
  - `normalize_title`: `"vp field ops"`→`"VP of Field Operations"`, `"OPERATIONS MANAGER"`→`"Operations Manager"`, `"hvac service lead"`→`"HVAC Service Lead"`, `"Director of IT"`→`None` (mixed case, leave alone), `"VP of Sales"`→`None`.
  - `normalize_name`: `"dana"`→`"Dana"`, `"WHITFIELD "`→`"Whitfield"`, `"o'connell"`→`"O'Connell"`, `"MCDONALD"`→`"McDonald"`, `"de la Cruz"`→`None`, `"Dana"`→`None`.
  - `canonical_email`: `" Dana.W+webinar@Clearwater.example.com "`→`"dana.w@clearwater.example.com"`.
  - `canonical_first_name`: `"Bob"`→`"robert"`, `"Robert"`→`"robert"`.
  - `is_personal_domain("mailbox.example.com")` is True; `("clearwaterhvac.example.com")` False.
- [ ] **Step 2:** `.venv/bin/pip install -r requirements.txt && .venv/bin/python -m pytest tests/test_rules.py -q` → FAIL (module missing).
- [ ] **Step 3:** Implement `src/hygiene/rules.py` with the signatures above.
- [ ] **Step 4:** Run the same command → all pass.
- [ ] **Step 5:** Commit `Add hygiene normalization rules mirroring Week 2 intake`.

### Task 3: HubSpot client additions, migration and snapshot loader

**Files:**
- Modify: `src/hubspot.py` (new methods)
- Create: `supabase/migrations/0003_hygiene.sql`
- Modify: `src/load_supabase.py` (`--reset` also drops the three hygiene tables)
- Create: `src/hygiene/snapshot.py`
- Test: `tests/test_snapshot.py`

**Interfaces:**
- Produces (in `HubSpot`):
  - `list_all(obj: str, props: list[str], associations: list[str] = ()) -> list[dict]` — pages `GET /crm/v3/objects/{obj}` (limit 100, `after`), returns raw results.
  - `batch_update(obj: str, updates: list[tuple[str, dict]]) -> int` — by HubSpot id, chunks of 100.
  - `create_tasks(tasks: list[dict]) -> list[str]` — `POST /crm/v3/objects/tasks/batch/create`, returns ids in input order.
  - `read_tasks(ids: list[str]) -> dict[str, dict]` — batch read `hs_task_status`, `hs_task_body`, `hs_task_subject`; ids HubSpot didn't return are absent.
  - `merge_contacts(primary_id: str, merge_id: str) -> str` — returns the surviving id.
  - `associate(...)` already exists; reuse for contact→company links.
- Produces (migration): tables
  - `hygiene_runs(id bigserial pk, started_at, finished_at, dry_run bool, braked bool, counts jsonb, quality_score numeric, pipeline_at_risk numeric, pipeline_open numeric)`
  - `hygiene_changes(id bigserial pk, run_id fk, object text, record_sid text, hs_id text, property text, before text, after text, category text, changed_at timestamptz default now())`
  - `hygiene_queue(id bigserial pk, record_sid text, issue_type text, object text, hs_record_id text, task_id text, status text check in ('open','merged','kept','resolved','rejected','no_longer_needed'), detail jsonb, opened_run fk, closed_at timestamptz, unique(record_sid, issue_type))`; for duplicates `record_sid` = `"<survivor_sid>|<loser_sid>"`, `issue_type` = `duplicate`. RLS enabled like 0002.
- Produces (in `hygiene.snapshot`): dataclasses and loader
  - `Contact(hs_id, sid, email, first, last, title, state, website, company, lead_source, company_ids: frozenset[str])`
  - `Company(hs_id, sid, name, domain, state, lifecycle)`
  - `Deal(hs_id, sid, name, amount: float | None, stage, is_open: bool, is_lost: bool, close_date: date | None, loss_reason, last_activity: date | None)`
  - `Snapshot(contacts: list[Contact], companies: list[Company], deals: list[Deal], deal_rep: dict[str, str], account_owner: dict[str, str | None], account_industry: dict[str, str | None], account_status: dict[str, str])`
  - `parse_contact(raw: dict) -> Contact`, `parse_company(raw) -> Company`, `parse_deal(raw, closed_won: set[str], closed_lost: set[str]) -> Deal` (pure, tested)
  - `load_snapshot(hs: HubSpot, conn) -> Snapshot` — HubSpot via `list_all`; reps/owners/industry/status from Supabase (`opportunities.owner_id` → `team_members.full_name`, `accounts`). Closed stage ids come from `hs.pipeline("deals")`, mapping as `load_hubspot.py` does.

- [ ] **Step 1: Failing tests** in `tests/test_snapshot.py` for the pure parsers: a raw deal with `amount: None`, `closedate: "2026-10-31T00:00:00Z"`, stage in closed_lost → `amount is None`, `close_date == date(2026,10,31)`, `is_open is False`, `is_lost is True`; a raw contact with associations `{"companies": {"results": [{"id": "9"}]}}` → `company_ids == {"9"}`; missing properties → `None`, not KeyError.
- [ ] **Step 2:** Run `python -m pytest tests/test_snapshot.py -q` → FAIL.
- [ ] **Step 3:** Implement parsers, `load_snapshot`, the client methods and the migration. Apply with `.venv/bin/python src/load_supabase.py` (it applies all migrations; this reloads seed data and is expected).
- [ ] **Step 4:** Tests pass; then a live smoke check: `python -c` loading the snapshot prints counts — expect 561 companies, 500 deals, ~690 contacts.
- [ ] **Step 5:** Commit `Add HubSpot list/update/task/merge client methods, hygiene tables and snapshot loader`.

### Task 4: Checks — auto-fixes, review issues, digest-only gaps

**Files:**
- Create: `src/hygiene/checks.py`
- Test: `tests/test_checks.py` (build small `Snapshot` fixtures inline)

**Interfaces:**
- Consumes: `hygiene.rules.*`, `hygiene.snapshot.*`.
- Produces:
  - `Fix(obj: str, hs_id: str, sid: str, prop: str, before: str | None, after: str, category: str)` — categories `state`, `title`, `name`, `account_link`; for links `prop="association:company"`, `after` = company HubSpot id.
  - `Issue(record_sid: str, issue_type: str, obj: str, hs_id: str, label: str, rep: str | None, detail: dict)` — issue types `loss_reason`, `no_amount`, `stale`, `past_due` (deals), `no_owner` (companies). `label` is the record's display name.
  - `plan_fixes(s: Snapshot) -> list[Fix]`
  - `find_issues(s: Snapshot) -> list[Issue]`
  - `find_gaps(s: Snapshot) -> dict[str, list[str]]` — keys `contact_email`, `contact_lead_source`, `contact_title`, `company_industry`; values = record sids.
  - `unfixable(s: Snapshot) -> dict[str, list[str]]` — values that look wrong but have no safe fix (e.g. unmappable state), counted as "found, needs a human".

- [ ] **Step 1: Failing tests:**
  - `plan_fixes` on a contact with state `"texas"`, title `"vp field ops"`, first name `"dana"` → three `Fix`es with the expected `after` values; a contact already clean → none.
  - Account link: contact with `website="acme.example.com"`, no company ids, one company with that domain → one `account_link` fix; two companies with that domain → none; email at a personal domain and no website → none.
  - `find_issues`: open deal last activity 2026-10-01 and close date 2026-11-01 → issues `stale` and `past_due` for the same `record_sid`; closed-lost with no reason → `loss_reason`; closed-won with no reason → none; open deal `amount None` → `no_amount`; active customer account with `account_owner[sid] is None` → `no_owner`; prospect with no owner → none.
  - `unfixable` includes a contact with state `"Ontario"`.
- [ ] **Step 2:** `python -m pytest tests/test_checks.py -q` → FAIL.
- [ ] **Step 3:** Implement. Customer = `account_status[sid] in {"active", "churned"}` for `no_owner`; account-link matches any company with that domain (per answer key: "`company_domain` matches an account").
- [ ] **Step 4:** Tests pass.
- [ ] **Step 5:** Commit `Add hygiene checks: safe fixes, review issues, data gaps`.

### Task 5: Duplicate matching

**Files:**
- Modify: `src/hygiene/checks.py`
- Test: `tests/test_duplicates.py`

**Interfaces:**
- Produces: `DupPair(survivor: Contact, loser: Contact, reason: str)` and `find_duplicates(contacts: list[Contact]) -> list[DupPair]` — reason `email` or `name_company`; survivor = has a non-personal email, else lower `sid`; each unordered pair once.

- [ ] **Step 1: Failing tests:**
  - `+alias`: `pat.moore+pricing@west.example.com` vs `pat.moore@west.example.com` → one pair, reason `email`, survivor the lower sid.
  - Nickname: Bob Smith `bob.s@acme.example.com` (con_00300) vs Robert Smith `rsmith@acme.example.com` (con_00011) → pair `name_company`, survivor con_00011.
  - Personal email: Robert Smith at `mailbox.example.com` with `company="Acme HVAC"` vs Robert Smith `rsmith@acme.example.com` with `company="Acme HVAC"` → survivor is the corporate-email record even if its sid is higher.
  - Trap: David Smith at `acme.example.com` vs David Smith at `zenith.example.com` → no pair.
  - Same person three times → three contacts yield pairs that all share one survivor (no pair whose survivor is another pair's loser).
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement with dictionaries keyed by `canonical_email` and by `(canonical_first_name, last.lower().strip(), company_key)` where `company_key` = non-personal email domain, else `website`, else lowercased company name.
- [ ] **Step 4:** Tests pass.
- [ ] **Step 5:** Commit `Add duplicate contact matching with survivor rule`.

### Task 6: Review queue — decisions, tasks, sync planning

**Files:**
- Create: `src/hygiene/queue.py`
- Test: `tests/test_queue.py`

**Interfaces:**
- Consumes: `Issue`, `DupPair`.
- Produces:
  - `parse_decision(body_html: str | None) -> str | None` — strip tags and entities, find the **last** line starting `Decision:`; return `"MERGE"`/`"KEEP"` (case-insensitive) or `None`.
  - `deal_task(record_sid: str, issues: list[Issue], due: date) -> dict` — one task per deal listing all issues; `company_task(issue, due)`, `duplicate_task(pair: DupPair, due: date) -> dict` (body ends with the line `Decision: ____` and explains MERGE / KEEP). Each returns a HubSpot create payload with `hs_task_subject`, `hs_task_body`, `hs_timestamp`, `hs_task_status="NOT_STARTED"`, and `associations`.
  - `QueueRow(record_sid, issue_type, task_id, status)`; `TaskState(status: str, decision: str | None)`.
  - `plan_sync(rows: list[QueueRow], tasks: dict[str, TaskState], issues: list[Issue], pairs: list[DupPair], existing_sids: set[str]) -> SyncPlan`
  - `SyncPlan(create: list[Issue | DupPair], merge: list[QueueRow], status_changes: list[tuple[QueueRow, str]], needs_decision: int, reopened: int)`

Deal-level queue keys: one row per (deal sid, issue type) so issue sets can change without duplicate tasks; deal issues raised in the same run share one task id.

- [ ] **Step 1: Failing tests:**
  - `parse_decision`: body whose instructions mention "MERGE" and end `Decision: ____` → `None`; `...<p>Decision: merge&nbsp;</p>` → `"MERGE"`; `Decision:KEEP` → `"KEEP"`; `None` → `None`.
  - `test_plan_sync_is_idempotent`: an issue whose key already has an `open` row → not in `create`.
  - Completed task with no decision → not merged, counted in `needs_decision`.
  - Duplicate row whose task says MERGE and both sids exist → in `merge`; one sid missing (already merged elsewhere) → status `no_longer_needed`.
  - Task id absent from `tasks` (deleted) → status `rejected`; a `rejected` key never appears in `create` again.
  - Open row whose issue no longer appears → `no_longer_needed`; `resolved` row whose issue is back → `reopened` count 1 and not re-created.
  - `duplicate_task` payload: `hs_timestamp` = due date, association type ids 204 for both contacts, body ends with `Decision: ____`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Tests pass.
- [ ] **Step 5:** Commit `Add review queue: decision parsing, task payloads, sync planning`.

### Task 7: Digest — pipeline at risk and Slack text

**Files:**
- Create: `src/hygiene/digest.py`
- Test: `tests/test_digest.py`

**Interfaces:**
- Produces:
  - `pipeline_at_risk(deals: list[Deal], issues: list[Issue], deal_rep: dict[str, str]) -> dict` → `{"at_risk": float, "open_total": float, "share": float, "no_amount": int, "by_rep": list[tuple[str, float]]}`; a deal counts once if it has `stale` and/or `past_due`; deals with no amount are only counted in `no_amount`.
  - `quality_score(s: Snapshot, fixes_remaining: int, issues: list[Issue], gaps: dict) -> float` — share of records with no open finding.
  - `render_digest(run: dict) -> str` — the exact line order of the spec's digest example: dollars line, rep line, review queue line, merges, auto-fixed, data quality (with change vs previous run when known), still missing.

- [ ] **Step 1: Failing tests:** deal A $100k stale + past_due, deal B $50k past_due, deal C open no amount, deal D $200k clean → `at_risk == 150000`, `open_total == 350000`, `no_amount == 1`, rep totals summed per rep; `render_digest` output's first line starts `🧹 CRM hygiene` and the second line starts with `$150k of $350k open pipeline (43%)`.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Pass.
- [ ] **Step 5:** Commit `Add hygiene digest: pipeline at risk and Slack text`.

### Task 8: Bot orchestration, safety brake, audit, first live run

**Files:**
- Create: `src/hygiene_bot.py`
- Test: `tests/test_bot.py` (brake only)

**Interfaces:**
- Consumes: everything above.
- Produces: CLI `python src/hygiene_bot.py [--dry-run] [--no-slack] [--max-changes N]`; `check_brake(fixes: list[Fix], s: Snapshot, max_changes: int) -> str | None` (reason string when braked).

Run order: open `hygiene_runs` row → load snapshot → read open queue tasks → plan sync → execute merges (write `hygiene_changes` rows, category `merge`) → reload contacts if any merged → plan fixes → brake → apply fixes (batch_update by object; associations via `associate`) with a `hygiene_changes` row each → create tasks and queue rows → apply status changes → compute digest → post Slack → close run row. `--dry-run` prints the plan and digest, writes nothing anywhere (no run row either).

- [ ] **Step 1: Failing test:** `check_brake` returns a reason for 501 fixes with `max_changes=500`, and for 300 state fixes on a snapshot of 600 contacts (> 40%); `None` for 200 fixes on 690 contacts.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement `check_brake` and the CLI. **Step 4:** Unit test passes.
- [ ] **Step 5: Live dry run:** `.venv/bin/python src/hygiene_bot.py --dry-run --no-slack` → prints planned fixes by category (expect states/titles/names in the low hundreds, ~10 account links), ~49 duplicate pairs, deal/company issues, and the digest; nothing written (check `select count(*) from hygiene_runs` is 0).
- [ ] **Step 6: Live run:** `.venv/bin/python src/hygiene_bot.py` → Slack digest posted; HubSpot shows `[Hygiene]` tasks. Run it again immediately → 0 fixes planned, 0 tasks created.
- [ ] **Step 7:** Commit `Add hygiene bot CLI with safety brake and audit log`.

### Task 9: Scorecard validator

**Files:**
- Create: `src/validate_hygiene.py`

**Interfaces:**
- Consumes: `ANSWER_KEY.md` ("Planted mess" duplicate table and "Record IDs for each other problem"), `data/hubspot_subset.csv` plus routed contacts (Supabase contacts with `routed_at` not null) for "in HubSpot", Supabase hygiene tables, a fresh snapshot.
- Produces: printed scorecard (style of `validate_routing.py`: sections, `[PASS]/[FAIL]`, final `N/M checks passed`, exit 1 on failure).

A planted value that `unfixable()` reported counts as found ("needs a human"). Checks: per category recall (+ precision for duplicates and account links) using the success bar in the spec (≥95% recall auto-fix categories; duplicates ≥90% recall, ≥95% precision); duplicates scored from `hygiene_queue`; traps = same full name at different companies among HubSpot contacts → never paired; every `hygiene_changes` auto-fix is visible in a fresh snapshot; `hygiene_queue` has no two rows with the same key; no `merged` row without a task whose decision parses to MERGE; before/after open findings and quality score from first vs latest `hygiene_runs`; prints a "Missed and why" list (sid + category + the value that defeated the rule).

- [ ] **Step 1:** Implement and run `.venv/bin/python src/validate_hygiene.py`.
- [ ] **Step 2:** For each FAIL, fix the rule in `src/hygiene/` with a new unit test reproducing the miss, rerun the bot, rerun the validator, until the success bar passes or the miss is genuinely ambiguous (documented in "Missed and why").
- [ ] **Step 3: Merge path end to end:** in HubSpot, write `Decision: MERGE` on 2 duplicate tasks and `Decision: KEEP` on 1, mark them complete, delete 1 other task; run the bot; rerun the validator → 2 `merged`, 1 `kept`, 1 `rejected`, scorecard passes.
- [ ] **Step 4:** Commit `Add hygiene scorecard validator`.

### Task 10: Weekly GitHub Actions run

**Files:**
- Create: `.github/workflows/hygiene.yml`

- [ ] **Step 1:** Workflow: `on: schedule: cron "0 8 * * 1"` and `workflow_dispatch`; ubuntu, Python 3.12, `pip install -r requirements.txt`, `python src/hygiene_bot.py`, env from secrets `HUBSPOT_TOKEN`, `SUPABASE_DB_URL`, `SLACK_WEBHOOK_URL`. No step echoes env.
- [ ] **Step 2:** Commit and push. The user adds the three repository secrets (GitHub → Settings → Secrets and variables → Actions); walk them through it.
- [ ] **Step 3:** Trigger once: `gh workflow run hygiene.yml` then `gh run watch` → succeeds; log contains no secret values (`gh run view --log | grep -c "pat-\|hooks.slack.com\|postgres"` → 0).

### Task 11: README Week 3 and finish

**Files:**
- Modify: `README.md` (intro bullet, new "Week 3: CRM hygiene bot" section, roadmap ✅, repo layout)
- Create: `docs/hygiene_task.png`, `docs/hygiene_digest.png` (screenshots from the user)

- [ ] **Step 1:** Section content per the spec's README decision: headline + three numbers (pipeline $ flagged and share, data quality before → after, duplicate recall/precision with 0 unapproved merges), the principle, rule table with "Why it matters" and data source, review-queue lifecycle in 4 lines, "How the stack fits" (Week 2 → 3 → 4), scorecard output, "Missed and why", note that HubSpot's unique-email rule left 49 of 100 pairs, production notes (real date, reps as HubSpot users, `#revops`), run commands. Numbers come from the latest validator and digest output only.
- [ ] **Step 2:** Ask the user for screenshots of one `[Hygiene]` duplicate task and the Slack digest; crop into `docs/`.
- [ ] **Step 3:** Run all tests and validators: `python -m pytest -q`, `python src/validate_hygiene.py`, `python src/validate.py`, `python src/validate_routing.py` → all pass (Week 1's HubSpot contact count check may need to allow merged-away contacts: adjust it to count merged rows if it fails, with a test-style note in the commit).
- [ ] **Step 4:** Secret scan of staged files (no `pat-`, Slack hook paths or postgres passwords), commit `Add Week 3 README section`, push.
