# One reusable buffer for acquisition and replay

The [scoped native experiment](packed-phase-evaluation.md) reduced
opening memory but left the observed whole-sequence maximum at
271,832 B of live heap requests. Under fixed replay call counts
and that worker's decoder lifetimes, **172,673 B is both necessary
and attainable** on the same fixture. Simply shrinking the
allocation to the largest missing group gives that maximum. Exact
regrouping reduces aggregate capacity further on 39 of 240 ordinary
replays without increasing calls.

This [registered analysis](packed-pressure-protocol.md) is a
prediction for a different allocation strategy on known data.
Only the earlier worker was measured. The restriction to one
resident contiguous interval, complete V5 frames, direct acquisition,
no rereads and fixed decoder lifetimes is essential.

```mermaid
flowchart LR
    subgraph Old
        O[Scoped opening] --> P[Full scratch on every replay]
    end
    subgraph Planned
        C[Fixed call count] --> T[Select simultaneous table allowance]
        T --> J[Constrain longest jumps by temporary bytes]
        J --> A[One allocation or prior phase fallback]
        A --> L[Keep immutable lease]
        L --> R[Split missing ranges at both ends]
        R --> S[Size to old groups or minimize capacity by regrouping]
    end
```

## Opening at one capacity

Keep a posting `L K R` with retained interval `K`, original byte
limit `C` and minimum calls `m`. For a trial reusable buffer `q`
and maximum simultaneous vector table `v∈{0,32,48}`, allow a
contiguous group exactly when all three conditions hold.

1. The total physical width is at most `C`.
2. The sum of the portions outside `K` is at most `q`.
3. Its crossed destination boundaries permit a table of at most
   `v` bytes. With `v=0` no boundary can be crossed. With `v=32`
   at most one can be crossed.

These constraints are hereditary under trimming either end of a
group. Thus greedy longest feasible prefix minimizes call count on
any subrange. Any shorter first group in an optimal solution can
be extended to the greedy cut by trimming or removing subsequent
groups. If a single frame does not fit, no partition is feasible.

The [six-count theorem](packed-alignment-evaluation.md) still applies.
Cutting a group never makes a piece illegal. Regrouping any one
region preserves the constraints on all other groups. Those are
exactly the two operations used in the forced-boundary proof. The
six scalar prices computed with these new jumps determine the
fewest descriptors achievable under a call allowance, including
both cuts inside a single three-slice submission when permitted.

For fixed `v`, increasing `q` only adds feasible groups. Binary search
the smallest integral `q` meeting the call and descriptor bounds.
Minimize `q+v` over the three table choices, breaking ties by submitted
descriptors, calls and table width. This is exact. Every physical
one-buffer schedule appears at its actual maximum table width and
temporary capacity. Every selected schedule fits the claimed
allowances. A request with minimum `q+v>C` needs a different budget
or more than one allocation phase.

A jump uses offsets directly. Starting before `K`, if the remaining
prefix alone exceeds `q`, stop at or before that byte limit. Otherwise
skip the held width when applying the temporary limit, and still
respect the physical byte cap and any forced boundary. Starting inside
`K`, the temporary allowance applies only after it. Each directory
jump is one upper bound search. Abandon a count as soon as it exceeds
the requested calls. For a call allowance `m` and `N` frames, locating
the optimum takes `O((m+1) log(C+1) log(N+1))` time after basic input
validation, with fixed working storage beyond the existing offsets.
The checker's witness and dynamic program are additional offline work.

## Replay and a tight sequence witness

A replay may have zero, one or two contiguous missing runs. Forbid
submissions spanning retained bytes. Minimize calls separately on each
run at `C`. The sum is a lower bound on the total, and it is attained
by reading each run in order around the retained data. Reducing a
common cap cannot improve either individual call count. It preserves
the total exactly when both counts are unchanged.

Taking the largest original group width as the next capacity keeps
the original greedy grouping. Each previously chosen jump still fits,
and its successor could not fit under the larger limit either.
Binary search from zero to that width for the smallest cap preserving
the sum. A hit without a missing run needs zero source bytes. The
implementation counts every tested directory jump and keeps empty
ranges out of the physical read plan.

