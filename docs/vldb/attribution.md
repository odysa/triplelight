# What can a faster operator change?

The [paper](paper.md) separates three questions. Which bytes
or events change with one design decision? Did the named
operator run? How much of a complete request or job could
possibly benefit?

```mermaid
flowchart LR
  subgraph before["Representation alone"]
    R[Bytes saved] --> S[Store size]
  end
  subgraph after["Measured comparisons"]
    F[Identical non-POS files] --> G[First call and repeats]
    C[Separate diagnostics] --> D[Observed dispatch]
    Q[Fixed cohort] --> T[Complete job interval]
    G --> E[Scope of effect]
    D --> E
    T --> E
  end
```

## Figure 3 and Table 1

The [layout study](../shared-layout-study.md) contains 17 arms
on three generated graphs. To isolate the POS choice, use all
five arms on `a3355c41` with adaptive coding enabled in every
order. Check equal executable hashes and no special query setting.
For both mirrored builds per arm, check the files are identical.
Across arms, require exact size and digest equality for SPO, PSO,
OSP and the term dictionary. Every manifest is 170 bytes and
its digest may differ. Figure 3 displays POS file lengths. The
two-dimensional frontier is unchanged if one adds the fixed
79,967,509 bytes to every abscissa on this fixture.

The [BSBM-like records](../../bench/results/shared-layout-v2/bsbm/)
cover 9,207,080 triples. The five POS choices give five **distinct**
sizes here. The fixture has three BI queries and the largest
observed relative increase in first HTTP reads for filtered
references among the three fixtures. This is an explanatory
example selected after measurement. Table 1 also reports the other
fixtures. The data are synthetic and these texts have no
variable-length paths.

| Arm in the records | Figure label | Storage decision |
|---|---|---|
| `adaptive` | Local | Store POS independently |
| `combined` | Shared | Borrow contiguous OSP intervals |
| `filtered` | Filtered | Permit filtering out intervening predicates |
| `budget` | Priced | Price donor reads under the configured bound |
| `balance` | Partial | Include partial donor endpoints in the policy |

The other three index files occupy 66,256,770 bytes. Term files
including the manifest occupy 13,710,739. Worker memory is a
separate high-water observation. On this comparison the peak was
172.125 MiB for Local and 174.621 MiB for Filtered. Timers cover
the final HTTP byte and exclude worker startup. The cumulative
read counters include startup and read-ahead. For each of the
30 fresh HTTP workers both the initial `mincore` observation
of resident store pages and the incremental reads on all five
repeats were zero. Only the first cumulative read counter of
each process enters the sum. Device cache state is unknown.

Each worker serves one query. With three queries, two launches
apiece, six responses per launch and five choices, the figure
accounts for 180 complete HTTP answers. The [verifier](pareto.py)
requires every recorded bag to match its typed digest in the
checked [summary](../../bench/results/shared-layout-v2/summary.json).
Run the original [study replay](../../bench/vldb/layout_study.py)
to rederive these reference answers.

### How stable are the frontiers?

Sum the three per-query medians in milliseconds. The two first
columns have one call per query each. Each repeat column uses
five. The pooled column computes each query median from all ten
repeats before summing. The first-call pooled sum is the average
of the first two columns.

| POS | First 1 | First 2 | Repeat 1 | Repeat 2 | Repeat pooled |
|---|---:|---:|---:|---:|---:|
| Filtered | 363.097 | 374.885 | 177.977 | 182.941 | 181.392 |
| Shared | 357.682 | 362.315 | 182.865 | 180.544 | 182.284 |
| Partial | 361.664 | 357.132 | 183.765 | 176.043 | 178.380 |
| Priced | 357.392 | 365.155 | 182.960 | 185.287 | 183.671 |
| Local | 329.720 | 341.028 | 178.720 | 185.924 | 180.030 |

For each cost separately, retain choices with no other measured
point at least as good in both cost and storage and strictly
better in one. Use unrounded values. A line connects the observed
choices in size order and implies no achievable interpolation.

