"""Build the blind labeling page: the 20 sampled transcripts and a short form each, nothing else.

It never shows the plan, the planted facts or the AI's answers, so the labels are an independent human reading.
Answers autosave in the browser; "Download labels.json" saves them, then move the file to data/conversations/.

Usage:
    python src/label_tool.py      # writes labeling/index.html; open it in a browser
"""
from __future__ import annotations

import html
import json

from config import DATA_DIR, ROOT
from conversations.taxonomy import COMPETITORS, FEEDBACK_THEMES, LOSS_DRIVERS, OBJECTION_CATEGORIES

CONV_DIR = DATA_DIR / "conversations"
OUT = ROOT / "labeling" / "index.html"

LABELS = {
    "price": "Price", "integration_effort": "Integration effort (QuickBooks / NetSuite)",
    "missing_feature": "Missing feature", "timing_budget": "Timing / no budget", "security_compliance": "Security / compliance",
    "change_management": "Change management (staff won't switch)", "other": "Other",
    "competitor": "Went with a competitor", "no_decision": "No decision / status quo", "champion_left": "Champion left",
    "offline_sync": "Mobile app offline sync", "sms_eta_notifications": "Customer SMS ETA texts",
    "integrations": "QuickBooks / NetSuite sync problems", "time_off_calendar": "Technician time-off calendar",
    "reporting": "Reporting", "route_optimization": "Route optimization", "mobile_app_other": "Mobile app (other)",
    "billing": "Billing",
}

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Routelark — blind labeling (Week 5)</title>
<style>
:root { color-scheme: light dark; --bg:#fff; --fg:#1d2430; --muted:#5d6675; --line:#d9dee6; --card:#f6f8fb; --acc:#2557d6; }
@media (prefers-color-scheme: dark) { :root { --bg:#14171c; --fg:#e7eaf0; --muted:#9aa3b2; --line:#2c323b; --card:#1b1f26; --acc:#7aa2ff; } }
* { box-sizing: border-box; }
body { margin:0; font:15px/1.5 system-ui, -apple-system, sans-serif; background:var(--bg); color:var(--fg); }
header { position:sticky; top:0; z-index:2; background:var(--bg); border-bottom:1px solid var(--line); padding:10px 20px;
         display:flex; gap:12px; align-items:center; flex-wrap:wrap; }
header h1 { font-size:16px; margin:0 12px 0 0; }
nav { display:flex; gap:4px; flex-wrap:wrap; }
nav button { border:1px solid var(--line); background:var(--card); color:var(--fg); border-radius:6px; padding:3px 7px; font-size:12px; cursor:pointer; }
nav button.done { background:#1f8a4c; color:#fff; border-color:#1f8a4c; }
nav button.cur { outline:2px solid var(--acc); }
.actions { margin-left:auto; display:flex; gap:8px; align-items:center; }
.actions button { background:var(--acc); color:#fff; border:0; border-radius:6px; padding:6px 12px; cursor:pointer; font-weight:600; }
main { display:grid; grid-template-columns: minmax(0, 1.25fr) minmax(320px, 0.75fr); gap:20px; padding:16px 20px; }
@media (max-width: 900px) { main { grid-template-columns: 1fr; } }
.transcript { white-space:pre-wrap; background:var(--card); border:1px solid var(--line); border-radius:8px; padding:16px;
              font-size:14px; max-height:calc(100vh - 120px); overflow:auto; }
.meta { color:var(--muted); margin:0 0 8px; }
form { position:sticky; top:70px; align-self:start; }
fieldset { border:1px solid var(--line); border-radius:8px; margin:0 0 12px; padding:8px 12px 10px; }
legend { font-weight:600; padding:0 4px; }
label { display:block; margin:2px 0; }
.hint { color:var(--muted); font-size:13px; margin:2px 0 6px; }
textarea { width:100%; min-height:48px; background:var(--card); color:var(--fg); border:1px solid var(--line); border-radius:6px; }
.nextprev { display:flex; justify-content:space-between; }
.nextprev button { padding:6px 14px; border-radius:6px; border:1px solid var(--line); background:var(--card); color:var(--fg); cursor:pointer; }
.only-sales, .only-support { display:none; }
.sales .only-sales, .support .only-support { display:block; }
</style></head>
<body>
<header><h1>Blind labeling · <span id="count"></span></h1><nav id="nav"></nav>
<div class="actions"><span class="hint">Autosaves in this browser</span><button id="dl">Download labels.json</button></div></header>
<main><section><p class="meta" id="meta"></p><div class="transcript" id="text"></div></section>
<form id="form">
<fieldset><legend>Objections the customer raised</legend>
<p class="hint">Concerns about buying or keeping Routelark. Tick it even if it got resolved on the call.</p>__OBJ__</fieldset>
<fieldset><legend>Competitors</legend>
<p class="hint">Under evaluation now (not a past tool or the tool they use today):</p>__COMP__
<p class="hint">Named only as a former or current tool:</p>__COMP_OTHER__</fieldset>
<fieldset class="only-sales"><legend>Sales call</legend>
<label>Where it ends: <select name="deal_outlook"><option value="">—</option><option value="likely_win">likely win</option>
<option value="open">open</option><option value="likely_loss">likely loss</option></select></label>
<label>If a loss, the main reason: <select name="loss_driver"><option value="">—</option>__LOSS__</select></label>
<label><input type="checkbox" name="decision_maker_identified"> Decision maker named</label></fieldset>
<fieldset class="only-support"><legend>Support / CSM</legend>
<p class="hint">Risk the account won't renew. Judge the business risk, not the mood.</p>
<label><input type="radio" name="churn_risk" value="low"> low</label>
<label><input type="radio" name="churn_risk" value="medium"> medium</label>
<label><input type="radio" name="churn_risk" value="high"> high</label>
<label><input type="checkbox" name="expansion_signal"> Talks about adding seats, locations or technicians</label></fieldset>
<fieldset><legend>Product feedback themes</legend>__FB__</fieldset>
<fieldset><legend>Notes (optional)</legend><textarea name="notes"></textarea></fieldset>
<div class="nextprev"><button type="button" id="prev">← Previous</button><button type="button" id="next">Save & next →</button></div>
</form></main>
<script>
const CONVS = __DATA__;
const KEY = "routelark-week5-labels";
const store = JSON.parse(localStorage.getItem(KEY) || "{}");
let i = 0;
const form = document.getElementById("form");
function read() {
  const f = new FormData(form), c = CONVS[i];
  store[c.id] = { id: c.id, kind: c.kind,
    objections: f.getAll("objections"), competitors_evaluating: f.getAll("competitors_evaluating"),
    competitors_other: f.getAll("competitors_other"), deal_outlook: f.get("deal_outlook") || null,
    loss_driver: f.get("loss_driver") || null, decision_maker_identified: c.kind === "sales_call" ? f.has("decision_maker_identified") : null,
    churn_risk: f.get("churn_risk") || null, expansion_signal: f.has("expansion_signal"),
    product_feedback: f.getAll("product_feedback"), notes: f.get("notes") || "",
    labeled_at: new Date().toISOString() };
  localStorage.setItem(KEY, JSON.stringify(store));
}
function show(k) {
  i = k; const c = CONVS[i], v = store[c.id] || {};
  document.getElementById("meta").textContent = `${c.id} · ${c.label} · ${c.date}`;
  document.getElementById("text").textContent = c.text;
  document.getElementById("text").scrollTop = 0;
  form.className = c.kind === "sales_call" ? "sales" : "support";
  form.reset();
  for (const el of form.elements) {
    if (!el.name) continue;
    const val = v[el.name];
    if (el.type === "checkbox") el.checked = Array.isArray(val) ? val.includes(el.value) : !!val;
    else if (el.type === "radio") el.checked = val === el.value;
    else if (val != null) el.value = val;
  }
  render();
}
function render() {
  const nav = document.getElementById("nav"); nav.innerHTML = "";
  CONVS.forEach((c, k) => { const b = document.createElement("button"); b.type = "button";
    b.textContent = k + 1; b.title = c.id; b.className = (store[c.id] ? "done " : "") + (k === i ? "cur" : "");
    b.onclick = () => { read(); show(k); }; nav.appendChild(b); });
  document.getElementById("count").textContent = `${Object.keys(store).length}/${CONVS.length} labeled`;
}
document.getElementById("next").onclick = () => { read(); show(Math.min(i + 1, CONVS.length - 1)); };
document.getElementById("prev").onclick = () => { read(); show(Math.max(i - 1, 0)); };
form.addEventListener("change", () => { read(); render(); });
document.getElementById("dl").onclick = () => {
  read();
  const out = { labeler: "human, blind to the plan and to the AI's answers", created: new Date().toISOString(),
                labels: CONVS.map(c => store[c.id]).filter(Boolean) };
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(out, null, 1)], { type: "application/json" }));
  a.download = "labels.json"; a.click();
};
show(0);
</script></body></html>
"""


def _boxes(name: str, values: list[str], kind: str = "checkbox") -> str:
    return "".join(f'<label><input type="{kind}" name="{name}" value="{v}"> {html.escape(LABELS.get(v, v))}</label>'
                   for v in values)


def main() -> None:
    specs = json.loads((CONV_DIR / "spec.json").read_text())
    convs = []
    for s in (s for s in specs if s["label_sample"]):
        path = CONV_DIR / f"{s['id']}.txt"
        if not path.exists():
            raise SystemExit(f"{path.name} is not written yet")
        label = {"sales_call": f"{s['call_type']} call", "support_ticket": "support ticket thread",
                 "csm_call": "CSM check-in call"}[s["kind"]]
        convs.append({"id": s["id"], "kind": s["kind"], "label": label, "date": s["occurred_at"], "text": path.read_text()})
    page = (PAGE.replace("__OBJ__", _boxes("objections", OBJECTION_CATEGORIES))
                .replace("__COMP__", _boxes("competitors_evaluating", COMPETITORS + ["other"]))
                .replace("__COMP_OTHER__", _boxes("competitors_other", COMPETITORS + ["other"]))
                .replace("__LOSS__", "".join(f'<option value="{v}">{html.escape(LABELS.get(v, v))}</option>' for v in LOSS_DRIVERS))
                .replace("__FB__", _boxes("product_feedback", FEEDBACK_THEMES))
                .replace("__DATA__", json.dumps(convs).replace("</", "<\\/")))
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(page)
    print(f"Wrote {OUT.relative_to(ROOT)} with {len(convs)} conversations. Open it in a browser.")


if __name__ == "__main__":
    main()
