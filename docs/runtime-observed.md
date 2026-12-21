# Pricing the observed restart position

Long stretches of incompatible probe rows can make one extra retained
match much more valuable than its neighbors. We can observe their actual
encoded length during an already admitted [tentative pass](runtime-tentative.md).
This is useful only if the pass overflows and a safe replacement exists.
The experiment stays opt-in. Its gains at unit byte value all occur on
planted internal gaps.

```text
Before
    safe reference path → fixed allowance → choose a prefix
        → scan once → complete or restart there

After
    same safe path and entry gate → two small price intervals
        → scan once → retain the best offset and pair so far
        → complete or roll back to that precise prefix
        → same replacement and verified reader restart
```

## Choice and safety

Let `m` be the already produced row count, `a` the number of paid
slots, and `r` a candidate count **including** those first `m` rows.
The baseline `r₀` is the largest count protected at fixed price.
The [paid prefix](runtime-reprice.md) formulas give `r₁`, the largest
count affordable with the extra byte allowance, and at most two
intervals. A trial enters only if the original replacement headers
cover `weight × (build bytes + probe bytes)`. An allowance cannot
buy entry. The query still pays every live reservation.

Each interval stores a lower terminal capacity `L` and the largest
protected count `U` feasible in that interval. For `r₀≤r≤r₁` take
the first interval with `r≤U`. The minimum fresh header cost `C(r)`
is `h max(L,r)` for a direct move. Add `h max(P,r)` if the original
route needs an intermediate capacity with lower bound `P`. The
earlier interval always has the smaller feasible endpoint. Increasing
`r` shrinks the set of witnesses, so the price never decreases. The
pivot and terminal completion guarantees in the paid-prefix proof
apply to every such witness, including a failure of the second move.
We keep the same total pair bound and the earlier fallback checks.

Define `B(r)` as the encoded offset of the probe record containing
the next compatible result after protecting `r−m` matches. It
includes intervening misses and excludes the entire first record
that must be decoded again. We maximize

```text
λ B(r) − C(r)     over r₀ ≤ r ≤ r₁, with ties going to the least r.
```

A lower protected count cannot improve the objective since all
such counts have the same minimum header price and no later offset.
When the next match would overflow the paid slots, every candidate
has been observable, including a candidate protecting all `a` rows.
A successful first pass needs no restart, even if the interval had
only been partly explored.

The first eligible position can be inside a record. Thereafter only
its first compatible partner can give a new offset. Grouping loses
nothing because every other partner has the same offset at no
smaller price. Since the offset is bounded by the probe file length
`F`, stop observing once `λ F − C(r)` is at most the best score.
This certificate stops only the observer. The original scan continues
to completion or overflow. Neither optimization uses advance
knowledge of miss locations.

The restart marker is the [pinned checkpoint](runtime-checkpoint.md)
with its record ordinal, encoded offset, rank among compatible
partners and exact next pair. Keep one winning marker and one
running position. This takes constant additional stack state, with
no candidate array or extra scan. Account for unread buffer bytes
when recording a position. On overflow the result is still private.
Discard the other tentative rows, install the ordinary replacement
for the chosen retained count, rebuild the full index and seek
only on the probe side. Recheck the saved pair before publishing
any new result. An observed change in quota invalidates the marker.
Unwinding releases private memory and removes the scratch directory.

This objective values a byte of avoided probe replay at `λ` fresh
header bytes. It omits CPU, reader buffer boundaries, allocations
outside the replacements, speculative work and the probability of
rollback or successful completion. In particular, discounting the
fixed rebuild is valid only for this conditional choice. It cannot
decide whether the trial itself should run.

## What a policy with hidden offsets loses

Consider choosing a prefix **before** learning the locations of
misses. For this model subtract known hit-byte savings from the
additional header price. Suppose the retained options have increasing
net prices `0=c₀<c₁<…<c_K≤A`. Unknown cumulative savings, in the same
units, satisfy `0=G₀≤G₁≤…≤G_K≤A` with `A>0`. The alternative `j` has
net payoff `G_j−c_j`. Regret subtracts the chosen payoff from the
largest payoff after seeing the whole curve. The adversary fixes a
curve without knowing the random choice.

