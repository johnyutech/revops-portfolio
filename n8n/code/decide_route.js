// n8n Code node: "Decide route"  (mode: Run Once for Each Item)
// Input: { lead } enriched by "Look up account & duplicates" with lead.account and lead.duplicate.
// Applies the routing rules in priority order and says whether round-robin is needed.
//
//   1. rejected          no valid email and no full name: nothing to route
//   2. duplicate         same person already exists: a backlog copy always follows the original
//                        (its owner, even none); a web lead only if the original has an owner
//   3. existing_customer email domain matches a customer -> the account's AE (+ CSM is told)
//   4. existing_prospect email domain matches a prospect account -> that account's AE
//   5. nurture           Cold score (< 50): marketing nurture, no rep
//   6. needs_enrichment  company size unknown -> SMB round-robin, flagged for enrichment
//   7. round_robin       next AE in the lead's segment

const lead = { ...$json.lead };
const acc = lead.account;
const dup = lead.duplicate;
const segmentFor = (n) => (n === null || n === undefined ? null : n < 200 ? 'SMB' : n < 2000 ? 'Mid-Market' : 'Enterprise');

let route, reason;
lead.owner_id = null;
lead.csm_id = null;
lead.needs_rotation = false;
lead.segment = segmentFor(lead.norm.company_employees);

// A web-form lead that matches an existing contact updates that contact instead of creating a new one.
if (dup && lead.trigger_source === 'webhook') lead.contact_id = dup.id;
const dupNote = dup ? `Possible duplicate of ${dup.id} (${dup.match_type}). ` : '';

if (!lead.norm.email && !(lead.norm.first_name && lead.norm.last_name)) {
  route = 'rejected';
  reason = 'No valid email and no full name, so the lead cannot be contacted or matched.';
} else if (dup && (dup.owner_id || lead.trigger_source === 'backlog_sweep')) {
  // A web lead matching an unowned original falls through: the original record gets routed.
  route = 'duplicate';
  lead.owner_id = dup.owner_id || null;
  reason = dup.owner_id
    ? `Duplicate of ${dup.id} (${dup.match_type}); kept with its existing owner.`
    : `Duplicate of ${dup.id} (${dup.match_type}), which has no owner; left unassigned like the original and flagged for merge.`;
} else if (acc && acc.status !== 'prospect') {
  route = 'existing_customer';
  lead.segment = acc.segment;
  lead.csm_id = acc.status === 'active' ? acc.csm_id : null;
  if (acc.owner_id) {
    lead.owner_id = acc.owner_id;
    reason = `${dupNote}Works at ${acc.status} customer ${acc.name}; routed to the account owner.`;
  } else {
    lead.needs_rotation = true;
    reason = `${dupNote}Works at ${acc.status} customer ${acc.name}, which has no owner; round-robin in ${acc.segment}.`;
  }
} else if (acc) {
  route = 'existing_prospect';
  lead.segment = acc.segment;
  lead.owner_id = acc.owner_id;
  reason = `${dupNote}Works at ${acc.name}, an open prospect; routed to the AE already working it.`;
} else if (lead.grade === 'Cold') {
  route = 'nurture';
  reason = `${dupNote}Score ${lead.score} is below 50 (Cold): sent to marketing nurture, not to a rep.`;
} else if (!lead.segment) {
  route = 'needs_enrichment';
  lead.segment = 'SMB';
  lead.needs_rotation = true;
  reason = `${dupNote}Company size unknown: assigned in the SMB pool and flagged for enrichment.`;
} else {
  route = 'round_robin';
  lead.needs_rotation = true;
  reason = `${dupNote}${lead.grade} lead (score ${lead.score}), ${lead.norm.company_employees} employees: next AE in the ${lead.segment} rotation.`;
}

// Lifecycle: leads handed to a rep become MQLs; existing customers and further stages are left alone.
const handedToRep = Boolean(lead.owner_id) || lead.needs_rotation;
const stage = lead.lifecycle_stage;
if (!stage || stage === 'subscriber' || stage === 'lead') {
  lead.lifecycle_stage = handedToRep ? 'marketingqualifiedlead' : 'lead';
}

lead.route = route;
lead.reason = reason;
return { json: { lead } };
