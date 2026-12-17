// n8n Code node: "Normalize & score lead"  (mode: Run Once for Each Item)
// Input: a web-form lead (webhook body) or an existing unrouted contact (backlog sweep).
// Output: { lead } with cleaned fields, match keys and a 0-100 lead score.

const STATES = {
  alabama: 'AL', alaska: 'AK', arizona: 'AZ', arkansas: 'AR', california: 'CA', colorado: 'CO',
  connecticut: 'CT', delaware: 'DE', 'district of columbia': 'DC', florida: 'FL', georgia: 'GA',
  hawaii: 'HI', idaho: 'ID', illinois: 'IL', indiana: 'IN', iowa: 'IA', kansas: 'KS', kentucky: 'KY',
  louisiana: 'LA', maine: 'ME', maryland: 'MD', massachusetts: 'MA', michigan: 'MI', minnesota: 'MN',
  mississippi: 'MS', missouri: 'MO', montana: 'MT', nebraska: 'NE', nevada: 'NV', 'new hampshire': 'NH',
  'new jersey': 'NJ', 'new mexico': 'NM', 'new york': 'NY', 'north carolina': 'NC', 'north dakota': 'ND',
  ohio: 'OH', oklahoma: 'OK', oregon: 'OR', pennsylvania: 'PA', 'rhode island': 'RI', 'south carolina': 'SC',
  'south dakota': 'SD', tennessee: 'TN', texas: 'TX', utah: 'UT', vermont: 'VT', virginia: 'VA',
  washington: 'WA', 'west virginia': 'WV', wisconsin: 'WI', wyoming: 'WY',
};
const TITLE_EXPANSIONS = {
  'vp field ops': 'VP of Field Operations', 'dir. field ops': 'Director of Field Operations',
  'coo': 'Chief Operating Officer', 'cfo': 'Chief Financial Officer', 'ceo': 'Chief Executive Officer',
  'ops mgr': 'Operations Manager', 'svc manager': 'Service Manager', 'gm': 'General Manager',
};
const ACRONYMS = new Set(['VP', 'IT', 'HVAC', 'CEO', 'COO', 'CFO', 'CTO', 'SVP', 'EVP', 'GM']);
const SMALL_WORDS = new Set(['of', 'and', 'the', 'for', '&']);
const SOURCES = { 'inbound web': 'Inbound Web', inbound: 'Inbound Web', web: 'Inbound Web', outbound: 'Outbound',
                  partner: 'Partner', referral: 'Partner', event: 'Event', 'trade show': 'Event', paid: 'Paid' };
const PERSONAL_DOMAINS = new Set(['gmail.com', 'yahoo.com', 'outlook.com', 'hotmail.com', 'icloud.com', 'aol.com',
                                  'mailbox.example.com', 'inboxly.example.com', 'webpost.example.com']);

const clean = (v) => (v === undefined || v === null || String(v).trim() === '' ? null : String(v).trim().replace(/\s+/g, ' '));
const isOneCase = (s) => s === s.toLowerCase() || s === s.toUpperCase();
const capWord = (w) => w.split(/([-'])/).map((p) => (/[-']/.test(p) ? p : p.charAt(0).toUpperCase() + p.slice(1).toLowerCase())).join('');

function properName(s) {
  if (!s) return s;
  return isOneCase(s) ? s.split(' ').map(capWord).join(' ') : s;
}
function properTitle(s) {
  if (!s) return s;
  const expanded = TITLE_EXPANSIONS[s.toLowerCase()];
  if (expanded) return expanded;
  if (!isOneCase(s)) return s;
  return s.split(' ').map((w, i) => {
    const up = w.toUpperCase().replace(/\.$/, '');
    if (ACRONYMS.has(up)) return up;
    if (i > 0 && SMALL_WORDS.has(w.toLowerCase())) return w.toLowerCase();
    return capWord(w);
  }).join(' ');
}
function stateCode(s) {
  if (!s) return s;
  const t = s.replace(/\./g, '').trim();
  if (/^[a-z]{2}$/i.test(t)) return t.toUpperCase();
  return STATES[t.toLowerCase()] || s;
}