Write `d_i=c_i−c_{i−1}`. Every curve is a mixture of full jumps at
`i=1,…,K` with weights `(G_i−G_{i−1})/A` and no jump with the
remaining probability. Regret is convex in the curve, as the maximum
of affine functions minus an affine function. Its worst value occurs
on one of those extremes. Against no jump, action `j` loses `c_j`.
Against a jump already reached, it loses at most this much. A missed
jump costs the most at `j+1`. The exact worst deterministic regret
is the minimum over `j` of `max(c_j,A−d_{j+1})` for `j<K` and `c_K`
for `j=K`.

**Theorem.** For randomized choice before observation the minimax
expected regret is

```text
c_K − (c_K² + Σ_i d_i²) / (2 A).
```

Choose `j=i−1` with probability `d_i/A`, and `K` with remaining
probability `1−c_K/A`. At a full jump `i` the chance of missing
is `c_i/A`. The expected gross saving therefore equals the oracle's
net payoff `A−c_i`. No jump gives zero for both. The expected regret
on every extreme is the policy's mean price. Conversely assign
probability `d_i/A` to jump `i` and the remainder to no jump. Every
fixed action then has expected gross saving `c_j`, hence zero net
payoff. The oracle has expected payoff `Σ_i d_i(A−c_i)/A`.
Telescoping `2 Σ_i d_i c_i = c_K² + Σ_i d_i²` proves the lower
bound matches the learner's mean price. With no alternatives, the
regret is zero.

This is a finite threshold game with a standard matching-distributions
proof. It requires that the extreme placements are possible and that
the price and known hit schedule do not change with placement. It
does not bound total query time or the cost of discovering a curve.
The [independent verifier](../bench/vldb/spill/observed_bound.py)
checks 247 integer price systems and 59,704 curves with `1≤A≤7`,
including multiple gaps.

## A realizable family and the limits of its benefit

One fixture has `m=258`, `a=528`, 412 records per run, 287 single-hit
probe records and 125 misses. Every probe record occupies eight
bytes. Place all misses after the `i`th hit, `1≤i≤15`. The trial
overflows at hit 271. An extra 672 header bytes allows protecting
up to 14 matches at 48 header bytes each. At unit byte value this
gives `A=1,000` and `c_j=40j`, accounting for eight hit bytes per
step. The fifteenth gap lies beyond every feasible restart. These
15 placements realize every extreme.

The best static deterministic worst regret is 560. The randomized
value is 392. The observed rule pays for exactly `i` extra matches
for the first 14 placements and none on the last. It attains zero
conditional regret after 225 price evaluations over 15 jobs. This
is a comparison to an oracle in the stated byte model. The rule
with access to observations has strictly more information than
the static player. All 45 runs complete. Choosing the largest paid
prefix every time consumes 840 fewer replay bytes in aggregate
than the observed rule and commits 5,040 more header bytes.

## Registered experiments

The [forecast](../bench/vldb/spill/observed.py) at
`d23243dad86394142383baff50ef1b02d8683f9e` enumerates feasible paths,
all protected counts and the probe layout independently of the Rust
observer. It froze [237 attempts](../bench/results/runtime-accounting/stream/observed-plan.tsv).
The [receipts](../bench/results/runtime-accounting/stream/observed.tsv)
and [summary](../bench/results/runtime-accounting/stream/observed-summary.json)
retain every failure. The 45 hidden-gap runs are separate from the
following 24-case panel with eight arms. Nineteen cases repeat
the paid-prefix controls. Five place gaps inside compressed probes.
The trial-entry weight is zero in these diagnostics. The extra cap
is 65,535 bytes except in the fixed-price control.

Each arm completes 18 of 24 and restarts 22 times, including runs
that ultimately hit the memory limit. Every completed case is checked
against the exact ordered product, preserving multiplicity. The 48
failed attempts are included in every relevant total. Headers count
new replacement bytes committed, admissions sum ledger charges,
and replay counts encoded bytes consumed and fetched by both readers.
None of these quantities measures physical device traffic.

