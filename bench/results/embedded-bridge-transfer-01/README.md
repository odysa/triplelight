# Can cardinality alone choose the cheaper guarded join?

The entry-count rule chose the faster fixed traversal on **7 of 10**
new grouped patterns by median elapsed time. All three misses had
the same guard predicate, P21. The predicate itself was never a
routing feature. These are constructed Wikidata cases, not original
WDBench latency measurements.

## Design and scope

Freeze the engine at 3054ddae817dd27dc0d9989d3b6f7bb6a93f7dc5.
Cross two known chains (P106/P31 and P19/P625) with five new fixed
guards. This roster was set before measuring the ten cases. It tests
new selectivities on known data, not generalization to another graph.
The second experiment was developed after seeing the first results,
so its cases are in-sample. The two trials use the same IRI delivery
consumer, 1,024-item batches and cooperative 60 s deadlines.

For a chain B/R, group by subject s and count solutions to the two
outgoing triples plus the fixed guard. The positive support stores
only subjects with a positive sum of R degrees over B neighbors.
The existing traversal intersects the original arms before fetching
the weight. The probe traversal walks positive weights and tests the
guard. The initial rule chooses probing only if the positive stream
has at most as many entries as the guard adjacency.

All processes built the same two complete supports, taking 7,906,820
and 3,408,938 retained bytes. Forcing the second complete support
instead of the 236,951-byte residual costs 3,171,987 extra bytes.
This isolates driver choice. It is not a recommended admission policy.

## Fixed roster, three rotated passes per mode

Each table entry gives the median of three completed, fully decoded
queries in milliseconds. Guard size counts subjects before the join.
The final column gives the rule's choice, verified against the logs.

| Chain | Guard | Size | Existing | Probe | Choice |
|---|---|---:|---:|---:|---|
| P106/P31 | P21/Q6581097 | 5,549,218 | 2,978 | 1,958 | Existing |
| P106/P31 | P21/Q6581072 | 1,740,810 | 1,786 | 1,531 | Existing |
| P106/P31 | P1412/Q1860 | 404,054 | 956 | 1,141 | Existing |
| P106/P31 | P103/Q1860 | 6,244 | 66 | 890 | Existing |
| P106/P31 | P31/Q43229 | 72,879 | 106 | 615 | Existing |
| P19/P625 | P21/Q6581097 | 5,549,218 | 1,993 | 1,402 | Probe |
| P19/P625 | P21/Q6581072 | 1,740,810 | 1,209 | 937 | Existing |
| P19/P625 | P1412/Q1860 | 404,054 | 578 | 661 | Existing |
| P19/P625 | P103/Q1860 | 6,244 | 46 | 550 | Existing |
| P19/P625 | P31/Q43229 | 72,879 | 119 | 446 | Existing |

All 90 requests completed. Existing, probe and entry-count modes took
30.336, 30.912 and 27.835 s respectively. Including the logged table
builds once per process, rates were 0.679, 0.649 and 0.707 successful
queries/s. The [raw observations](compare.tsv) include timing variation
even between processes taking the same path. A win count based on three
medians does not measure statistical significance.

## Follow-up: comparing ordered output prefixes

The optional pilot retains the positive scan when it is already the
smaller input. Otherwise it keeps the existing traversal if the guard
has fewer than 4,096 candidates or if its size times eight is smaller
than the positive support. Both thresholds are experimental.

For the remaining cases, execute the existing traversal followed by
the probe into private sinks, stopping each after 4,096 positive groups.
The sink checks the prefix length, final ID and sum of weights before
comparing elapsed time. This is a sanity check, not a proof that every
row is correct. Restart the chosen traversal with the user callback.
Only the final pass publishes rows. An insufficient first prefix falls
back to the existing traversal. A discrepancy between completed pilot
prefixes is an error. The same query deadline and memory reservations
apply throughout.

