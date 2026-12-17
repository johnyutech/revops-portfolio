// n8n Code node: "Summarize sweep"  (mode: Run Once for All Items)
// Runs when the loop finishes. Backlog sweeps post one Slack summary instead of a
// message per lead; web-form runs stop here (their message was already sent).

const leads = $input.all().map((i) => i.json.lead).filter(Boolean);
if (!leads.length || leads[0].trigger_source !== 'backlog_sweep') return [];

const count = (key) => leads.reduce((acc, l) => ({ ...acc, [l[key] || 'none']: (acc[l[key] || 'none'] || 0) + 1 }), {});
const routes = count('route');
const owners = count('owner_name');
const label = {
  round_robin: 'round-robin', existing_customer: 'existing customer', existing_prospect: 'open prospect',
  duplicate: 'duplicate (follows the original record)', needs_enrichment: 'needs enrichment', nurture: 'nurture', rejected: 'rejected',
};
const routeLines = Object.entries(routes).sort((a, b) => b[1] - a[1]).map(([r, c]) => `• ${label[r] || r}: ${c}`);
const ownerLines = Object.entries(owners).filter(([o]) => o !== 'none').sort((a, b) => b[1] - a[1]).map(([o, c]) => `${o} ${c}`);

const text = [
  `:broom: *Backlog sweep routed ${leads.length} unassigned leads*`,
  ...routeLines,
  `*Assigned:* ${ownerLines.join(' · ')}`,
  `Not assigned to a rep (nurture, or copies of unowned records): ${owners.none || 0}. Full audit trail in \`lead_routing_log\`.`,
].join('\n');

return [{ json: { slack_body: { text }, total: leads.length, routes } }];
