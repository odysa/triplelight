# When compressed source caching can reduce both reads and bytes

The [native grant experiment](packed-budget-native-evaluation.md)
found that repeating a compressed scan can reread bytes already held
by the cursor. Reserving space for those bytes also reduces the
buffer available to group adjacent reads. On a frozen WDBench
physical workload this creates a **finite range of useful grants**.

* A resident interval confined to common interior frames can never
  strictly improve both read count and bytes at any of the 234,718
  universally admitted integer grants.
* Allowing complete compressed boundary frames makes strict improvement
  possible at exactly **3,969 through 28,147 B** with decoded boundary
  replay disabled. Requiring a complete common span ends the range
  earlier, at 23,579 B.
* If the read count may stay equal, the qualifying grants split into
  two intervals. At 32 KiB the best call count with positive savings
  and decoded boundary replay disabled exceeds the baseline. Reserving 39,881 B can again break even.
* With decoded boundary replay and interior-only residency, no strict
  gain is guaranteed. The rank evidence leaves 47,090 grants unresolved.

These are conditional results for a static model on **170 complete
mandatory groups** from the [frozen screen](packed-source-fences.md).
They concern complete scans of the source posting. They do not
measure native execution, actual WDBench routing or elapsed latency.
The resident-fragment reader is a proposal. No new store reads
were needed to compute these results.

## What changed

```mermaid
flowchart LR
    subgraph Prior
        A[Forced posting span] --> B[Full owner credit]
        B --> C[Group consecutive frames]
    end
    subgraph Model
        D[Same scan and order] --> E[Reserve R for all keys]
        E --> F[Fund largest remaining source cap]
        F --> G{Resident hit?}
        G -->|No| H[Scan and optionally copy one interval]
        G -->|Yes| I[Group uncovered prefix]
        I --> J[Reuse exact intersecting frames]
        J --> K[Group uncovered suffix]
    end
```

The [protocol](packed-core-protocol.md) froze the population and
search before computing placements. The 170 groups have 220
baseline grouped source reads under the [one-frame floor](packed-budget-evaluation.md).
All 170 have nonuniform widths in their compulsory span. Thirty
source keys repeat, including 16 used twice, five used three times,
four used four times, four used six times and one used 18 times.
Three repeated keys have different compulsory spans across requests.
Every group is visited once in the existing corpus order, excluding
alternative subplans.

Prepay `R` from the 589,048 B local owner balance for the entire
schedule, including scans preceding any useful hit. The maximum
reservation guaranteeing admission of all requests is 234,717 B.
At 256 KiB, 144 requests certainly decline, 23 certainly fit and
three remain uncertain. This point remains in the receipt but
cannot support the same complete schedule.

Each repeated key can retain one continuous run of whole V5 frames
after its first completed use. An entry consumes its exact aligned
payload plus a modeled 176 B metadata allowance. There are at most
30 entries, below the 32-slot limit. Every feasible charge is below
the half-owner cap. The model has no evictions, refill, peer borrowing
or cross-key sharing.

## Correctness and uncertainty

For each request let `E` denote the compulsory enclosing span from
the sparse rank proof, `I` the same span with both endpoint frames
removed and `U` the full posting. With boundary replay disabled the
actual demand `J` satisfies `E ⊆ J ⊆ U`. Optional decoded edge hits
weaken the lower bound to `I`. We compare four models.

| Name | Legal interval on the first completed scan | Minimum later demand |
|---|---|---|
| Interior | Common intersection of all `I` | `E` |
| Enclosing | Common intersection of all `E` | `E` |
| First | First `E` alone | `E` |
| Edges | Common intersection of all `I` | `I` |

The fixed control takes a chosen key's entire legal interval. The
partial variant may choose any nonempty subinterval on frame
boundaries. In First, some later requests may use only a prefix,
suffix or interior portion of the stored frames, or none.