In the `first` fixture with grant 262,144 B, the initial 283 B are
already held. The first replay needs the remaining 170,062 B at
one call. It must hold these bytes together under the current
contiguous synchronous read contract. During validation of the last
97-row frame, the same buffer and lease are live while 2,328 B of
decode space is requested. Hence at least `283+170062+2328=172673` B
is necessary even allowing extra calls on **opening**. Every ordinary
sequence meets this bound under the shrinking plan or the exact
regrouping plan. This witness does not cover alternate decoders,
retiring temporary bytes earlier or extra replay submissions.

## Results and downsides

The following capacities are predicted sums over 48 ordinary
openings. The two adversarial cases are reported separately.

| Opening strategy | Calls | Descriptors | Sum of local peaks B | Planning jumps |
|---|---:|---:|---:|---:|
| Earlier scoped forward | 452 | 113 | 2,008,303 | — |
| Earlier scoped aligned | 452 | 84 | 2,029,366 | — |
| One buffer, minimum capacity | 452 | 107 | 1,735,776 | 48,165 |
| One buffer, preserve descriptor minimum | 452 | 84 | 1,859,968 | 48,120 |
| One buffer, allow one extra call | 494 | 107 | 1,078,768 | 64,338 |

Minimizing memory alone requires more than the descriptor minimum
in ten cases. Preserving the descriptor minimum raises local peak
over scoped forward on four. The most expensive fixed-descriptor
search took 4,432 jumps on a 31-call opening. CPU cost warrants a
separate comparison before any deployment.

| Replay strategy | Calls | Temporary capacity B | Improvement over previous row |
|---|---:|---:|---:|
| Earlier fixed scratch | 576 | 8,099,214 | — |
| Shrink to original groups | 576 | 3,351,657 | 188 of 240 |
| Regroup at minimum capacity | 576 | 3,095,815 | 39 of 240 |

The exact replay search used 9,608 directory jumps including initial
sizing. Seventy-two complete hits require no buffer. Aggregate
capacity falls 58.62% by shrinking and another 7.63% by regrouping
relative to the shrunken control. Neither estimate includes CPU time
for planning. Both binary searches inspect directory geometry without
reading payloads.

Both adverse cases at cap 8,383 B have a minimum single-allocation
peak of **8,431 B**. A 48 B overrun is unavoidable when preserving
call count. The archived projection explicitly falls back to the
previous multiple-phase allocation. Granting one extra call instead
gives minima of 5,480 and 6,558 B, respectively. That changes the
call budget and cannot be silently substituted.

### Verification

The independent path solver enumerates every contiguous physical
edge. At each exact call count, endpoint, submitted descriptor sum
and maximum table width, retain the smallest possible peak temporary
length. Appending a fixed edge combines lengths by maximum, so
discarding larger lengths in that state is safe. A separate replay
path program advances over retained frames without an edge charge.
Both programs agreed with the search on all 50 openings and 250
replay windows. Tiny tests enumerate every partition of one to four
frames with widths in `{19,59,91}` and all capacities at physical
width transitions fitting the largest frame.

The [archive](../bench/results/vldb-packed-acquire/pressure.json.gz)
keeps opening plans, end-exclusive boundaries, planning work, refusals,
replay capacities and per-phase projections. The `heap` field includes
the lease on every phase and the previous 2,328 B decoder charge
whenever applicable. Its `copy`, `vector`, `forward` and `aligned`
rows derive directly from the previous allocator results. The
remaining rows are calculated. All work ran in one low-priority
Python 3.14.5 process at a time on shared arm64 Darwin.

```sh
p=bench/vldb/packed_study
a=bench/results/vldb-packed-acquire/pressure.json.gz
python3 -B "$p/pressure_study.py" new-pressure.json.gz
python3 -B "$p/pressure_replay.py" "$a" > pressure.json
python3 -B "$p/pressure_replay.py" new-pressure.json.gz > new-pressure.json
cmp pressure.json new-pressure.json
shasum -a 256 "$a" pressure.json
python3 -B -m unittest discover -s "$p" -p 'test_pressure*.py'
```

* Frozen solver `3979a10b6781c6fcf85f617548ab1aaaf9030613`
* Archive `ae305420dea3f2444c1ee90e855f1c9f5a67df3e890c7a0d21b65987fc0a0e0f`
* Report `82bdc15cd96617c65db811366a586a1af9906a732045104752a8edec6e61ad0c`