// ---- 1. Read the incoming record -------------------------------------------
const isBacklog = Boolean($json.contact);
const src = isBacklog ? $json.contact : ($json.body || $json);
const raw = {
  first_name: clean(src.first_name ?? src.firstname),
  last_name: clean(src.last_name ?? src.lastname),
  email: clean(src.email),
  title: clean(src.title ?? src.jobtitle),
  company_name: clean(src.company_name ?? src.company),
  company_domain: clean(src.company_domain ?? src.website),
  company_employees: clean(src.company_employees ?? src.employees),
  state: clean(src.state),
  lead_source: clean(src.lead_source ?? src.source),
};

// ---- 2. Normalize ------------------------------------------------------------
const norm = {
  first_name: properName(raw.first_name),
  last_name: properName(raw.last_name),
  email: raw.email ? raw.email.toLowerCase() : null,
  title: properTitle(raw.title),
  company_name: raw.company_name,
  company_domain: raw.company_domain ? raw.company_domain.toLowerCase().replace(/^https?:\/\//, '').replace(/^www\./, '').replace(/\/.*$/, '') : null,
  company_employees: raw.company_employees && /^\d+$/.test(raw.company_employees.replace(/,/g, '')) ? Number(raw.company_employees.replace(/,/g, '')) : null,
  state: stateCode(raw.state),
  lead_source: raw.lead_source ? (SOURCES[raw.lead_source.toLowerCase()] || null) : null,
};
const emailValid = norm.email ? /^[^@\s]+@[^@\s]+\.[a-z]{2,}$/.test(norm.email) : false;
if (!emailValid) norm.email = null;
const emailDomain = norm.email ? norm.email.split('@')[1] : null;
if (!norm.company_domain && emailDomain && !PERSONAL_DOMAINS.has(emailDomain)) norm.company_domain = emailDomain;

const cleaned_fields = Object.keys(norm)
  .filter((k) => raw[k] !== null && String(norm[k] ?? '') !== String(raw[k]))
  .map((k) => ({ field: k, from: raw[k], to: norm[k] }));

// ---- 3. Score: seniority + source + ICP size + completeness = 0..100 ---------
const t = (norm.title || '').toLowerCase();
const seniority = !t ? 0
  : /\b(chief|ceo|coo|cfo|cto|owner|president|founder)\b/.test(t) ? 35
  : /\bvp\b|vice president/.test(t) ? 32
  : /director|head of/.test(t) ? 28
  : /manager|supervisor|lead\b/.test(t) ? 18 : 8;
const source = { Partner: 25, 'Inbound Web': 20, Event: 15, Paid: 10, Outbound: 8 }[norm.lead_source] ?? 5;
const n = norm.company_employees;
const size = n === null ? 5 : n >= 50 && n <= 10000 ? 25 : n >= 15 ? 15 : 5;
const completeness = (norm.email ? 5 : 0) + (norm.first_name && norm.last_name ? 4 : 0) + (norm.title ? 3 : 0) + (norm.company_name ? 3 : 0);
const score = seniority + source + size + completeness;
const grade = score >= 75 ? 'Hot' : score >= 50 ? 'Warm' : 'Cold';

// ---- 4. Output ---------------------------------------------------------------
// New leads are stored cleaned. Existing contacts keep their stored values: fixing
// historical records is the Week 3 hygiene bot's job, routing only reads them.
const store = isBacklog
  ? { first_name: src.first_name, last_name: src.last_name, email: src.email, title: src.title,
      company_name: src.company_name, company_domain: src.company_domain,
      company_employees: src.company_employees, state: src.state, lead_source: src.lead_source }
  : { ...norm, company_domain: norm.company_domain };

return {
  json: {
    lead: {
      contact_id: isBacklog ? src.id : null,
      trigger_source: isBacklog ? 'backlog_sweep' : 'webhook',
      received_at: new Date().toISOString(),
      lifecycle_stage: isBacklog ? src.lifecycle_stage : null,
      store,
      norm,
      email_norm: norm.email ? norm.email.replace(/\+[^@]*@/, '@') : null,
      first_norm: norm.first_name ? norm.first_name.toLowerCase() : null,
      last_norm: norm.last_name ? norm.last_name.toLowerCase() : null,
      domain: norm.company_domain,
      score, grade,
      score_breakdown: { seniority, source, size, completeness },
      cleaned_fields: isBacklog ? [] : cleaned_fields,
      payload: isBacklog ? null : src,
    },
  },
};
