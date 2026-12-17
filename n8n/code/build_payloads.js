// n8n Code node: "Build HubSpot & Slack payloads"  (mode: Run Once for Each Item)
// Input: { lead } after it was saved to Supabase (has contact_id, log_id, owner_name).
// Output: { lead, hubspot_body, slack_body }. A null body means "skip that step".

const lead = $json.lead;
const s = lead.store;
const n = lead.norm;

// ---- HubSpot: upsert the contact keyed on supabase_id --------------------------
// Duplicates are not pushed (the original is already the CRM record) and rejected
// leads have nothing to push.
let hubspot_body = null;
if (!['duplicate', 'rejected'].includes(lead.route)) {
  const routing = {
    rl_assigned_rep: lead.owner_name || 'Marketing nurture',
    rl_lead_score: String(lead.score),
    rl_lead_grade: lead.grade,
    rl_routing_reason: lead.reason,
    lifecyclestage: lead.lifecycle_stage,
  };
  // A web lead that matched an existing contact only gets routing fields, so the
  // stored record isn't overwritten with the new form values.
  const base = lead.trigger_source === 'webhook' && lead.duplicate ? {} : {
    email: s.email ? String(s.email).trim() : undefined,
    firstname: s.first_name || undefined, lastname: s.last_name || undefined,
    jobtitle: s.title || undefined, company: s.company_name || undefined,
    website: s.company_domain || undefined, state: s.state || undefined,
    rl_lead_source: s.lead_source || undefined,
  };
  const properties = Object.fromEntries(Object.entries({ ...base, ...routing }).filter(([, v]) => v !== undefined && v !== null));
  hubspot_body = { inputs: [{ idProperty: 'supabase_id', id: lead.contact_id, properties: { ...properties, supabase_id: lead.contact_id } }] };
}

// ---- Slack: one message per web lead (backlog sweeps send a summary instead) ----
let slack_body = null;
if (lead.trigger_source === 'webhook' && lead.route !== 'nurture') {
  const gradeIcon = { Hot: ':fire:', Warm: ':sunny:', Cold: ':snowflake:' }[lead.grade];
  const headline = {
    existing_customer: `:office: *Lead at existing customer* → *${lead.owner_name}*${lead.csm_name ? ` (CSM ${lead.csm_name} copied)` : ''}`,
    existing_prospect: `:dart: *Lead at an open prospect* → *${lead.owner_name}*`,
    duplicate: `:repeat: *Returning contact* → *${lead.owner_name}* (existing owner)`,
    round_robin: `${gradeIcon} *${lead.grade} lead* → *${lead.owner_name}* · ${lead.segment}`,
    needs_enrichment: `:jigsaw: *Lead needs enrichment* → *${lead.owner_name}* · SMB pool`,
    rejected: ':warning: *Rejected lead*: no valid email or name. Logged for review.',
  }[lead.route];
  const who = [n.first_name, n.last_name].filter(Boolean).join(' ') || '(no name)';
  const company = n.company_name ? ` @ ${n.company_name}` : '';
  const size = n.company_employees ? `${n.company_employees.toLocaleString('en-US')} employees` : 'size unknown';
  const b = lead.score_breakdown;
  const seconds = ((Date.now() - new Date(lead.received_at).getTime()) / 1000).toFixed(1);
  const lines = [
    headline,
    `*${who}*${n.title ? `, ${n.title}` : ''}${company} (${size}${n.state ? `, ${n.state}` : ''})`,
    `Source: ${n.lead_source || 'unknown'} · Score *${lead.score}*/100 (seniority ${b.seniority} + source ${b.source} + size ${b.size} + completeness ${b.completeness})`,
    `_Why:_ ${lead.reason}`,
    `\`${lead.contact_id || 'not saved'}\` · routed in ${seconds}s${lead.cleaned_fields.length ? ` · cleaned ${lead.cleaned_fields.map((f) => f.field).join(', ')}` : ''}`,
  ];
  slack_body = { text: lines.join('\n') };
}

return { json: { lead, hubspot_body, slack_body } };
