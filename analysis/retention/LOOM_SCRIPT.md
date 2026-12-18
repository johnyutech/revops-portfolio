# Loom talk track (about 2 minutes)

Say at the start that the data is synthetic. Aim for a conversation, not a reading.

### 0:00 Problem (show the top of MEMO.md)
"Hi, I'm John. This is a retention analysis for Routelark, a fictional software company I built with synthetic data. The question I wanted to answer is one a VP of Customer Success would ask: where are we losing revenue, and what should my team do about it this week?"

### 0:20 Finding (show loss_by_size.png)
"We lost 1.78 million. Three customers were 54 percent of it, so my first headline was 'big accounts are the problem.' Then I checked how much of our revenue customers that size were to begin with. It was 60 percent. They actually leave a little less than their share. So the point changed: big accounts aren't where we fail most, they're where one save is worth the most."

### 0:45 Recommendation (show the account table in the memo)
"So this week I'd call the six large customers who renew by January 2nd. Five of them have no conversation on file. Neal and Wallace is 388 thousand dollars, renews in six days, and nobody has asked them anything.

Then there's Summit. 327 thousand dollars, health score of 95, renews December 9th. It looks perfect. But on a call, their champion said they're leaving, and nobody knows who owns the product next. A usage score can't see that."

### 1:20 One query (show 11_renewal_forecast.sql, then its output)
"This is the forecast. 7.69 million renews in the next 120 days, and I'd call 6.61 of it kept. Accounts with no known risk get the rate that similar accounts kept in five past windows. Accounts that told us about a problem get 75 percent, and that number is my judgment, so I say so. Red accounts get zero, because nearly every one like them left.

Every quarter also reconciles: starting ARR plus the movements equals ending ARR, checked against a separate rebuild from the raw tables."

### 1:45 Limits and close (show the memo caveats)
"What I can't tell you is why those three left. There's no conversation on file for any of them, and I'd rather say that than guess. First thing I'd do in the real job is call them. Thanks for watching."
