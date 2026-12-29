# Can a small pivot summary settle a row limit?

The six-flag summary settled **104 of 308** distinct pair decisions at 100,000 rows. It settled **13 of 32** whole queries. The two populations use different units. 30 pair intervals were points. Among 26 externally counted whole queries, 0 were points.

## Post-build cost

The completed attempt examined 8,604 predicates and retained 8,604 under a cap of 16,384. It visited 364,795,285 pivots. The SPO and OSP streams each contributed 1,253,567,798 triples. At most 716 directional features were touched at one pivot.

The incremental file took **1,299,113 bytes** (0.001036 bytes per triple). The dense moment slots took **158,607,360 bytes** (0.1265 bytes per triple). These describe separate storage costs.

| Stage | Supervisor s | Child user s | Child system s | Child RSS KiB | Input blocks | Output blocks |
| --- | --- | --- | --- | --- | --- | --- |
| Build | 111.154749 | 94.645528 | 15.320074 | 1,197,060 | 26,380,048 | 3,008 |
| Screen | 2.732909 | 1.057338 | 1.114845 | 1,186,864 | 1,635,128 | 80 |

| Stage | Trace interval | Duration ns |
| --- | --- | --- |
| Build | Open | 2,142,332,741 |
| Build | Census | 651,178,601 |
| Build | Moments | 108,294,335,412 |
| Build | Publish | 18,428,660 |
| Build | Report and flush | 1,898,394 |
| Build | Supervisor time outside trace | 46,575,035 |
| Screen | Open | 2,624,566,277 |
| Screen | Load | 32,754,157 |
| Screen | All pairs, manifest recheck and flush | 6,435,052 |
| Screen | Supervisor time outside trace | 69,153,979 |

Each child trace starts before cache setup and opening. The supervisor includes process launch, teardown and polling. The final screen interval includes request parsing and output. Dividing it by the pair count would give a batch average with no latency distribution.

| Cgroup observation | Cumulative peak bytes | Cumulative max events | New max events | Cumulative CPU µs |
| --- | --- | --- | --- | --- |
| Initial | 13,561,856 | 0 | 0 | 79,963 |
| After build | 12,884,901,888 | 658 | 658 | 111,462,303 |
| After screen | 12,884,901,888 | 917 | 259 | 113,666,439 |
| Final | 12,884,901,888 | 917 | 0 | 113,668,440 |

| Stage | Samples | At least 99% | At limit | Sampled peak bytes | Largest gap ms | Sampled directory peak bytes | Receipt bytes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Build | 2,201 | 404 | 1 | 12,884,901,888 | 51.844 | 910,426 | 1,600,321 |
| Screen | 54 | 32 | 0 | 12,884,643,840 | 50.802 | 1,634,519 | 1,636,440 |

The cgroup reached **12 GiB** during the build. Its peak persisted into the screen. Build and screen child RSS peaks were 1.142 and 1.132 GiB. Subtracting RSS from the group peak cannot isolate file cache. The max counter records pressure at the hard limit. The differences span supervisor checkpoints, so they include other activity in the group. Swap peak, low, high, OOM, OOM-kill, group-kill and CPU-throttled time stayed zero. Sample counts are observations and provide no continuous duration at the limit.

The directory sums logical sizes including logs. The build samples missed even the full published file. Receipts include subsequent evidence files. The temporary-space high-water mark is unknown.

## WDBench scope

| Family | Requests | Contain pair | Occurrences | Whole |
| --- | --- | --- | --- | --- |
| Single BGP | 280 | 0 | 0 | 0 |
| Multiple BGP | 681 | 189 | 377 | 32 |
| OPTIONAL | 498 | 68 | 191 | 0 |
| Path | 660 | 0 | 0 | 0 |
| Conjunctive path | 539 | 99 | 201 | 0 |
| Total | 2,658 | 356 | 769 | 32 |

356 of 2,658 requests (13.4%) contain an eligible free pair. 32 (1.2%) qualify in full. The 769 occurrences split into 583 outgoing stars, 149 chains and 37 incoming stars. The panel covers 146 distinct predicates. 41 occurrences and 26 distinct pairs repeat the same directional arm. Both predicates were retained for 305 pairs.

The private screen accepted 26 exact count checks and 6 threshold-only checks. Of 25 known above the cap, 10 were certified. Of 7 within it, 3 were certified. The other 19 intervals straddled the cap. A compatible upper endpoint on a threshold-only case leaves its exact length unknown.

## Mask prefixes

Only the last row was built. Earlier rows fold the same directional moments. Cells count occupied roles and flag combinations. Entries count nonempty directional moments. Narrower counts pairs improved over the preceding row. Whole counts certified decisions. Reference width sums widths for the externally counted whole queries.

