# Loom talk track (about 2 minutes)

Say at the start that the data is synthetic. Aim for a conversation, not a reading.

### 0:00 Problem (show the top of MEMO.md)
"Hi, I'm John. This is a retention analysis for Routelark, a fictional software company I built with synthetic data. The question I wanted to answer is one a VP of Customer Success would ask: where are we losing revenue, and what should my team do about it this week?"

### 0:20 Finding (show nrr_by_segment.png)
"The obvious answer is small business. They have the worst net retention, 88 percent. But look at the dollars on the right. Mid-Market and Enterprise were 88 percent of what we lost. And it's narrower than that: three customers were 54 percent of the 1.78 million that left."

### 0:45 Recommendation (show the account table in the memo)
"So I wouldn't move CSMs to small business. I'd start every renewal over 250 thousand dollars 120 days out, with a check on who the sponsor is. Why 120? Our health score gave about 46 days of warning. That's not much time to win over a new sponsor.

Take Summit. 327 thousand dollars, health score of 95, renews December 9th. It looks perfect. But on a call, their champion said they're leaving, and nobody knows who owns the product next. A usage score can't see that."

### 1:20 One query (show exec/q07_concentration.sql, then its output)
"Here's the query behind the headline. It ranks every customer we lost by ARR and keeps a running share of the total. By the third row we're at 54 percent. The last column asks: if we'd kept these, what would gross retention be? It goes from 91.8 to 96.2.

Every quarter also reconciles. Starting ARR plus the movements equals ending ARR, and I check that against a separate rebuild from the raw tables."

### 1:45 Limits and close (show the memo caveats)
"What I can't tell you is why those three left. There's no conversation on file for any of them, and I'd rather say that than guess. First thing I'd do in the real job is call them. Thanks for watching."