| Policy | Kept | Headers | Admissions | Replay consumed | Replay fetched | Positions | Evaluations | Wins | Early stops |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Fixed price | 356 | 494,352 | 3,533,040 | 161,972 | 164,832 | 0 | 0 | 0 | 0 |
| Maximum paid | 2,166 | 584,544 | 3,551,285 | 139,944 | 142,804 | 0 | 0 | 0 | 0 |
| λ=1 | 412 | 497,040 | 3,533,013 | 148,224 | 151,084 | 547 | 230 | 26 | 18 |
| λ=8 | 1,204 | 538,368 | 3,531,357 | 141,888 | 144,748 | 2,027 | 1,348 | 266 | 3 |
| λ=32 | 1,857 | 569,712 | 3,531,197 | 140,136 | 142,996 | 2,147 | 1,357 | 1,129 | 0 |
| λ=128 | 2,145 | 583,536 | 3,550,277 | 139,944 | 142,804 | 2,147 | 1,357 | 1,309 | 0 |
| λ=1, every position | 412 | 497,040 | 3,533,013 | 148,224 | 151,084 | 2,147 | 2,147 | 26 | 0 |
| λ=128, every position | 2,145 | 583,536 | 3,550,277 | 139,944 | 142,804 | 2,147 | 2,147 | 1,309 | 0 |

A position counts each eligible match visited by the observer,
including later partners of an already priced probe. Wins include
the initial best. An early stop records a certified choice strictly
before the last candidate. Counters are published on release of the
pinned trial, including successful first passes and interruptions.
At unit price, 23 evaluations occur on passes that need no restart.
The exhaustive controls at both ends of the price range choose
identical markers. A separate Rust check enumerates 1,716 monotone
offset patterns with ties and large file offsets, compares both
scans at five values and checks quoted prices for every feasible
prefix in the earlier capacity grid.

**Negative result.** On the original 19 cases the unit-price rule
saves nothing. It still observes 394 positions and evaluates 175
prices. All 13,748 replay bytes saved for 2,688 extra header bytes
come from **three planted cases**. The largest ledger peak increase
is seven bytes on one job. Two peaks fall by 17 bytes. After hit
14 of one compressed fixture, 144 extra header bytes save 4,428
replay bytes. After hit 30, 2,448 extra header bytes save 4,556.
Move that gap one hit later and the rule gains nothing. At λ=128
it matches the maximum-paid replay volume for 1,008 fewer header
bytes. No elapsed-time advantage follows from this evidence.

The [interruptions](../bench/results/runtime-accounting/stream/observed-interrupt.tsv)
cover cancellation after overflow and after reopening the chosen
probe, with complete cleanup and a fresh query on the same budget.
[18 public SPARQL calls](../bench/results/runtime-accounting/stream/observed-public.tsv)
exercise three codecs, raw IDs and fully owned answers. A zero value
or zero allowance leaves the fixed-price choice without observations.
Keep the fixed-price control unless real workloads demonstrate costly
misses in an affordable interval.

## Reproduction

Measured worker `6930bcae1df685e169f71b42a4bb18787eef6486` on the 64-bit host. Run the Python
checks from the evidence commit.

```sh
set -eo pipefail
root=bench/results/runtime-accounting/stream
tmp="$(mktemp -d)"
python3 -B -m bench.vldb.spill.observed | cmp - "$root/observed-plan.tsv"
python3 -B -m unittest bench.vldb.spill.test_observed
python3 -B -m bench.vldb.spill.observed_report | cmp - "$root/observed-summary.json"
git worktree add --detach "$tmp/worker" 6930bcae1df685e169f71b42a4bb18787eef6486
(
    cd "$tmp/worker"
    export CARGO_BUILD_JOBS=1 CARGO_TARGET_DIR="$tmp/target"
    export CARGO_INCREMENTAL=0 CARGO_PROFILE_TEST_DEBUG=0 CARGO_PROFILE_DEV_DEBUG=0
    cargo +1.100.0 test --locked -p triplelight-exec --lib \
        -- --nocapture observed --test-threads 1 > "$tmp/unit.log" 2>&1
    cargo +1.100.0 test --locked --test spill \
        -- --nocapture --test-threads 1 > "$tmp/spill.log" 2>&1
)
git worktree remove "$tmp/worker"
python3 -B -m bench.vldb.spill.observed_report --extract "$tmp/unit.log" |
    cmp - "$root/observed.tsv"
python3 -B -m bench.vldb.spill.observed_report --source interrupt --extract "$tmp/unit.log" |
    cmp - "$root/observed-interrupt.tsv"
python3 -B -m bench.vldb.spill.observed_report --source public --extract "$tmp/spill.log" |
    cmp - "$root/observed-public.tsv"
```
