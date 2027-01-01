# Can a sparse degree correction rescue linked counts?

This embedded experiment uses the [same 29 derived GROUP BY cases](../embedded-star-groups-01/roster.tsv)
on a local Wikidata graph with 1,253,567,798 edges and 8,604 predicates.
It does not time the original 2,658 WDBench queries. The baseline is the
1646 research consumer with corrections disabled in the same executable.
No production default changes.

## What is stored

For an outgoing bridge B from center s to v and one unconstrained
outgoing predicate R at v, the exact count contribution is

    w(s) = sum over v in B(s) of degree_R(v).

Independent left arms multiply this weight. Zero skips the group.
This formula follows by partitioning the bag of solutions by v. It
requires a count-only plan with no projected leaf or cross-arm binding
constraint. It cannot substitute for returning bindings, DISTINCT,
or a filter on a right leaf. The executor additionally requires ordered
centers, no fixed center, forward unguarded B and R and a matching
snapshot capability. Other shapes retain the existing path.

Use degree_B(s) as the predictor. A complete monotone build writes
only exceptions as unsigned variable-length center ID gaps and exact
replacement weights, including zero. A query merges its ordered centers
with the exception cursor, skipping irrelevant entries. Missing entries
are exact by construction. Never apply a prefix from a failed build or
reuse corrections on a changed graph.

| Pair | Centers | Exceptions | Retained bytes | Used by |
|---|---:|---:|---:|---|
| P19 → P625 | 2,794,107 | 92,420 | 236,951 | 435 and 144 |
| P106 → P31 | 6,468,378 | 4,460,243 | 9,057,579 | 151 |

These are in-memory allocations on the immutable snapshot. They differ
from the separate packed rank-block kernel. They are neither index file
sizes nor a peak memory bound. Pair selection was manual using known
failures. This tests reuse on the selected workload, not generalization.

## Three passes with decoded IRI output

Each mode ran 87 attempts with a two-second deadline and 1 MiB tracked
query budget. Rates count only completed queries and charge elapsed time
for every attempt. The second rate adds the logged measure builds once
per process, excluding common graph opening costs.

| Mode | Completed | Engine s | Queries/s | Build s | With build, queries/s | Peak RSS bytes |
|---|---:|---:|---:|---:|---:|---:|
| Off | 78 | 43.440 | 1.796 | 0 | 1.796 | 239,714,304 |
| Sparse only | 83 | 41.923 | 1.980 | 5.695 | 1.743 | 240,009,216 |
| Both | 84 | 42.098 | 1.995 | 14.341 | 1.488 | 241,516,544 |

The sparse table alone recovered five of six attempts on 435 and 144.
The missed 435 stopped at 2,463,986 of 2,756,957 groups. Both tables
recovered six of six. Both variants use the same sparse lookup for
these cases, so the extra completion cannot be attributed to the dense
table. Neither lost a baseline completion. Times for the 78 common
successes were 25.438, 25.449 and 25.342 seconds respectively. On pass
three both variants were slower on common successes. The gain comes
mainly from finishing more queries before the cutoff.

All 245 completed attempts matched the historical ordered digest.
All 16 failures were timeouts. On 151 the dense table advanced to
3.56–3.82 million groups versus 1.56–1.63 million without corrections.
All attempts missed the required 6,443,894. The full audit confirmed
that count under a relaxed deadline. Query reservations on 435 and
144 fell by 24,576 bytes each. All modes still peaked at 407,432
tracked bytes across the panel, with zero reported query spill.

**Keep this opt-in.** Even the sparse table lost throughput after
including construction on this run. Test building it during ingestion
or on demonstrated reuse. Avoid admitting the dense pair by default.
Isolate ID production and decoding on 151 before spending more memory.
See [replay and limitations](replay.md) and [all attempts](panel.tsv).

## Does 151 only need a faster dictionary?

No. A [four-pair follow-up](focus/relaxed.tsv) with both tables and a
60 s deadline verified all eight full results against the same ordered
digest. ID delivery alone took 3.256–3.638 s (median 3.417). IRI delivery
took 3.597–4.062 s (median 3.777). The additional paired elapsed time
ranged from 0.123 to 0.686 s. Decoder activity overlapped production.
Even eliminating that stage leaves every measured ID run over two
seconds. These times include count formatting, parsing and hashing.
Measure the ordered scan separately from those consumer costs next.