Two limitations matter. A limit on emitted groups cannot bound the
number of candidates inspected, especially for disjoint sets. The
second traversal can benefit from the first one's reads. Early subject
order may also be unrepresentative. No competitive bound is claimed.

## Results with the pilot

The second build reran the entry-count and existing controls.
Compare only within this build. Each mode completed 30/30 requests.
Times include sampling, restart, final hashing and IRI delivery.
The second rate charges both table builds once per resident process.

| Mode | Engine s | Queries/s | With build, q/s | p50 ms | p95 ms | p99 ms | Peak RSS bytes |
|---|---:|---:|---:|---:|---:|---:|---:|
| Existing | 29.504 | 1.017 | 0.666 | 541 | 2,995 | 4,265 | 242,941,952 |
| Entry count | 26.671 | 1.125 | 0.715 | 496 | 3,243 | 3,557 | 240,009,216 |
| Pilot | 22.415 | 1.338 | 0.809 | 536 | 1,918 | 2,031 | 240,779,264 |

The pilot used 16.0% less total engine time than entry count and won
on each of the three passes. The 12 logged pairs of prefixes took
199 ms combined. Only four of ten cases sampled. The path choice was
consistent across passes. The two changes were P106/P31 on P21/Q6581097
(3,243 → 1,918 ms median) and P19/P625 on P21/Q6581072 (1,157 → 847 ms).
The pilot still chose the existing traversal on P106/P31 with
P21/Q6581072. Its median increased from 1,743 to 1,882 ms. The fixed
probe had the lower median in the first experiment. This follow-up has
no forced-probe control, so there is no same-build counterfactual for
that decision.

Whole-panel p50 and peak RSS increased relative to entry count.
Tracked peak reservations remained 36,752 bytes. Percentiles use
nearest ranks over 30 observations per mode. The p99 is the maximum.
The 60 s diagnostic results do not establish a two-second completion
guarantee. Both the representation and routing changes remain opt-in.

## Answer checks

Both audits matched the independent HDT results on all ten patterns,
including the empty P19/P625 result for P31/Q43229. Together the ten
patterns produce 8,348,475 groups representing 15,821,120 solutions.
All 180 timed streams matched their full ordered ID/count digests.
Zero query spill was reported. These results exclude filesystem cache
control, storage ingestion, HTTP and competitor runs.

See [reproduction and limitations](replay.md), [first run](compare.tsv),
[follow-up](follow.tsv) and [the executable reference](reference.cpp).

## Fewer file bytes can still mean more work

A separate [counter run](io.tsv) brackets each graph walk. Two
P106/P31 cases illustrate why neither file bytes nor guard size
alone resolves the choice. Rank and select are bit-vector operations.
Times below come from the first rotated run, not the counter run.

| Guard | Driver | File bytes requested | Graph cache hits | Rank + select | Median ms |
|---|---|---:|---:|---:|---:|
| P21/Q6581097 | Existing | 56,213,504 | 67,809,781 | 33,659,823 | 2,978 |
| P21/Q6581097 | Probe | 34,242,560 | 58,684,976 | 29,284,443 | 1,958 |
| P103/Q1860 | Existing | 60,571,648 | 285,936 | 102,752 | 66 |
| P103/Q1860 | Probe | 32,571,392 | 39,928,546 | 16,705,515 | 890 |

For P103, probing requested 46% fewer bytes yet issued over 160
times as many rank and select operations. File requests can be
served from the OS cache. This comparison motivates counting CPU
work alongside file traffic. It does not isolate either cost.

Across all ten cases, retrospectively choosing the driver with fewer
requested bytes matched the faster first-run median 5/10 times. The
sum of the selected medians exceeded the sum of the per-case minima
by 2,349.83 ms. Using fewer graph lookups (hits plus reads) or fewer
rank plus select operations matched 9/10 each. Both missed P106 with
P21/Q6581072, costing 254.58 ms. These comparisons require **both
completed walks**. A live router cannot use this information up front.
