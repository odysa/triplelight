# Can one compressed word replace repeated row lookups?

For an ordered driver with a singleton left root class, one prefix rank
and a word of 64 branch choices suffice to derive both the degree and
physical edge address of every singleton in the word. Degree exceptions
use the ordinary decoder. See [conditions and proof](method.md).

**Keep the experiment opt-in.** Two derived counts recovered in both
passes, but original binding delivery lost a completion. This is a local
embedded ablation on a selected subset of WDBench. It does not establish
an improvement for the full workload, storage size or ingestion.

| Workload | Mode | OK | Timeout | Request seconds | Completions/s |
|---|---|---:|---:|---:|---:|
| Grouped pass 1 | Off | 28 | 29 | 82.6675 | 0.33871 |
| Grouped pass 1 | Word | 29 | 28 | 81.3552 | 0.35646 |
| Grouped pass 2 | Off | 29 | 28 | 83.1806 | 0.34864 |
| Grouped pass 2 | Word | 32 | 25 | 81.2823 | 0.39369 |
| Original SELECT * | Off | 172 | 68 | 182.7489 | 0.94118 |
| Original SELECT * | Word | 171 | 69 | 181.4869 | 0.94222 |

## Where the work changed

The two 57-request passes use the grouped ID sink from the
[previous experiment](../embedded-digits-01/) with owned digit strings.
Queries 513 and 596 changed from timeout to success twice, finishing in
1.616–1.704 and 1.936–1.941 seconds respectively. Pass two also gained
512 and 595. Pass one lost 391 and pass two lost 425. Across requests
timing out on both arms, the median per-query ratio of groups delivered
by word versus off was 1.098 and 1.068. The worst such ratio was 0.648
for 512 in pass one. The initial [six diagnostic queries](pilot/) did
not predict that loss of progress. They are excluded from the table.

The original 240 requests have different output requirements. For the
171 paired completions, median word/off elapsed time was 0.982. For
68 paired timeouts, median delivered rows ratio was 1.010. Query 126
delivered 320,480 of 335,165 rows at interruption versus a 1.985 s
completion with off. This is a real deadline loss in the panel.

A [six-pair repeat](boundary/) with tracing and four seconds returned
identical results every time. All six word observations exceeded two
seconds, versus two off. Medians were 2.039 vs 1.957 s. No reader logged
preparing the shortcut on this query. That excludes direct use of its
rank calculation in this repeat, but does not explain the difference.
Investigate process placement and the cost of the shared search code
before promotion. Do not recode the original timeout as a success.

Peak request reservations were 23,160 bytes grouped and 1,615,092 bytes
for bindings, with zero tracked spill. Grouped process maximum RSS ranged
from 239,484,928 to 241,500,160 bytes. Binding maximum RSS was 240,074,752
bytes off and 243,712,000 bytes word. See [report](report.txt) for all
paired outcomes and nearest-rank percentiles in ms. All-request tails
include interrupts. Success-only percentiles can compare different keys.

## Correctness scope

For all four grouped gains (512, 513, 595, 596), a separate audit compared
15,007,188 decoded IRI/count pairs against independently computed, sorted
HDT references byte for byte. The [hashes](lexical/bags.sha256) cover
the full files. The 60-second audit is outside timing. Every other
completed case was checked against [HDT cardinalities](../embedded-forest-01/)
and available ID digests. Partial output counts cannot prove prefix
correctness. The original requests are not interchangeable with COUNT.

[Plan](plan.md) · [Reproduction](reproduce.md) · [Source deltas](source.zip)
