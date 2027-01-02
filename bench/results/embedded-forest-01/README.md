# How much of the two-second tail is still left to emit?

We independently counted all 240 original WDBench multi-pattern queries
routed through the star path in the [deferred scan panel](../embedded-band-full-01/).
This is a selected subset of 2,658 queries on one 1,253,567,798-triple HDT.

Across [four paired panels](report.txt) all 1,360 successful observations
matched the independent counts. Every timeout reported at most the expected
number of bindings. The 1,920 observations include repeated queries.
Cardinality agreement alone cannot detect wrong bindings of the same size.

## Original SELECT * requests

The [integrated first-use reader](../embedded-optional-leaf-01/integrated/)
finished 172 requests. Among its 68 timeouts the median delivered fraction
was 14.62%. Five reached half and none reached 70%. The closest were
512 and 513 at 68.57% and 65.57%. These are proportions of output rows,
not progress estimates for the remaining work.

At eight bytes per bound variable a dense ID array would exceed 16 MiB in
all 68 cases, 1 GiB in 14 and 1 TiB in three. This describes total payload
under one representation. Streaming can reuse memory. Neither a time lower
bound nor an RSS estimate follows from these sizes.

## Separate grouped experiment

For the 57 timeouts with a variable common to every triple, retain the
entire WHERE clause and request that variable and COUNT(*) per group.
These are different queries. The other eleven had no common variable.
The existing embedded Rust reader returned 29 complete grouped results
and timed out on 28. The complete results matched the independent number
of groups and sum of counts. We did not independently verify each group's
key and count. All failures and partial group counts are in [the log](groups.err).

Query 155 joins two occurrences of the same relation on the object.
An object with degree d contributes d squared assignments, including
the diagonal. The original result has 3,798,059,560,441 rows. Its derived
query produced 16,096 groups in 12.407 ms. The measured path hashes native
ID/count pairs and omits lexical decoding. The original request still
timed out. This is useful when the caller actually wants aggregated data.

One local macOS arm64 pass took 82.704 request seconds including failures,
88.26 seconds for the process, with peak RSS 241,188,864 bytes. The IDs
mode uses a 1 MiB request budget and a two-second interrupt. Its largest
tracked request peak was 23,152 bytes. The reader cache is separate.
The original panel used 16 MiB. Caches were uncontrolled. No HTTP, cold
start comparison, engine change or change to default behavior is implied.

## Independent computation

[prepare.py](prepare.py) pins the input bytes and uses the existing strict
plain-BGP classifier. [forest.cpp](forest.cpp) reads the raw SPO data once
and builds sorted edges for requested predicates only. The subject-only
and object-only dictionaries occupy disjoint ranges above shared terms.
An absent constant uses zero, which cannot match an endpoint.

For a tree rooted at x, condition on x = i. Subtrees then have disjoint
variables. For each adjacent child, sum its subtree counts over matching
edges, then multiply those sums across arms. A fixed endpoint gives a
zero-or-one factor. The unit leaf assigns weight one. Induction on height
therefore counts each assignment once, even when distinct arms use the
same predicate or choose the same neighbor. Sum over root IDs and multiply
across independent components. The implementation uses checked 64-bit
arithmetic. For a common center, a bitmap records each nonempty root once.
The centers column is zero where this computation does not apply or the
answer is empty. Six forests have two components. The sole non-forest,
656, checks the reverse of each directed edge by binary search.

This is an offline oracle with in-memory predicate slices. Its memory
usage is independent of the engine's query budget. See [reproduction](reproduce.md)
and [per-request results](report.txt).

## Next embedded test

All 28 grouped timeouts have over a million distinct centers. Three
emitted at least 90% of their groups. Queries 513 and 512 reached
99.58% and 97.13%, respectively. They have the same 3,780,495 centers
but different multiplicities. Profile the common center scan separately
from per-group formatting and hashing. Keep an unchanged output consumer
in the timed comparison and retain the original binding panel as a
separate control. Do not infer a win from a near-deadline observation.
