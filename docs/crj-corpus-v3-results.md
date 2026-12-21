# Which work disappears on the selected WDBench queries?

On three queries with repeated endpoint pairs, the complete opt-in
path cut median HTTP time from 10.46 s to 0.65 s. Most of the saving
came from switching on shared meeting traversal. Removing redundant
table probes contributed a further 1.06–1.09× in the paired block
ratios across Rust and HTTP. On a fourth query the scalar bridge
already eliminated a memory failure. Batching it saved no edge
visits. A separate study of traversal schedules found that two
policies tied on the synthetic training and held-out scales but
spent different amounts of work on these selected WDBench queries.

These are **eleven distinct selected queries** from the
[2,658-query census](crj-corpus.md). Ten core queries supply the
scheduling comparison. Three of the ten also fit the domain producer.
One additional query, `c2rpqs/217`, fits the bridge. Selection used
earlier observations, so the results describe these IDs. They cannot
estimate workload-wide savings.

[Protocol and controls](crj-corpus-v3.md) ·
[All paired clocks and transitions](../bench/results/crj-corpus/v3/tables.md) ·
[Price comparisons](../bench/results/crj-corpus/v3/prices.md) ·
[Machine-readable summary](../bench/results/crj-corpus/v3/summary.json)

## Coverage and accounting

All ten WD2 jobs ran on the same boot and the same 1,253,567,798-triple
store. They used a frozen main binary (`adf1826b`), a producer binary
(`8b631bad`) and a separate pricing binary (`24c8d51d`). Disabled arms use
the matching candidate release. We keep the six WD1 timing jobs outside
this analysis. No cross-machine timing ratios enter the tables.

The jobs assigned 468 diagnostic and 192 timed requests. Query memory
was 1,024 MiB and each worker cgroup had 12,288 MiB without swap.
Expanded answer limits were 1,000,000 rows and 512 MiB, with a 180 s
timeout. The [earlier integration study](crj-corpus-extensions-results.md)
used different builds and ordinary timing limits.

Of **660 assignments**, 627 matched independently computed HDT
bags. Thirty hit the engine memory limit. Three reached the client
deadline. There were no cgroup OOM kills, typed discrepancies
or count-only agreements. The 162 scheduled sessions used 165
process starts. Across the 330 corresponding Rust and HTTP slots,
313 produced two matching complete bags, 16 failed on both and one
completed only on HTTP. The jobs contain repeated observations
of the same eleven IDs.

Each timed policy starts four new processes across two mirrored
blocks. Every process receives the same query order and no explicit
warmup. Mirroring balances mean launch position within a block.
It leaves correlated process, OS and cache histories. The observed
clocks describe a same-boot sequence without a controlled cache reset.

Request-level cgroup I/O observations were available on every
attempt. The initial embedded bridge diagnostic incurred 1,306,624
bytes of reads. All other jobs reported zero, with no observed major
faults across the ten jobs. Those counters exclude launches. They
cannot establish that the working set was fully resident.

## Interpreting the timing tables

Rust uses the embedded IDs clock. HTTP uses the client exchange
including the body. The HDT column counts complete matches to the
independently evaluated typed bags. We report nearest-rank percentiles
on each indicated arm's complete requests. With four or twelve such
observations, both p95 and p99 are the sample maximum. Exchanges per
second divide those observations by their summed request wall time.
This excludes server launches and does not measure concurrent capacity.
Peak MiB is the largest worker cgroup high-water mark across all assigned
requests, including failures.

Each paired ratio divides the control's median clock by the treatment's
median in the same block, then takes the geometric mean over IDs complete
on both sides in every repetition. A value above one favors treatment.
A faster ID has a lower treatment median of block medians. The final
columns give the range after retaining one whole launch per arm and
after omitting one query, respectively. These perturbations measure
sensitivity. They do not give confidence intervals. A dash marks an
undefined quantity. The [full tables](../bench/results/crj-corpus/v3/tables.md)
retain all pairs with no common completions.

## A bridge completes `c2rpqs/217`