| Cost paired with size | Launch 1 | Launch 2 | Pooled |
|---|---|---|---|
| First HTTP | Filtered, Shared, Priced, Local | Filtered, Shared, Partial, Local | Filtered, Shared, Partial, Local |
| Repeat HTTP | Filtered | Filtered, Shared, Partial | Filtered, Partial |

Filtered spent more time on first calls than Local in both
directions. On repeats both launch sums favor Filtered, yet the
pooled medians favor Local. The median of a union need not equal
the mean of the two medians. This sign reversal and the changes
in frontier membership caution against ranking near ties. The
time plots use Local in each cache state as the denominator.
Only the two process starts per query sample launch variability.
We have no per-request record of donor use in these runs.

## Figure 4 and the native query

The [weighted fixture](example/README.md) fixes one text, answer,
projection lengths and cache settings. All eight displayed cases
use identical term files and the same query budget. First and
repeat counters are deltas after snapshot opening, unlike
Figure 3's cumulative read measure. Minimize index space, first
index reads and repeat index reads jointly. A plan dominates
another when it costs no more on any axis and less on at least
one. Only the shared cursor survives among these eight plans.
Minimizing peak query reservations as a fourth objective also
retains the default on shared storage. No clock enters this
comparison. The [figure generator](example/cache_plot.py)
checks the repeated collection against all recorded non-clock
fields before laying out bars.

## Table 2 and operator activation

The separate [warm study](../packed-joint-gcp.md) fixes 19
generated query texts and executes alternative join policies
on six layouts. A separate diagnostic HTTP process in full
mode reported packed tail actions for 18 texts on **each**
layout. Only `15-tiny` had no such record. Each suite recorded
11 builds and 103 hits. These are actions across repeated calls
and multiple postings. Each hit counts one lookup.
The diagnostics do not establish activation rates within
individual timed calls. The [trace check](evidence.py) verifies
the archive digest, texts with recorded actions and action
counts in [the campaign](../../bench/results/vldb-packed-campaigns/).

