# Forced flank counts for compressed positional reads

On the 48 ordinary [native opening geometries](packed-pressure-native-evaluation.md),
an exact replacement for repeated six-count trials needs **16,270
directory comparisons instead of 95,539**. It reproduces all the earlier
capacity optima at the original 452 calls and 84 vector descriptors.
Allowing an aligned byte array to hold the active view table also
eliminates both 48 B funding gaps in the adverse controls. Applying this
placement everywhere raises the projected whole-sequence heap maximum
by 48 B. These are offline costs. No arena code was added to the engine.

This [registered study](packed-flank-protocol.md) uses the same
V5 geometry and paid histories as earlier work. The novelty claim here
is narrow. Longest-prefix grouping and binary search are conventional.
The contribution is the reduction of the simultaneous call, descriptor
and reusable-capacity constraints to two outward regions and a test of
their contact with the retained interval.

```mermaid
flowchart LR
    subgraph Earlier
        B[Try a table and capacity] --> D[Repeat six counts]
        D --> B
    end
    subgraph Proposed
        C[Price boundary cuts once] --> P[Fix left, right and held piece counts]
        P --> I[Pack both sides inward]
        I --> K[Test only the remaining boundary pieces]
        K -->|Skip stable cuts| I
        K --> Q[Minimum local capacity]
        Q --> S[Distinct table]
        Q --> A[Reused aligned array]
    end
```

## The reduction

Keep the [previous grouping assumptions](packed-alignment-evaluation.md).
The contiguous physical request is `L K R`. Retain complete frames in
`K` and submit each frame in order exactly once. Physical groups have
positive width at most `C`. A scalar group uses a direct positional
read. A mixed group uses two or three 16 B vector descriptors, one
per contiguous destination piece. Either outside region may be empty.

Write `l,k,r` for the minimum scalar call counts for the three
regions separately, `m` for the whole request and `b≥m` for a
call allowance. Among partitions within `b` minimize descriptors
first, calls second, then capacity. Let the first two optima be
`d,c`. The earlier six counts determine them. This ordering matters.
The extra-call arm here can retain more memory than an arm that
minimizes memory first.

**Forced pieces.** Cut every crossing at the region boundary. The
left and right piece counts are exactly `l,r` in every optimum for
the first two criteria. The held count is `h = c + g − l − r`, where
`g` is zero for `d=0`, one for `d=2` and two for `d=3,4`.

* With no crossing, minimal calls force all three individual minima.
* With one crossing, the scalar sum `l+k+r` exceeds `b` and is at most
  `c+1` by subdivision. Since `c≤b`, the subdivided sum is tight.
* With two crossings, forcing either boundary is too expensive.
  Otherwise a partition with at most two descriptors would fit.
  After cutting just the left boundary, more than `l` left pieces
  could be repacked into `l` calls, restoring the original allowance
  and forcing that boundary. This contradicts optimality. Apply the
  same argument on the right. Both crossings touch one held piece
  when `d=3`, and separate pieces when `d=4`.

**Trial capacity.** Price two layouts. With a distinct table, test a
temporary allowance `q` and add the maximum table `V` at the end.
With an arena, test a total allowance `q` and charge `V` to the
temporary bytes on each mixed call. Write `u=0` or `u=V` respectively.
For `d=0,2,3,4` the values of `V` are `0,32,48,32`.

Pack the first `l−1` left groups greedily from the outside towards
`K`, with limit `min(C,q)`. Do the same in reverse for `r−1` right
groups. If a nonempty step cannot move, the trial fails. Let `x,y`
be the remaining outside widths, with zero for an absent region.
These are the smallest possible boundary widths since greedy covers
at least as much as any other packing with the same number of calls.
A region cannot be exhausted early because its count was minimal
at the physical cap. Shortening either residual only makes its
contact with the retained interval easier.

| Descriptors | Remaining feasibility conditions |
|---:|---|
| 0 | `max(x,y) ≤ q` |
| 2 | Join on an eligible side. For a left join require `x+u ≤ q`, `y ≤ q` and `x + first(K) ≤ C`. Reflect for a right join. |
| 3 | `x+y+u ≤ q` and `x+width(K)+y ≤ C` |
| 4 | `max(x,y)+u ≤ q` and `K` can use `h` held pieces with first and last caps `C−x,C−y` |