A deployment must identify the exact immutable index generation and
frame interval. The initial eligible demand already contains every
frame to retain. Copy those complete checked bytes without overread.
Publish only after success. On a hit, intersect with the requested
frames, reapply checksum and format validation, then apply the exact
prefix and rank bounds for that invocation. A boundary frame can
contain other postings. It is never itself a certificate of membership.
Read and process the left residual, intersecting frames and right
residual in order. This visits each requested frame once and preserves
the normal order of IDs. Never substitute unvalidated rows on
cancellation, failed verification or an identity mismatch.

For a fixed placement, saved bytes are monotone in the requested
span. The required calls after removing a fixed interval are also
monotone, since each residual can only grow when demand expands.
The largest affordable source cap minimizes the number of groups
on each contiguous residual by the existing greedy partition proof.
No group bridges the resident interval. Take the same boundary hints
in both arms and exclude retries, target reads and discovery.

For the guaranteed test count calls on `U` with the smallest possible
cap, and credit saved bytes only on the compulsory demand. For the
optimistic relaxation count calls on the compulsory demand with
the largest possible cap, and allow saved bytes through `U`. The
[prior directory transfer](packed-budget-evaluation.md) gives both
cap bounds and coincident baseline counts of 220. Hence a successful
guaranteed placement works at every compatible clipping. Failure
even in the relaxation excludes every placement in this model.
Separate favorable endpoints may be unattainable together.

## Exact charge frontier

For one key choose a retained interval `[a,b)`. The first call stays
intact. On later calls let `L(a)` be the sum of left residual group
counts and `T(b)` the sum of right counts, clipping each residual
to that particular request. If the later calls would have used `N`
groups, the reduction is

```text
N − L(a) − T(b).
```

These two functions are integer staircases. Forward greedy segments
increase `L` immediately after each segment start. Reverse greedy
segments decrease `T` at each segment end. Each pair of constant
endpoint ranges therefore has a fixed reduction. This holds with
nonuniform frame widths and different caps at different uses.

Within such a pair, the least expensive positive-width interval uses
the latest legal start and earliest legal end if their ranges are
separate and ordered. If they overlap, the narrowest legal single
frame is optimal, found by a range minimum on actual frame widths.
To insist on a saving in a visible demand `[s,t)` additionally
require `a < t` and `b > s`. Take the minimum over the union of
visible demands. This gives an unrestricted minimum and a minimum
with positive byte savings for each read reduction. Some call
reductions are negative. Removing a middle interval can cost an
extra read on every reuse.

A multiple-choice dynamic program combines one interval or no
interval per key. A state stores the least charge for a total call
reduction and one bit indicating **any** guaranteed byte saving.
Discarding a larger charge at unchanged state preserves feasibility
for every later key. Positive savings dominate zero at equal or
lower charge. The state count is bounded by the attainable integer
call range. If `P` and `Q` are the counts of left and right
staircase ranges, there are at most `PQ` endpoint pairs for a key,
independent of the number of subsets of its frames. This is an
application of greedy grouping, range minima and multiple-choice
knapsack. The reported byte savings belong to minimum-charge
witnesses for selected call counts. Maximizing saved bytes is a
different objective.

Increasing `R` leaves every placement's charge unchanged while
reducing or preserving each available read cap. Its residual count
cannot decrease. Thus the minimum required charge `M(R)` to reach a
specific call bound is nondecreasing. Feasibility `M(R) ≤ R` need
not be monotone. For `a ≤ R ≤ b`, a guaranteed `M(b) ≤ a` admits
the whole range. An optimistic `M(a) > b` excludes it. Otherwise
subdivide unless both envelopes certify ambiguity throughout.
A separate checker interpolates from adjacent sampled bounds and
checks every integer explicitly.

## Witnesses and failures

The table gives conservative call counts and lower bounds on saved bytes
for the partial Enclosing model. The first column is the prepaid
reserve. Any unspent portion remains reserved. The baseline has 220
calls with no reservation. The second column isolates the effect of
reduced grouping capacity before caching.

