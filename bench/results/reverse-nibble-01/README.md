# When do smaller reverse postings change admission?

**Decision.** Keep D-nibble opt-in in the isolated Rust relation trial.
It makes a previously infeasible 1M directory fit. Both readers fit at
100M. Smaller postings did not consistently accelerate scans. No default
or production storage change.

We reused the [reverse-cap fixtures](../reverse-cap-01/README.md) from
the 1,253,567,798-triple WDBench HDT. These are systematic SPO samples
of integer triples. The budget is floor(base image bytes / 25), inclusive
of the posting frame and entries. Thresholds count subjects per (p,o).
Each selected posting serves POS and OPS. The builder refuses an
infeasible cap instead of silently dropping qualifying keys.

| Rows | Threshold | Keys | Budget B | D-lists required B | D-nibble required B |
|---:|---:|---:|---:|---:|---:|
| 1M | 5,000 | 4 | 275,803 | 211,436 | 143,141 |
| 1M | 1,000 | 21 | 275,803 | 370,632 refused | 266,220 |
| 100M | 500,000 | 4 | 23,671,089 | 11,189,124 | 9,846,990 |
| 100M | 100,000 | 22 | 23,671,089 | 21,638,730 | 18,610,961 |

The lower threshold was an exploratory follow-up to the timed study.
An independent two-pass SPO census found 90,975 and 9,215,312 covered
triples respectively. We checked all 520 returned operation digests and
scalars across the three feasible builds. No timings are compared for
this follow-up, which ran concurrently with local verification. At 100M
the 14.0% auxiliary saving is only 0.49% of the complete D-lists image.
Key coverage alone says nothing about query frequency.

## Equal coverage, four keys per scale

Each packet contains a full range, bounded range, seek and count for each
key in each orientation. Four timed packets per reader alternate starting
order A B B A. Times are medians of sums of operation times, excluding
open and validation. Full ranges dominate. See the [raw summary](report.txt)
for each pass, operation class, build, RSS and charge. On the 1M fixture
the packed build also refused a budget of 143,140 bytes in both rounds.

| Rows | Decoder | D-lists ms | D-nibble ms | D-lists M rows/s built | D-nibble M rows/s built |
|---:|---|---:|---:|---:|---:|
| 1M | initial | 0.8525 | 0.7988 | 3.802 | 3.842 |
| 100M | initial | 55.9451 | 65.8176 | 1.837 | 1.803 |
| 1M | specialized | 0.4036 | 0.4324 | 4.012 | 3.990 |
| 100M | specialized | 39.4075 | 39.8514 | 1.831 | 1.691 |

On 100M, packing cut the auxiliary bytes by 12.0% but total bytes per
row only fell from 6.029664 to 6.016242. Overlapping loads consumed
1,147,011 extra nominal bytes per orientation. The full-range charge
across both orders fell only 1.74%. The initial reader was 17.6% slower.
Specializing one through four byte loads in **both** readers narrowed
the gap to 1.1%. The packed build was still slower and 1M timings
reversed direction. The specialized 100M build used 6.08 vs 6.65 GB
maximum RSS in one run. No stable memory or speed advantage follows
from single builds or these four passes on a local M1 Max with uncontrolled
cache state. The same-binary D-lists control preserves the prior image
bytes. Its decoder also changed, so this is not a time comparison to main.

See the [charge argument](method.md), [initial protocol](initial/plan.md),
[decoder change](plan.md) and [reproduction commands](reproduce.md).
CI recomputes the report from archived observations. Rebuilding and
independently deriving answers requires the pinned HDT. The timed packets
use separate reopened proof runs for SHA-256 and compare counts, scalars
and folds during timing. No dictionary, HTTP, SPARQL, physical I/O,
temporary disk peak, cold-cache or full-corpus claim is made here.

The [scan follow-up](../reverse-scan-01/README.md) measures block dispatch,
per-block accounting and pair decoding on these frozen images.