The one-sided test uses the smallest possible first held piece,
obtained by grouping `K` backward for `k−1` pieces. Evaluate the
reflected case with forward grouping. Only boundaries affordable
in the original six counts can qualify. In the four-descriptor
test, greedily take the first `h−1` held pieces, with the reduced
first cap, then test the residual against the reduced last cap.
Consuming all of `K` before that last piece would allow the right
boundary to be forced within `c`, contradicting the two compulsory
crossings. These constructions prove sufficiency. Greedy dominance
and the forced piece counts prove necessity.

**Skipping repeated cuts.** Feasibility is monotone in `q`.
When each outside region has at most one piece its residual is
fixed, so compute the optimum immediately. Otherwise begin with
the larger outside mean rounded up as a lower bound and the cost
of the physical greedy contacts as an upper bound. On a feasible
trial replace the upper bound by the maximum actually needed.
On failure, the greedy pieces cannot change before some step can
include the next frame. Until then the residual widths are fixed.
Advance to the smaller of the next such threshold and the required
residual price, using the former alone for a physical contact
failure. A step unable to include its first frame has that frame's
width as its threshold. Capping the advance at the known feasible
upper bound is safe.

This retains the binary-search worst case
`O((m+1) log(C+49) log(N+1))` with constant auxiliary state over
`N` frame offsets. It avoids repeated counts of every joint interval.
The probe counter includes the six initial prices, full-span shortcut
tests, binary search comparisons, next-cut tests and contact searches.
It excludes fixed arithmetic and execution. The earlier opening
meter's 98,411 comparisons include new assembly jumps. Subtract
2,872 such comparisons for the planning-only comparison.

## Placement and its limits

In the earlier worker the table lives separately from the heap array.
Here the alternative is a single suitably aligned arena. Mixed calls
use its head for the table and the remaining bytes for compact
temporary payload. Scalar reads may overwrite that head **only after**
completion. Partial returns keep the table live. In a concrete program
this requires valid alignment, exclusive lifetimes and the ability to
represent the caller table inside the allocation. Those implementation
conditions remain untested.

Let `T` be the smallest possible maximum temporary payload and `A`
the smallest arena under the same first two objectives. Then
`T ≤ A ≤ T+V`. The distinct layout reserves `T+V` locally and requests
`T` from the heap. The arena reserves and requests `A`. It may improve
the local reservation and increase requested heap simultaneously.
These are logical charges, excluding allocator rounding and the larger
query budget.

If every mixed call bypasses at least `V` bytes straight into `K`,
then each has temporary bytes plus table at most `C`. Scalar groups
already fit. This proves `A≤C`. A complete V5 triple frame supplies
at least 59 B. A short final frame can break the argument. With
eight 795 B temporary frames followed by a retained 27 B partial frame
and `C=6,387`, one call requires 6,392 B even in the arena. Allowing
two scalar reads lowers the requirement to 6,360 B. This is an
arithmetic boundary witness.

## Native controls, repriced

The earlier ordered digests and reader counters were verified first.
The following comparisons hold all earlier physical requests fixed
apart from explicitly priced extra-call alternatives.

| Ordinary controls | Earlier comparisons | New comparisons |
|---|---:|---:|
| Descriptor-optimal openings | 95,539 | 16,270 |
| Exact replay at minimum calls | 26,441 | 13,960 |
| Simple replay sizing | 2,449 | 2,815 |

The simple counter includes a whole-span test per nonempty range
where the earlier meter charged only binary searches. This regression
in metered work is preserved. It gives no CPU ranking. Sizing to the
largest original missing group still gives 3,351,657 B over 240
ordinary replays, compared with 3,095,815 B at the exact optimum,
both using 576 reads. These replay figures count the temporary array.
The earlier replay wrapper also keeps one 16 B caller view on paths
that issue a read. A separate admission test must include that view
or use the direct scalar mechanism already used on opening. A funded
opening does not establish that the earlier replay wrapper also fits.

The arena lowers the local opening sum from 1,859,968 to 1,859,456 B.
It increases projected opening heap in 18 of 48 cases and complete
sequence peak in 16. With the original decoder lifetime, applying
the arena everywhere raises the largest peak from 172,673 to
172,721 B. Both adverse cases fall from a required 8,431 B to
8,383 B locally. This recovers the original grant. The projected
whole-sequence maximum stays 8,826 B, the same as the earlier
multiple-phase fallback.