| Bits | Cells | Entries | Slot bytes | File bytes | Narrower | Within | Above | Open zero | Shifted | Width sum | Whole | Reference width |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 3 | 25,467 | 2,478,240 | 748,985 | 0 | 45 | 40 | 261 | 35 | 10,144,051,635,204 | 12 | 748,632,777 |
| 1 | 5 | 26,636 | 4,956,480 | 777,065 | 159 | 45 | 44 | 255 | 38 | 10,142,933,966,956 | 12 | 744,932,167 |
| 2 | 8 | 28,990 | 9,912,960 | 833,609 | 207 | 45 | 44 | 251 | 41 | 10,140,793,023,064 | 12 | 698,279,313 |
| 3 | 14 | 32,169 | 19,825,920 | 910,001 | 211 | 45 | 44 | 251 | 42 | 10,136,609,346,740 | 12 | 692,914,515 |
| 4 | 15 | 33,769 | 39,651,840 | 948,593 | 0 | 45 | 44 | 251 | 42 | 10,136,609,346,740 | 12 | 692,914,515 |
| 5 | 26 | 40,269 | 79,303,680 | 1,104,977 | 242 | 46 | 53 | 247 | 48 | 5,519,552,793,670 | 13 | 670,437,483 |
| 6 | 46 | 48,326 | 158,607,360 | 1,299,113 | 243 | 51 | 53 | 246 | 48 | 5,132,769,506,137 | 13 | 664,522,185 |

All prefixes produced 30 points. The fourth flag improved no pair. The last flag narrowed 243 pairs and settled 5 more pair decisions, with no additional whole decision. The total width fell 49.40% from role-only to six flags. A width sum weights the widest intervals heavily.

## Exploratory flag selection

Each row ranges over every subset of the six available flags at that budget. The prefix uses the original feature order. Decisions sum the within and above columns.

| Bits | Choices | Prefix decisions | Fewest | Most | Match all decisions | Minimum width sum |
| --- | --- | --- | --- | --- | --- | --- |
| 0 | 1 | 85 | 85 | 85 | 0 | 10,144,051,635,204 |
| 1 | 6 | 89 | 85 | 96 | 0 | 5,526,684,168,330 |
| 2 | 15 | 89 | 89 | 104 | 1 | 5,139,365,424,251 |
| 3 | 20 | 89 | 89 | 104 | 4 | 5,135,350,948,440 |
| 4 | 15 | 89 | 89 | 104 | 6 | 5,133,892,237,405 |
| 5 | 6 | 99 | 97 | 104 | 4 | 5,132,769,506,137 |
| 6 | 1 | 104 | 104 | 104 | 1 | 5,132,769,506,137 |

Exactly 16 subsets match all 104 decisions. All and only those retaining the final two outbound flags do so. Each refined interval lies inside its parent. A resolved category therefore persists, so equal decision counts here imply the same resolved pairs and sides. This also preserves the whole decisions.

Retaining only those flags projects to **9,912,960 slot bytes** (1/16 of the full allocation) and 1,045,625 file bytes under the same record arithmetic. 233 intervals widen. Summed width across the panel increases by 0.129% over six flags. Dropping only the fourth flag preserves every interval. Both findings use this panel for selection and evaluation. A nonprefix build would need a way to communicate the flag set.

Certified decision count is monotone here, yet 6 of 240 elementary comparisons violate diminishing returns. Adding the second flag to the first changes the count from 89 to 89. If the sixth flag is also present, adding the second changes it from 96 to 97. This rules out a general submodularity guarantee for this objective. It leaves the performance of greedy selection open.

## Exploratory bound composition

All alternatives use the same six-flag moments and keep the repeated-arm and absence rules. Narrower counts pairs strictly improved by the per-cell intersection relative to the named alternative.

| Method | Within | Above | Points | Open zero | Shifted | Width sum | Narrower |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Packing | 48 | 53 | 30 | 246 | 45 | 12,296,249,443,925 | 124 |
| Centered | 30 | 40 | 30 | 259 | 40 | 5,248,185,491,814 | 276 |
| Intersect after summation | 50 | 53 | 30 | 246 | 48 | 5,145,733,089,838 | 122 |
| Intersect per cell | 51 | 53 | 30 | 246 | 48 | 5,132,769,506,137 | 0 |

Intersecting per cell settles 104 decisions, compared with 103 after summation. The aggregate width and decision metrics rank the two individual bounds differently.

## Synthetic control

Across 14 generated graphs, all 55 sidecars matched the independent expected bytes. All 9,937 interval rows matched their model endpoints and contained the independent count. 773 rows repeated an arm and 6,293 were points. The fold replay checked 38,938 projected rows over 222 depth/configuration combinations, including each original depth. These checks reuse the same fixtures.

The 151 commands include 138 successes and 13 expected refusals. Refusals covered two publication attempts, two oversized configurations, four malformed requests, four damaged files and one snapshot substitution. No unexpected synthetic failure was recorded.
