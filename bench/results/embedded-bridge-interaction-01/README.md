# When does sharing leaf lists complement a direct lookup?

Two changes target the same expense on projected WDBench chains.
A [shared suffix](../embedded-bridge-layout-01/) can eliminate probes
for repeated endpoints with two to four neighbors. A direct lookup
reduces the work on a miss by opening just one bound leaf and one
lazy rank window. If most expensive probes disappear, optimizing each
remaining miss may buy little. We tested both effects in a crossed
experiment on one 1,253,567,798-edge local graph.

~~~text
Before   bridge → one-value memo → miss → general star → consume ranks
After    bridge → shared suffix  → miss → bound leaf  → consume ranks
                        └────────── hit ─────────────→ replay all IDs
~~~

The [plan](plan.md) specifies four rotating positions for each query.
Each process uses the same executable within the comparison. The
array holds 4,096 primary slots in 96 KiB. The embedded Rust consumer
enumerates and hashes every projected ID row, preserving duplicates.
The request clock excludes reader initialization. Readers remain open
within a panel. Filesystem caches are warm. There is no concurrent
request load, cache flush, lexical rendering or HTTP transfer.

## Two development cases

Median seconds over four passes with a 120 s deadline. Each of the
[32 complete answers](combined.tsv) matched its independent audit.

| Query | Control | Shared | Direct | Both | Control / both | Interaction |
|---|---:|---:|---:|---:|---:|---:|
| /151 | 40.140 | 9.849 | 27.613 | 9.476 | 4.236× | 1.399 |
| /435 | 18.148 | 18.265 | 14.882 | 15.025 | 1.208× | 1.003 |

Interaction is the combined time divided by the prediction obtained
by multiplying separate time ratios. On /151, direct lookup cut
about 31% from the control median but only 3.8% with sharing already
active. On /435 the shared layout alone regressed slightly. Its first
sample was 23.763 s. We retained that observation. The small /435
advantage in the earlier two-pass study did not replicate.

Eight requests per configuration took 234.500, 117.535, 169.982 and
99.534 s respectively. The combined variant delivered 0.08037 completed
requests/s versus 0.03412 for this control. Peak tracked query bytes
fell from 106,272 to 103,008 with direct lookup. The 1 MiB query
budget excludes the 128 MiB graph target and process runtime. Maximum
process RSS ranged from 238.2 to 240.2 MB. No tracked query spill was
observed. These measurements do not demonstrate a meaningful reduction
in whole-process memory.

See the [separate experiment on sparse rejection certificates](absence.md).
None of the four configurations above builds those tables.

## Two-second cancellation

[All 32 requests timed out](tight.tsv). The median emitted row count
on /151 rose from 798,956 to 2,921,913.5 of 15,860,639. On /435 it
rose from 355,573.5 to 422,005.5 of 2,828,922. These partial streams
earn zero throughput credit. They were not audited as complete results.

## Eight more exact chains

These cases use the same graph and previously audited requests. All
[128 streams](extra.tsv) matched. Median milliseconds over four
passes follow. The empty result on /438 still incurs startup work.

| ID | Control | Shared | Direct | Both |
|---|---:|---:|---:|---:|
| 126 | 2562.929 | 2505.527 | 2055.295 | 2194.592 |
| 286 | 10.259 | 11.569 | 9.143 | 9.682 |
| 354 | 52.999 | 54.959 | 51.952 | 54.628 |
| 355 | 743.272 | 729.396 | 742.138 | 738.130 |
| 356 | 53.244 | 48.605 | 47.355 | 52.390 |
| 357 | 1559.727 | 1620.818 | 1600.462 | 1643.078 |
| 438 | 0.192 | 0.245 | 0.303 | 0.235 |
| 515 | 166.608 | 140.279 | 146.586 | 133.644 |

Across 32 requests per arm, direct alone was fastest at 18.819 s,
followed by both at 20.145 s, control at 20.796 s and shared alone
at 21.192 s. The combined median regressed on /354, /357 and /438.
Of the three prior P17/P297 regressions for sharing, only /354
regressed again. Four repeats are insufficient for reliable tail
estimates. The other cases give little reason to extrapolate the
/151 speedup to arbitrary chains.

Keep both features opt-in. A useful routing signal would distinguish
frequent **repeated multi-value** endpoints from many unique short
lists. Degree alone cannot tell these workloads apart. No adaptive
routing decision was evaluated here. These ten queries are a selected
shape within WDBench. They do not measure the full corpus.

[Reproduction and build rejection](reproduce.md) ·
[Recomputed metrics](report.txt)
