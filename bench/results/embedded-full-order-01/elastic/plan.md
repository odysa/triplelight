# Pre-output routing after observing the single-pattern failures

Exploratory follow-up on the same 280 queries, not a held-out test.
The two alternatives admit only open independent fully projected
single-predicate relations with exact edge counts. Let B count the
two-ID rows fitting in the remaining tracked operator budget at entry.
Window admits at most 2B output rows. Rescue admits only (B, 2B].
Otherwise decline before delivering a row. Do not reject queries by
estimated time. Ordinary fallback may refuse the result. The multiplier
is an exploratory policy, not a bound on latency or resident memory.
Leave default behavior unchanged. Use the same alternating three-way
schedule as the first pass, with a fresh off control. Preserve failures.
