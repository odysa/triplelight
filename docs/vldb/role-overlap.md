# How much does literal iteration order change the work?

[The four-policy replay](role-fold-replay.md) found that the measured
number of membership calls varies despite the same answers and event
counts. This note is a retrospective diagnostic for that experiment
and a prospective protocol for a separate deterministic worker. The
original guard and folding forecasts stay fixed.

```text
Before   emitted ID -> literal set -> first hit in table iteration order
After    emitted ID -> literal set -> same fresh tests
                                   -> append once on insertion
                                      -> scan in either fixed order
```

## Freeze the observable

Use the [selected product](role-guard-forecast.md), Meeting, both
path forms and the six projections on all 46 inputs. This gives
552 logical trials per order. Retire a forward cursor after its last
selected representative and hold reverse cursors to the end. Do not
use speculative lookahead, prepayment, suffix saturation or class-only
intersections. A narrower direct map and folding at forward exhaustion
are immaterial if they preserve the same cursor visits up to the last
event. Every skipped pivot then terminates before any overlap check.

The primary order scans **first insertion first**. The second control
scans **last insertion first**. Both use the same append-only sequence
of distinct *positive* literal arrivals per cursor. Enqueuing the seed
records no arrival. A positive return to it counts once. Include
terminals with no continuation. Do not erase an ID after its expansion
or move it on repeated arrivals. A cursor's FIFO of classes fails to
store this sequence, even when no classes repeat, because it discards
expanded entries.

1. Visit the forward cursor, checking direct evidence and exhaustion.
   Do the same for the reverse cursor if still necessary.
2. For an unresolved visit, scan the shorter positive sequence and
   probe the opposite literal set once per ID. Take forward on a tie.
   Stop on the first common ID. A scan of an empty sequence counts as
   one scan and zero probes.
3. On a miss, advance both cursors one event at a time in lockstep.
   Update both sets and orders before checking direct evidence or
   exhaustion. For a still unresolved pair, test a fresh forward
   arrival first, then a fresh reverse arrival only if needed.
   Within these rounds the order variant never changes a probe.

At a scan both policies detect precisely the same intersection.
Neither mutates discovery state while scanning. Induction on visits
therefore fixes the future cursor depths, the positive sequences,
the fresh probes and all certified payments. The comparison changes
the count of calls to the opposite membership predicate. It does
not predict hash buckets inspected, cache misses or latency.

## All possible ranks

Let $s$ be the smaller set size and $k$ the number of common IDs at
one resumed scan. A miss costs $s$, including $s=0$. For $k>0$ let
$r_1<\cdots<r_k$ be the one-based insertion positions of **all**
common IDs in the smaller sequence. The two deterministic costs are
$r_1$ and $s+1-r_k$. Each possible first hit from $1$ through
$s-k+1$ occurs in some permutation. The latest possible first hit
puts all $s-k$ misses first.

Under a hypothetical uniform permutation of this sequence the
$k$ common positions are a uniform subset. Fixing the first at $r$
leaves $\binom{s-r}{k-1}$ choices for the rest. The $k+1$ gaps around
the common positions are exchangeable with sum $s-k$, giving

$$
\Pr(R=r)=\frac{\binom{s-r}{k-1}}{\binom{s}{k}},\qquad
\mathbb E R = 1+\frac{s-k}{k+1}=\frac{s+1}{k+1}.
$$

Sum these means over the fixed traversal and add all fresh probes.
Linearity needs uniform marginals only. Rust table order has no such
assumption here. Summing per-scan extrema bounds every trajectory,
even when one persistent ordering cannot attain all extrema together.
For example, scanning the same forward pair $\{a,b\}$ against reverse
sets $\{a,c\}$ then $\{b,c\}$ costs three calls in either order.
The separate lower and upper sums are two and four.

## Prices from the registered inputs

The [rank journal](../../bench/results/role-prefix-panels/overlap.json)
includes misses and every common rank. These are independent oracle
prices. Each row below totals calls across separate requests. The
uniform reference is rounded to three decimals.

| Inputs | Trials | Fresh probes | Resumed scans | Successes | First insertion | Last insertion | Uniform | Lower | Upper |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Ordinary | 312 | 2,775,276 | 13,750 | 3,840 | 4,933,388 | 4,502,968 | 4,686,151.996 | 4,093,982 | 5,814,052 |
| Supplemental | 240 | 892,252 | 6,994 | 0 | 892,264 | 892,264 | 892,264 | 892,264 | 892,264 |

On the ordinary inputs only 48 trials admit different scan costs.
Each deterministic order beats the other in 24. For example, with
Marks and positive paths, joint citations changes from 139,709 to
119,202 probes, while role skew changes from 63,538 to 66,090.
The 13,750 scans together expose 3,046,728 occupied entries on the
smaller side, 4,397,142 usable hash slots and 11,792 common IDs.
The first two counts describe a full enumeration opportunity. Early
stopping and internal table layout preclude a direct byte conversion.

The model adds a `Vec<u64>` per live cursor on the 64-bit oracle
host. It charges each append and the observed capacity increases.
For the ordinary inputs the largest request peaks are 43,617 occupied
words, 63,616 usable words and 66,176 words allowing simultaneous old
and new buffers during growth. The last two are 508,928 and 529,408
bytes respectively. At most 17 headers coexist. Separately, across
312 requests 25,244 increases including initial allocations could copy
3,911,184 old words if each moves. The payload counts exclude headers
and allocator metadata.
These are independent high-water marks. Adding them to peaks of
other structures can overstate simultaneous occupancy.

## Replay

```sh
python3 -B -m unittest docs.vldb.test_role_overlap
python3 -B -m docs.vldb.role_overlap
python3 -B -m docs.vldb.role_overlap "$ROW_ROOT" > overlap.json
cmp overlap.json bench/results/role-prefix-panels/overlap.json
```

The first two commands work from the published journal. The last two
use the same hash-pinned snapshots as the guard oracle. The
[reader](role_overlap.py) combines the frozen graph and cursor code
with a separate [measurement loop](role_overlap.rs). It checks all
guard counters, rank arithmetic, direction ties and sizes at successive
scans. The tests enumerate every subset of positions up to size nine.
A replay checks aggregate probes. A matching total alone cannot prove
an individual worker visited every common ID at the stated rank.

Each stored line has the projection, star bit and numeric fields named
by `fields`. The suffix after `|` lists one row per resumed scan.
Each row holds the smaller side (zero for forward), its class rank,
its occupied size, the opposite occupied size, the smaller usable
capacity and all common insertion ranks. Stream shares the logical
Marks record. In `decode(packet[family][name])[projection, star]` add
`fresh` to `insertion` or `newest` for the worker probe forecast.
The field `reverse` counts paid reverse events. Ascending and descending
literal IDs are additional logical controls with no sorting cost model.