| Interface | Arm | HDT | p50 ms | p95 ms | p99 ms | Exchanges/s | Peak MiB |
|---|---|---|---|---|---|---|---|
| Rust | main | 0/4 | — | — | — | — | 3,552.2 |
| Rust | disabled | 0/4 | — | — | — | — | 3,558.7 |
| Rust | integrated | 0/4 | — | — | — | — | 3,516.8 |
| Rust | bridge-scalar | 4/4 | 76.213 | 86.646 | 86.646 | 12.208 | 1,174.3 |
| Rust | bridge-bits | 4/4 | 73.483 | 77.188 | 77.188 | 13.018 | 1,163.2 |
| Rust | extended | 4/4 | 75.141 | 79.947 | 79.947 | 12.629 | 1,165.2 |
| HTTP | main | 0/4 | — | — | — | — | 3,525.2 |
| HTTP | disabled | 0/4 | — | — | — | — | 3,514.7 |
| HTTP | integrated | 0/4 | — | — | — | — | 3,538.6 |
| HTTP | bridge-scalar | 4/4 | 80.661 | 86.305 | 86.305 | 12.085 | 1,164.4 |
| HTTP | bridge-bits | 4/4 | 77.056 | 83.504 | 83.504 | 12.571 | 1,163.8 |
| HTTP | extended | 4/4 | 76.158 | 79.563 | 79.563 | 12.854 | 1,168.3 |

Main, the disabled candidate and the earlier integrated arm each
hit the query memory limit in **all four** timed requests per
interface. Each of the three bridge policies produced all 183 rows
on every attempt. There is no common completed observation for
an integrated versus extended latency ratio. The largest charged
peak for any of the three bridge policies was 1,174.3 MiB. The
smallest of the other three policies' worker maxima was 3,514.7 MiB.

The [anchored bridge](crj-bridges.md) changes how the two closures
interact with the intervening joins. Scalar dispatch processes one
seed at a time. The bit mask can group 64. Extended enables these masks
together with the earlier integrated policies. The integrated/extended
comparison holds the other switches fixed.

Scalar and batched dispatch each processed 10,651 seeds and visited
**54,833 edges**. Batching reduced list openings from 21,685 to 21,682
and probes from 31,442 to 31,437. The extended policy reproduced
the batched counts. Both interfaces agreed on every counter. The
[synthetic anchored queries](crj-bridges.md) saved 71,296 edge visits
through batching. They deliberately share frontiers. This WDBench
case supplies no such edge saving. Scalar dispatch alone already
cleared its memory failure.

| Interface | Control/treatment | Block 0 | Block 1 | Faster IDs | One launch | Drop one ID |
|---|---|---|---|---|---|---|
| Rust | bridge-scalar/bridge-bits | 1.062 | 1.074 | 1 | 0.973–1.179 | — |
| Rust | bridge-bits/extended | 0.962 | 0.976 | 0 | 0.919–1.038 | — |
| HTTP | bridge-scalar/bridge-bits | 1.094 | 0.988 | 1 | 0.933–1.121 | — |
| HTTP | bridge-bits/extended | 1.037 | 1.009 | 1 | 0.968–1.063 | — |

The Rust ratios suggest a small batching benefit, but one of the
two HTTP blocks reversed it. Both interfaces admit an individual
launch pairing that favors scalar dispatch. Combining the batched
bridge with the other integrated policies also regressed in both Rust
blocks. Our one observed ID gives no evidence of a reliable marginal
batching gain.