| Reserved B | No hits | Fixed interval calls | Partial calls | Witness B charged | B saved at least |
|---:|---:|---:|---:|---:|---:|
| 491 | 220 | No hit | 220 | 491 | 945 |
| 3,969 | 220 | 219 | 219 | 3,969 | 3,793 |
| 23,579 | 224 | 217 | 217 | 20,098 | 60,526 |
| 23,580 | 230 | 223 | 218 | 20,781 | 63,061 |
| 28,147 | 230 | 222 | 219 | 28,099 | 122,683 |
| 28,148 | 230 | 222 | 220 | 24,428 | 120,380 |
| 32,768 | 230 | 221 | 221 | 32,737 | 72,813 |
| 39,881 | 230 | 220 | 220 | 39,881 | 79,781 |
| 65,536 | 247 | 234 | 234 | 60,074 | 139,832 |
| 131,072 | 298 | 278 | 276 | 128,287 | 385,888 |
| 196,608 | 546 | 508 | 495 | 196,588 | 768,917 |
| 234,717 | 3,384 | 3,134 | 3,060 | 234,665 | 1,742,975 |

When a tie in calls suffices, partial Enclosing qualifies for
491–29,924 and 39,881–43,961 B. Both endpoints are inclusive.
First gives identical qualification ranges. Its wider legal placements
can reduce the loss outside them. At 65,536 B two entries costing
60,882 B save at least 966,887 B with at most 229 calls. An optimistic
selection at the same charge and call count gives 968,322 B.
The two placements could differ. A large payload reduction
can still miss the read budget.

Interior alone qualifies for call ties at 491–12,443 B. Another 475
grants are ambiguous. Fixed Interior cannot even tie with a positive
saving. Edges leaves more uncertainty. Its partial strict comparison
excludes 187,628 grants and leaves the remaining 47,090 ambiguous.
Exact rank endpoints and matching boundary hit traces could resolve
some of that ambiguity. CPU time, memory copying, host page-cache
effects and the cost of predicting repeat intervals remain open.

## Verification

The [anonymous archive](../bench/results/vldb-packed-source-fences/cache.json.gz)
contains 592 distinct sets of per-key offers and 740 sampled grant
positions across four models. No model reached the 512-point cap.
The fixed input and model source were frozen at
`28787fe57abaeb002ad7c93dc41fa20f82a056b8`. The following offline
replay reconstructs the credit frontier by combining disjoint key
sets in a balanced tree and checks all integer grants. No graph is
needed.

```sh
p=bench/vldb/wdbench
a=bench/results/vldb-packed-source-fences/cache.json.gz
shasum -a 256 "$a"
python3 -B "$p/cache_replay.py" "$a" > cache-report.json
shasum -a 256 cache-report.json
python3 -B -m unittest discover -s "$p" -p test_frame_cache.py
python3 -B -m unittest discover -s "$p" -p test_cache_replay.py
```

* Archive SHA-256 `c63f48f67e044854e48e3bfbb5abd8e1ddaad771822032d4c5a53739e2888b61`
* Report SHA-256 `0ed14a8b0f2980680853e3f36302b65ce265df009eb3485714190deebc116c2e`

Regeneration needs the exact [routing inputs](../bench/results/wd-native-routing/README.md),
including the same four-order V5 physical snapshot.

```sh
python3 -B "$p/source_cache.py" "$WDBENCH" "$WDSTORE" new-cache.json.gz
python3 -B "$p/cache_check.py" "$WDBENCH" "$WDSTORE" new-cache.json.gz
python3 -B "$p/cache_replay.py" new-cache.json.gz > new-report.json
cmp cache-report.json new-report.json
```

The extraction and verification used one low-priority process at
a time with Python 3.14.5 on shared arm64 Darwin. The geometry
audit enumerated 7,070,758 legal starts in 6,512
distinct interval checks after memoization. Independent endpoint
recurrences verified the minimum charge of each offer class.
It checked 251,600 uncached requests and 2,960 offer-set uses.
The initial audit rejected a valid dominated zero-saving option
on a generated six-frame example. A 7 B visible option had the
same call reduction as an 8 B invisible option. The checker now
validates attainability separately from minimality, with the
counterexample retained in `test_frame_cache.py`. The recorded
physical transfer was unchanged.
