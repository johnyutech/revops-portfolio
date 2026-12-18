# Labeling guide (Week 5 ground truth)

You are labeling 20 conversations **blind**. Label only what the transcript says, not what you think the
company "probably" meant. The page doesn't show the plan behind each conversation or the AI's answers; don't
open `data/conversations/spec.json` or the extraction results until you've downloaded `labels.json`.

Plan on about 4–6 minutes a conversation. Skim first, then label.

## Objections
A concern the **customer** raises about buying or keeping Routelark. Tick it even if the rep answers it well.

| Category | Tick it when the customer says… | Not this |
|---|---|---|
| Price | the seat price or total is too high or over what they budgeted | "we have no budget this year" (that's timing/budget) |
| Integration effort | connecting QuickBooks/NetSuite is too much work, too risky or too slow | a sync *bug* in an existing customer's account (that's product feedback: integrations) |
| Missing feature | Routelark doesn't do something they need | a nice-to-have mentioned in passing with no concern attached |
| Timing / no budget | wrong quarter, budget frozen, project pushed | complaints that Routelark costs too much |
| Change management | dispatchers or techs won't switch from today's way of working | |
| Security / compliance | security review, SSO, data concerns | |

## Competitors
- **Under evaluation now:** they're comparing it with Routelark for this decision.
- **Former or current tool only:** "we used Truvane two years ago", or "we're on X today and want off it". These are
  the hard cases. A tool they're replacing isn't a competitor in this deal.

## Sales calls
- **Where it ends:** likely win, open, or likely loss, judged from the call itself.
- **Main reason for a loss:** what the customer says is decisive. If price comes up once but the real blocker is
  the integration work, pick integration effort.
- **Decision maker named:** the customer says who signs off.

## Support / CSM: churn risk
Risk that the account **won't renew**. Judge the business risk, not the tone.
- **High:** they're evaluating a competitor, their champion is leaving with no replacement, usage has collapsed
  over an unresolved problem, or an executive is escalating.
- **Medium:** a real risk with mitigation in sight (for example, a budget review where they still like the product).
- **Low:** routine. **Angry but low** counts here: an outage that got fixed, after which they say they're staying.

## Product feedback
Tick every theme the customer raises as a request or complaint. *Offline sync* means the technician app losing or
delaying jobs, photos or signatures when there's no signal.

When you finish, click **Download labels.json** and move the file to `data/conversations/labels.json`.