## Frozen WDBench histories

The [alignment evidence](packed-alignment-evaluation.md) defines
5,684 distinct keys with 54,870 occurrences across two orders and
many policies. These are reused conditional paid openings. They
are neither independent query measurements nor evidence of a new
cache policy executing in production. Retain the full-demand call
allowance for both the full and compulsory demands. Bound the local
grant by the smaller of the earlier physical cap and full demand
width. This test concerns source capacity only.

| Counted full openings | Distinct | Weighted by prior occurrences |
|---|---:|---:|
| Openings | 5,684 | 54,870 |
| Positional calls | 8,106 | 71,183 |
| Minimum descriptors | 9,044 | 50,586 |
| Earlier planning comparisons | 2,993,561 | 21,557,607 |
| Flank planning comparisons | 238,386 | 1,596,863 |
| Distinct-table refusals | 17 | 329 |
| Arena refusals | 0 | 0 |
| Increased heap with arena | 3,602 | 18,248 |

The arrays contain 12,156 relative frame lengths across 95 distinct
lists. The minimum is 315 B. There are no four-descriptor optima on
this panel. The six ordinary synthetic four-descriptor cases remain
important. Weighted planning comparisons fell 92.59%. Of the 54,870
occurrences, 46,688 needed no binary capacity trials. Every refusal
is retained. Together the 329 distinct-table refusals exceeded their
local caps by 1,525 B. Always using an arena instead increases the
sum of required heap capacities by 580,378 B when comparing the two
optima before refusal. It is a poor general replacement.

Allowing an additional opening call changes weighted reads from
71,183 to 96,463, leaves 52 descriptors and also eliminates every
distinct-table refusal. The extra-call objective is separate.
Clipping to compulsory demand at the original allowance yields
45,630 descriptors, the same 329 distinct-table refusals and no arena
refusals. No measured bound here rules out other inputs with a
different minimum-call or minimum-descriptor tradeoff.

A hypothetical replay of the same full demand needs 41,580 missing
calls. Temporary capacity sums to 3,229,306,943 B for the fixed
control, 2,190,182,796 B under simple sizing and 1,988,484,010 B
under exact sizing. This calculation does not assume that every
opening actually receives such a replay.

## Independent verification and reproducibility

The independent verifier tracks the farthest endpoint reachable with
at most each call and descriptor budget. Try scalar, two-view and
three-view transitions. A farther prefix dominates a shorter one
because trimming any initial part of a group cannot increase its
width, temporary demand or view count. This also permits skipping
an already consumed group. The verifier first checks the resource-free
physical objective. Then it requires each claimed capacity to attain
that objective and rejects one byte less whenever the claim is positive.
It checks replay with a separate forward scan. Tests also enumerate
every partition in the registered small domain and use 500 seeded,
larger mixed geometries.

The transfer used cached rank and fence receipts, one low-priority
Python 3.14.5 process at a time on shared arm64 Darwin. No store
access or timing comparison was involved. Both collection and replay
completed on the first attempt. The [archive](../bench/results/vldb-packed-acquire/flanks.json.gz)
contains local lengths, relative cuts, grants, earlier row references
and all outcomes. It contains no absolute ranks or dictionary terms.
The public verifier reconstructs all prices and joins them to the
prior counts and occurrence weights. Establishing that relative lengths
come from the named snapshot requires the original private inputs.

```sh
p=bench/vldb/packed_study
a=bench/results/vldb-packed-acquire/flanks.json.gz
python3 -B "$p/flank_replay.py" > flanks.json
shasum -a 256 "$a" flanks.json
python3 -B -m unittest discover -s "$p" -p 'test_flank*.py'
```

Optional independent reconstruction from the same licensed WDBench
source and read-only local store uses the prior verified rank reader.

```sh
python3 -B "$p/flank_study.py" "$source" "$store" new-flanks.json.gz
python3 -B "$p/flank_replay.py" new-flanks.json.gz > replay.json
cmp flanks.json replay.json
```

* Solver `068be8c6318a70dd18a43ae19a72f59f16cb5f0a`
* Archive `1ce8f867a213639ff00d996a1316eeec280aa1e51eeb15759427a87696092911`
* Report `e12a20ede9f5be557fcb508e45731554b113e76af3ffb2da17285c6a381dd705`