We separately charged the 180 s horizon to a failed request and
the smaller of its exchange wall time and the horizon to a typed
success. The [startup sensitivity model](crj-corpus-extensions.md#which-shorter-deadlines-change-the-conclusion)
allocates a budget for all unobserved job time to the first requests
of launched processes. Even assigning that entire budget against
extended, it saved at least 596.74 s for Rust and 594.12 s for HTTP
over the four assignments versus integrated. This is a **failure
penalty**, far larger than the observed wall savings of 10.52 s
and 10.16 s. Reweighting the same attempts gives a strict extended
advantage on both interfaces for every horizon from 31.469 s through
180 s. This calculation holds outcomes fixed.

## Repeated endpoint demands

The [domain producer](crj-endpoint-domains.md) keeps repeated bindings
while sharing decisions on endpoint pairs. The masks and scalar control
use the same column representation. The scalar variant submits every
occurrence to the existing decision table. The mask submits each
distinct endpoint pair once, in first-use order.

| ID | Candidate occurrences | Distinct pairs | Emitted | Edges | Traversal events |
|---|---:|---:|---:|---:|---:|
| `c2rpqs/133` | 3,090,498 | 532 | 234 | 1,925 | 3,438 |
| `c2rpqs/132` | 2,969,038 | 494 | 198 | 1,908 | 3,400 |
| `c2rpqs/129` | 2,903,812 | 483 | 189 | 1,907 | 3,396 |
| Total | 8,963,348 | 1,509 | 621 | 5,740 | 10,234 |

The mask reduced calls into the decision table by **5,940×**.
Ordinary meeting, its filtered variant and both producer policies
delivered exactly the same number of traversal events. Both producer
variants reserved 36,078,522 bytes per query for a domain of width 114.
The peak recorded **inside the traversal** fell from 173,549,952
bytes for ordinary meeting to 95,744 bytes with the filter, scalar
producer or mask. The traversal meter excludes the producer reservation
and other parts of execution. The process tree totals below include
startup, page cache and answer handling.

| Interface | Arm | HDT | p50 ms | p95 ms | p99 ms | Exchanges/s | Peak MiB |
|---|---|---|---|---|---|---|---|
| Rust | main | 12/12 | 10,179.920 | 11,103.742 | 11,103.742 | 0.096 | 1,948.1 |
| Rust | disabled | 12/12 | 10,218.230 | 11,045.244 | 11,045.244 | 0.096 | 1,929.9 |
| Rust | meeting | 12/12 | 906.167 | 1,109.149 | 1,109.149 | 1.036 | 1,917.2 |
| Rust | meeting_filter | 12/12 | 834.802 | 1,055.205 | 1,055.205 | 1.115 | 1,922.9 |
| Rust | domain-scalar | 12/12 | 681.903 | 766.950 | 766.950 | 1.452 | 1,290.0 |
| Rust | domain-bits | 12/12 | 630.251 | 680.897 | 680.897 | 1.564 | 1,290.2 |
| HTTP | main | 12/12 | 10,456.230 | 11,686.498 | 11,686.498 | 0.093 | 1,893.2 |
| HTTP | disabled | 12/12 | 10,414.362 | 11,175.680 | 11,175.680 | 0.095 | 1,942.9 |
| HTTP | meeting | 12/12 | 985.634 | 1,188.702 | 1,188.702 | 0.976 | 1,923.7 |
| HTTP | meeting_filter | 12/12 | 903.115 | 1,170.771 | 1,170.771 | 1.063 | 1,913.2 |
| HTTP | domain-scalar | 12/12 | 713.291 | 796.430 | 796.430 | 1.392 | 1,295.5 |
| HTTP | domain-bits | 12/12 | 648.422 | 719.874 | 719.874 | 1.503 | 1,294.6 |

| Interface | Control/treatment | Block 0 | Block 1 | Faster IDs | One launch | Drop one ID |
|---|---|---|---|---|---|---|
| Rust | main/disabled | 1.003 | 0.995 | 2 | 0.991–1.006 | 0.994–1.006 |
| Rust | disabled/meeting | 10.929 | 10.814 | 3 | 10.743–10.984 | 10.247–11.680 |
| Rust | meeting/meeting_filter | 1.060 | 1.094 | 3 | 1.041–1.109 | 1.046–1.097 |
| Rust | meeting_filter/domain-scalar | 1.297 | 1.306 | 3 | 1.253–1.362 | 1.173–1.383 |
| Rust | domain-scalar/domain-bits | 1.061 | 1.094 | 3 | 1.034–1.141 | 1.043–1.103 |
| Rust | main/domain-bits | 15.985 | 16.823 | 3 | 15.773–17.022 | 15.792–17.114 |
| HTTP | main/disabled | 1.015 | 1.013 | 3 | 0.982–1.045 | 1.003–1.028 |
| HTTP | disabled/meeting | 10.444 | 10.235 | 3 | 9.962–10.528 | 9.677–11.103 |
| HTTP | meeting/meeting_filter | 1.035 | 1.152 | 3 | 1.000–1.190 | 1.026–1.163 |
| HTTP | meeting_filter/domain-scalar | 1.346 | 1.266 | 3 | 1.208–1.393 | 1.154–1.445 |
| HTTP | domain-scalar/domain-bits | 1.071 | 1.088 | 3 | 1.041–1.136 | 1.048–1.108 |
| HTTP | main/domain-bits | 15.822 | 16.455 | 3 | 15.598–16.995 | 15.527–16.612 |

Most of the effect emerged before introducing a new producer. The
same-binary move from disabled to meeting alone gave 10.24–10.93×
over the four paired block estimates. All three IDs got faster
again under the scalar producer compared with the filtered meeting
control, then under the mask compared with scalar. The latter saved
0.589 s of Rust exchange time and 0.636 s of HTTP exchange time
in total across twelve attempts each. Every single-launch comparison
for scalar versus mask favored the mask. Their cgroup high-water
marks differed by less than 1 MiB on each interface. Reducing
**probe count** by almost four orders of magnitude left most
end-to-end work intact.

The unrelated main versus disabled comparison also moved. One Rust
ID regressed by 57.28 ms and the second block favored main. The two
HTTP blocks favored disabled, with a reversal under single-launch
sensitivity. These controls caution against interpreting small
differences in isolation.

Even the large main versus mask latency ratio concerns exchanges.
At the 180 s horizon, allowing the entire job overhead budget on
first requests puts the total wait difference, mask minus main,
in [−240.88, 6.15] s for Rust and [−247.00, 5.58] s for HTTP, rounded
to two decimals. Both intervals include zero. With a 1 s horizon
the mask has a strict restricted-wait advantage over main on both
interfaces for every such allocation. Charging the whole horizon
to incomplete calls is a choice of loss function. Here, every call
completed and the uncertainty is in the unmeasured startup costs.

## Scheduling costs

These ten-query jobs replay 21 choices once on each interface. They
collect detailed counters. Wall time with this instrumentation cannot
isolate the speed of a policy change. The [diagnostic tables](../bench/results/crj-corpus/v3/tables.md)
list edge visits, list seeks, rounds, probe time, scheduler time after
subtracting probe time, and tracked CRJ memory. An absent traversal
meter is not a zero-cost proof.

On each interface each of the nineteen opt-in arms completed all
ten HDT checks. Each processed 27,227,058 candidate rows with
416,443 distinct pairs summed over queries. Every opt-in work trace
agreed across interfaces after removing timing and memory observations.

The **control outcomes differed**. On `c2rpqs/143` both main runs
and the disabled Rust run reached the 182 s client deadline. The
disabled HTTP run completed in 179.453 s, matching all 709,993 rows.
These are three unobserved completion times. A ratio based on the
deadline would be misleading. The earlier expanded runs used different
binaries and also placed this case near the deadline.

| Meeting policy | Deliveries | Edge visits | Physical seeks | Rust probe ms | Rust scheduler ms | HTTP probe ms | HTTP scheduler ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Ordinary | 666,578 | 413,589 | 666,578 | 319.77 | 290.31 | 313.55 | 307.70 |
| Defer by degree | 657,415 | 409,659 | 657,415 | 364.48 | 316.57 | 344.14 | 297.72 |
| Memo | 666,578 | 413,589 | 217,989 | 155.32 | 321.46 | 157.40 | 332.73 |
| Union | 602,923 | 339,527 | 70,890 | 117.16 | 275.32 | 125.96 | 299.92 |
| Seal | 571,694 | 322,721 | 70,890 | 118.23 | 328.65 | 113.85 | 314.31 |

Delaying one side by degree marked 17,444 events and repaid 8,281.
The remaining 9,163 cut deliveries by 1.37% while measured probe time
rose on both interfaces. Memoization preserved deliveries and cut seeks.
Union changed both. Adding sealing cut another 31,229 deliveries at
the same number of purchases. Relative to ordinary meeting, seal saved
14.23% of deliveries, 21.97% of edge visits and 89.37% of seeks.
Its measured scheduler time rose on **both** interfaces. Every value
in the timing columns is a sum over one instrumented pass.

Which policy minimizes work depends on the objective. Weight 4
meeting delivered 569,530 events, the fewest. Weight 16 meeting
visited 321,295 edges, the fewest. Seal and union meeting tied at
70,890 seeks. The [held-out transfer and ties](crj-corpus-price-risk.md#wdbench-results)
show that choosing one synthetic minimizer can leave material savings
unrealized despite a perfect fit on held-out scales. The exact mixed
prefix optimum remains below even the best ordinary policy at the
three measured prices.

A posting price is a work model. It need not track memory bandwidth,
locality or latency. The [frozen transfer](crj-corpus-price-risk.md)
evaluates measured alternatives. A [separate comparison](crj-corpus-price-offline.md)
uses exact offline min-cuts, with narrower eligibility. These studies
answer different questions. Neither is a reason to turn on an
experimental schedule by default.