Contrast that with the [embedded YAGO diagnostics](https://github.com/odysa/triplelight/blob/71e1a41d1e7567f2569d7a20c9f98ba5ddb75388/bench/results/system-yago-v7/README.md).
With all options enabled, two of the 106 compact labels and none
of the 106 expanded labels logged a packed intersection. The two
compact labels are variants of one shape. Fourteen planned cursor
decisions on each graph do not establish activation. These
workers used native snapshots, separate from the experimental
[role-component study](role-components.md). They cannot supply
the missing joint measurement of a smaller role image and
faster end-to-end execution.

## The integrated held-out comparison

A separate [experiment](../../bench/vldb/system/experiment.md)
registered the main release `b8eba3b6` and candidate `b936ea84`.
It reserved the braid family at two sizes. This is one synthetic
family with a fresh salt. These graphs exercise a known shape
and give no distributional guarantee. The original
`bench/results/system-mirror-01` archives cover all eleven
assigned graphs. Their 42,395 requests comprise 27,702 serial
latency calls, 13,320 burst requests and 1,373 untimed diagnostic
requests. All succeeded. A further 13,320 priming calls are
counted separately.

For each query, take the main median divided by the candidate
median in each half and combine these two ratios by geometric
mean. The warm result weights nine such query estimates equally.
Warm calls per query, interface and arm total six on the smaller
graph and four on the larger. The cold-open result has just one
weighted count after each fresh open. File residency can change
during open. The [arithmetic check](mirror_evidence.py) reads
the pinned reports and verifies the assignment, primary
denominators, component comparisons and reported means.

| Held braid | Triples | Warm IDs | Warm owned | Warm HTTP | Cold-open HTTP, weighted count |
|---|---:|---:|---:|---:|---:|
| 257 | 4,551 | 7.509 | 7.628 | 6.376 | 67.365 |
| 1,025 | 18,105 | 12.066 | 11.238 | 10.340 | 531.986 |

The larger store occupies 154,980 bytes on main and 89,779
on the compact candidate. Index bytes fall from 135,781 to
86,313 and dictionary bytes from 19,029 to 3,296. Both pay for
a 170-byte manifest. On the compact candidate, the separate
nine-query diagnostics record two weighted products and six
queries with traversal events. The packed product for the
weighted count logs zero POS donor bytes. A smaller store and a
faster run do not identify which changes account for the gain.

The following secondary contrasts use the **same weighted count**
on the larger graph. All ratios are relative to main's default
warm HTTP median within each half. A 360-by-655 product has
235,800 possible cells. The candidate default records 1,236,772
rows at operator boundaries. Every weighted treatment records
three. Each weighted search delivers 48,100 events. Columns
show inspected cells and requested donor bytes in separate
ID probes. A dash indicates no factor record.

| Candidate layout and policy | HTTP ratio | Cells inspected | Donor bytes |
|---|---:|---:|---:|
| Compact default | 0.996 | — | 0 |
| Compact packed, one cell at a time | 86.106 | 235,800 | 312 |
| Compact cursors, product | 679.785 | 9,674 | 0 |
| Control packed, product | 693.044 | 9,674 | 0 |
| Compact packed, product | 719.651 | 9,674 | 0 |

The compact default tracks main closely. Avoiding enumeration
of all cells changes the result substantially on this query.
Direct packed access has a less consistent effect. With the
smaller braid and compact storage, the corresponding cursor
and packed product ratios are 148.703 and 127.297. On the
larger braid the warm intersection SELECT ratio is 0.983 and
its two half ratios disagree in direction. Replicate counts
are too small to establish stable tail behavior.

To isolate the three changes, restrict attention to the candidate
release with weights already enabled. Cross compact versus
control layout, packed versus cursor access and product versus
individual cell tests. For each binary change, compute its
geometric mean ratio over the four settings of the other two.
The diagonal compares all three enabled with all three disabled.
All values below concern warm HTTP for the weighted count.

| Braid | Layout | List access | Product | Diagonal |
|---|---:|---:|---:|---:|
| 257 | 0.988 | 0.915 | 2.428 | 2.122 |
| 1,025 | 1.039 | 1.046 | 8.272 | 8.836 |

The presence of interactions means the product of marginal
ratios need not equal the diagonal. Neither diagonal is the
ratio against the default main release, which has no weighted
producer active on these requests. Candidate default diagnostics
also show no weighted producer.

## Ordered scans of ten million coded rows

The later adaptive-ownership study `92321d30` replays an earlier
synthetic SPO input with one worker, six orders, no spill and
both limits set to 256. The source pin is `d6066d22`. The
`bench/vldb/unified/adaptive/evidence/scale-v32-10m.jsonl`
receipt has SHA-256
`15d921a1870b310a74d31dba5ce706186f9062d3a422c14f8a905d30b9f9e65e`.
It accompanies the earlier `scale-v17-10m.jsonl`.
Study labels here refer to controls in that experiment alone.

| Placement | Index bytes | Maximum queued rows | Queue capacity bytes |
|---|---:|---:|---:|
| Known length, auto | 57,447,532 | 320,968 | 8,155,136 |
| Known length, elastic | 49,417,756 | 320,968 | 12,474,368 |
| Online | 58,759,356 | 263,512 | 15,085,568 |
| Online, dynamic | 51,575,956 | 406,431 | 18,421,760 |

All 36 full scans made 39,686 reads apiece. All 720 probes
and the prior output digests matched. The maximum over six
orders for the known-length controls hides an increase from
97,267 to 268,416 queued rows on OSP and OPS. The index
totals exclude terms. Shared-host clocks provide no isolated
speed comparison. Equal logical row order does not imply
identical physical row positions.

## Systematic projection and the six-order readers

The [100 million triple experiment](https://github.com/odysa/triplelight/blob/64a9d1534effeef6bf851f6541a3358083d15e00/bench/results/unified-scale-01/README.md)
uses a single GCP boot with one Rayon thread. The
[table checker](scale_table.py) verifies all 22 starts and
rebuilds two six-dimensional frontiers from their logs. Minimize
the coordinate-wise maximum index bytes, construction wall time,
builder peak RSS, sampled temporary storage and sums of the 697
cold and warm operation times. Cold means the image began with
no resident pages. Warm means all pages resident. Both exclude
reopen from the sum. Calls within a packet can warm later calls.

A uses four native orders and B uses six. C permits POS
references to OSP but saved no space here. D span and D fixed
use two succinct remapping strategies. E fold adds anchors and
folded navigation to the strip encoding. F runs uses reverse
runs on a factored representation. G rank and G joint build
separate and joint role classes. These names abbreviate the
exact registered variants in the table checker.

A, B, D fixed, E, E fold, G rank and G joint survive when both
mixed starts must complete. This set is unchanged on 693 unique
requests. The four expensive calls in D fixed are two spellings
of a repeated high-degree request. Removing all four after
inspection would also admit D span. The main panel retains them.

A separate proof of 58 additional scans requires 791,225,867
emitted rows per launch. A timeout prevents its cold and warm
timings entirely. All 696 started scan calls matched, with
another 1,856 unstarted. Only A, B and C finished both checks.
A dominates C on the same six costs, leaving A and B.
Neither this screen nor p99 appears as a seventh cost. These
figures concern ID operations. They do not estimate total
store bytes, SELECT completion, or HTTP time.

### YAGO control retained from the previous draft

The following table reports the primary recipes A through F and the two
codec-matched endpoints from the [YAGO comparison](../../bench/results/unified-yago/README.md).
Use the expanded ID projection with 1,001,790 distinct triples.
Each of the eight arms has two launches with identical image
hashes within an arm and between-run agreement on all reported
decode counts. The A image adds a 96-byte wrapper around the
four rebuilt ordered files. It therefore differs from the
16,089,522-byte native index behind the component comparison.
The totals here add the same 10,430,797-byte dictionary and
170-byte original manifest. Navigation is part of each image.

Index and navigation use decimal MB. Total includes terms in
bytes per triple. Peak uses MiB of build RSS. Decodes count
triples per packet. Each mirrored start checked 36 intersections,
17 joins and their scalar versions on sorted integer inputs.

| Layout | Index | Nav | Total | Peak | Decodes |
|---|---:|---:|---:|---:|---:|
| A four | 16.09 | 0.56 | 26.47 | 52.4 | 7,624 |
| B six | 24.95 | 0.85 | 35.32 | 52.8 | 7,624 |
| C shared | 15.21 | 0.59 | 25.60 | 52.8 | 7,624 |
| D succinct | 7.83 | 4.99 | 18.23 | 58.6 | 152 |
| E strips | 7.73 | 2.98 | 18.13 | 93.8 | 152 |
| F stars | 18.18 | 2.21 | 28.56 | 152.6 | 152 |
| Plain one | 5.95 | 0.06 | 16.36 | 57.5 | 48,118,872 |
| Plain six | 69.96 | 0.38 | 80.24 | 121.9 | 30,802 |

The first 755-query pilot included only one nonempty join in 34
attempts across both views. The positive packet selects its
arguments from the data independently of the readers, then
checks the whole ordered result. On the expanded view the
36 intersections return 159 IDs and the 17 joins return
65 witness pairs. Their corresponding scalar kernels add
53 answers. Each start thus covers 106 operations returning
277 records. The verifier checks the same workload for each
layout and includes both launches in its image and result checks.
The [probe contract](unified.md) details the additional costs
of sorting synthesized orders.

The table covers neither wall-clock SPARQL nor physical reads.
For example, plain SPO and six plain permutations report 5,426
and zero sorted positions respectively. D and E report zero,
yet use different search operations. F reports 164 positions.
The separate [G study](role-components.md) reuses the graph and
IDs and changes storage components in stages. It does not supply
a ninth arm with the same launch and probe conditions.

## Where a local saving reappears

**Build scheduling.** The separate study at `3df10b17a` fixes
compressed widths and order in six journals. The 42 named placements
reduce to 30 distinct descriptor sets. The sum of feasible logical
paired writes falls from 774 to 750. The sum of optima lies between
732 and 750, with 24 exact placements. SP² accounts for 21 fewer
pairs and synthetic V5 for the remaining three. Of 180 search trees
52 exhausted their 32,768-node limits. Price pruning reduced visited
nodes but swept more events. The direct-service witness also required
29,660,968 staging bytes against the original 29,643,632. This
offline model in `docs/pos-page-branch-results.md` assumes the
schedule is known. It cannot be used as an ingestion clock.

**Ownership in a native search.** The [window experiment](../crj-contact-window.md)
separates retiring each row from changing how its keys are indexed.
At 128 MiB on eight independent degree products, Retire and Sorted
each finished 48 of 64 attempts, Window 56, Compact and Recover 64
each. Forty memory failures remain in the denominator. Recover needs
the first owner's history even if that owner's column has retired.
Preserving the owner does not recover work spent before conversion.
The synthetic decoy still required 371,329 explicit cells after
restoration versus 109,217 with the index present from the start.
The representation also matters for interpreting those results.
The 64 completed compressed billion-cell controls each paid 196,604
events and used 126 gap and 126 shared projections. This proves that
both kinds of projections can participate in one execution. It gives
no estimate of their frequency in the native workload.

**Search tables.** In the [shared-vector experiment](role-vector.md)
on 156 compressed meeting settings, the eight-entry cutoff lowered
steady usable capacity on 132 relative to the delayed seed placement
and tied the remaining 24. Counting both old and new buffers during
conversion raised 16 peaks. The table charges exclude allocator and
operating-system effects. Fixed-input class products in this
experiment bypass the optimizer and producer.

## WDBench and the cost of the rest of the job

Freeze the ten query IDs from the [observer](../crj-corpus.md).
For the control job, use the clocks of its nine completed queries
in the successful-time comparison and the wall times of **all ten**
attempts in the whole-job comparison.

| Interface | Completed subset / successful clocks, s | Attempt subset / elapsed job, s |
|---|---:|---:|
| IDs | 45.927 / 330.417 | 106.221 / 2,796 |
| HTTP | 46.326 / 353.084 | 106.395 / 5,547 |

The second column clocks only typed completions. The third
includes the timeout in its numerator, and startup, checks and
restarts in the denominator. Whole-job clocks use one-second UTC
markers. Holding the rest of that job fixed, erasing fraction
$f$ of elapsed time gives a factor $1/(1-f)$. This prices a
counterfactual change limited to those intervals. A new producer
can reach other queries. A changed process lifetime can also
affect subsequent cache state. Neither effect is covered by
this calculation.

### Same-completion comparisons across search policies

Use only the first CRJ deployment on the billion-triple graph.
The two control sweeps used `8627e703`. Six policies used one
binary of `83c9f768` per interface, once per policy. An ID
observer at `25b1457a` ran on the same boot as these fourteen
timed jobs. Each job attempted 2,658 queries. All agreed with
independent references on the same 1,211 complete typed bags,
covering 8,880,047 rows. No capped, timed-out, memory-limited
or unsupported result enters the latency comparison.

The observer made 280 decisions on 240 queries. There were
127 fixed patterns, 75 unbound, 62 unsupported, five with equal
variables and one empty input. The ten eligible decisions
belonged to ten different IDs. Nine completed. The thresholds
on `c2rpqs/143` prevent including it in the comparison even
when an executor produced a row count.

Faster and slower count paired clocks on 1,211 matches. Seconds
give sums of the candidate clocks. Ratios are geometric means
of control divided by candidate, with each query weighted once.
The last three columns use all 1,211, the nine observer-eligible
completions, and the remaining 1,202 respectively. Neither
interface has a tie in these comparisons.

| API | Policy | Faster | Slower | Seconds | Nine, s | Ratio | Nine | Other |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| IDs | forward | 655 | 556 | 253.925 | 9.104 | 1.2421 | 4.0751 | 1.2310 |
| IDs | reverse | 645 | 566 | 257.184 | 11.276 | 1.2575 | 1.8251 | 1.2540 |
| IDs | heuristic | 669 | 542 | 248.229 | 8.980 | 1.3188 | 4.1022 | 1.3076 |
| IDs | paired | 567 | 644 | 269.091 | 9.048 | 1.1196 | 4.0817 | 1.1088 |
| IDs | meeting | 670 | 541 | 262.584 | 8.558 | 1.2287 | 4.2810 | 1.2172 |
| HTTP | forward | 417 | 794 | 315.127 | 9.111 | 0.9794 | 3.6732 | 0.9698 |
| HTTP | reverse | 401 | 810 | 319.416 | 11.095 | 0.9595 | 1.8854 | 0.9546 |
| HTTP | heuristic | 387 | 824 | 318.217 | 9.416 | 0.9731 | 3.7335 | 0.9634 |
| HTTP | paired | 319 | 892 | 324.641 | 9.172 | 0.9380 | 3.4903 | 0.9288 |
| HTTP | meeting | 483 | 728 | 307.356 | 8.732 | 1.0043 | 4.0066 | 0.9939 |
| IDs | independent | 690 | 521 | 252.082 | 9.057 | 1.3020 | 2.8136 | 1.2945 |
| HTTP | independent | 379 | 832 | 320.582 | 9.070 | 0.9617 | 2.8634 | 0.9539 |

For group geometric means $G_9$ and $G_{1202}$ the overall
mean is $G_9^{9/1211}G_{1202}^{1202/1211}$. With every other
clock fixed, the observed HTTP meeting ratios on the nine would
yield 1.0104 over all matches. Their clock sum actually fell
from 46.326 s to 8.732 s. Equal weighting and aggregate latency
answer different questions. Conversely the 1.3188 ID heuristic
ratio includes a ratio of 1.3076 on the other 1,202 queries.
The observer marks a separate run. One sweep per policy cannot
separate execution effects from process starts, order, earlier
failures, other code changes or cache history.

The last two rows are later sweeps with independent paired search.
For HTTP all nine observed completions improved. Total elapsed
query time on the 1,211 matches fell from 353.084 s to 320.582 s.
The geometric mean ratio was 0.9617. Of the remaining 1,202
individual comparisons, 832 took longer than control.
Only `c2rpqs/143` changed status on either interface, from timeout
to a row cap for IDs and a byte cap for HTTP. Keep the fresh
deployment on the other VM separate, even for a shared query text.

The [replay](dispatch.py) first applies [independent scoring](rescore_full.py).
It keeps all attempts and their observed status, every assigned
duration and each available count-only disagreement in the
coverage totals. Pairwise latency requires both exact typed
matches, even if two wrong results would agree. Run with
`--cases` for all 2,658 eligibility records and per-arm statuses.
Use `--large "$deployment"` to read verified original transfers
or `--published "$logs"` for the public compressed archives.
The command reports absent arms. Use `--table` for the initial
ten candidate comparisons and `--extended-table` for all twelve.
The latter checks all fifteen case-set digests, including the
observer and both controls. Table 6 measures traversal under
a separate instrumented protocol.

### Which clocks must have changed?

Use only the control and meeting runs in Table 4. An independent
[rank check](quantile_bounds.py) keeps the outside population fixed
and allows every observer-eligible clock to change arbitrarily.
Typed uses the 1,211 matched query clocks with nine eligible cases.
All uses the 2,658 request wall times, including every failure,
with ten eligible cases. Each row has three separate bounds.

| API | Population | Outside | Changes | Displacement, ns | Best p99, s |
|---|---|---:|---:|---:|---:|
| IDs | Typed | 1,202 | 39 | 252,240,823 | 3.417 |
| IDs | All | 2,648 | 89 | 13,959,586,108 | 18.555 |
| HTTP | Typed | 1,202 | 3 | 49,273,784 | 3.062 |
| HTTP | All | 2,648 | 20 | 7,336,150,161 | 13.913 |

Changes minimizes the number of outside clocks that must differ
from control to reproduce *all three* observed meeting quantiles
at the exact nanosecond. Displacement independently minimizes the
sum of their absolute changes. Best p99 instead keeps all outside
clocks fixed and sets all ten eligible cases to zero, allowing even
the previously censored case to complete. Its typed denominator is
then 1,212. On each interface the meeting p99 in Table 5 lies below
that floor. This rules out explaining the quantiles solely by
changing the observer cohort. It cannot distinguish clock noise,
cache effects and broader execution changes.

The three nearest ranks prescribe three singleton values. The
other four groups of slots admit any value between consecutive
prescriptions, including ties and the two unbounded tails. Times
are nonnegative. An unchanged clock can use any containing group.
Enumerate all subsets of the seven groups. For each, subtract
its total slot capacity from the number of outside clocks confined
to it. The maximum is the unmatched count by Hall's theorem.
Any unused slots can be filled at admissible times, sorting
inside each group. For absolute displacement a sorted assignment
is optimal by uncrossing two assignments. A dynamic program chooses
how many sorted outside clocks to put in each successive group,
using prefix sums of distance to the interval. It leaves exactly
the eligible count of slots free. The last interval may be
truncated at the largest input or prescribed time.

**Why two different minima?** For a four-point control
$(0,0,0,2)$ with no free observations, prescribe ranks two and
four as 1 and 5. This fixes p50, p95 and p99, with both high
percentiles at rank four. Keeping a zero and the two gives
$(0,1,2,5)$ with two changes and displacement six. Any two-change
solution must keep these values. The cheapest displacement is
five, attained by $(0,1,1,5)$ with three changes. A statement
that both lower bounds hold is weaker than a claim that one
reconstruction attains both.

The [joint audit](quantile-joint.md) checks attainability directly.
On all ID attempts, 89 outside changes require 55.493 seconds
of movement. Reaching the minimum movement of 13.960 seconds
requires at least 94 changes. For the other three Meeting
comparisons a single reconstruction attains both minima.

The change objective is a version of the
[inverse sensitivity distance](https://proceedings.neurips.cc/paper_files/paper/2020/file/a267f936e54d7c10a2bb70dbe6ad7a89-Paper.pdf#page=2)
with a designated set of free coordinates. The matching step
specializes [Glover's interval matching](https://onlinelibrary.wiley.com/doi/abs/10.1002/nav.3800140304).
[JointExp](https://proceedings.mlr.press/v139/gillenwater21a/gillenwater21a.pdf#page=3)
also scores several quantiles together using adjacent interval
populations. Here a stated rank must equal the recorded value.
In particular merely getting the count below it right need not
place any observation on that value. For displacement,
[Il Idrissi et al., Propositions 1–2](https://arxiv.org/pdf/2209.11539#page=13)
study projections under multiple quantile constraints with
quadratic transport costs. Our audit uses absolute time changes,
integer observation slots and a known number of free jobs. It
requires no distributional assumptions and offers no inference
about what caused a change.

## Historical warm controls

These [external comparisons](../perf-vldb-wave50.md) predate the
combined product plan. At `b1ee041a` one N2 boot assigned 24 GiB
without swap to each arm. Six paired process starts alternated
order, each with a warm and a timed pass. The containerized
QLever cleared its result cache per request. Other engines ran
natively. HTTP drained SELECT JSON. The owned interface built RDF
terms. Each entry gives the median of six within-block geometric
mean peer times divided by TripleLight times. BSBM pc28500 and
WatDiv SF100 had twenty distinct texts each. LUBM 100 had fourteen
labels and twelve distinct texts.

| Peer and interface | BSBM | LUBM | WatDiv |
|---|---:|---:|---:|
| Oxigraph 0.5.14 HTTP | 2.983 | 11.224 | 12.855 |
| Fuseki 6.4.0 HTTP | 14.186 | 18.783 | 13.942 |
| QLever `173d20c` HTTP | Withheld | 12.030 | 21.024 |
| Oxigraph 0.5.14 owned | 5.088 | 25.534 | 34.657 |

The BSBM QLever arm had two failures at startup or metadata
collection. On its completed attempt, 13 texts differed from the
strict Fuseki reference on all twelve responses per text. The
checker requires those 156 mismatches to remain visible.

## Replay

```sh
python3 -B -m docs.vldb.evidence
python3 -B -m docs.vldb.mirror_evidence bench/results/system-mirror-01
python3 -B -m unittest docs.vldb.test_dispatch
python3 -B -m docs.vldb.dispatch
python3 -B -m unittest docs.vldb.test_pareto
python3 -B -m docs.vldb.pareto
```

The last command emits the TikZ coordinates and all three pooled
frontiers for the [typeset proof](tex/README.md). Markdown gives
the same values numerically as an accessible alternative.
