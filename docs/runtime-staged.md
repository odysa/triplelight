# Sequential growth of tagged spill results

The [earlier guard](runtime-growth.md) can protect a smaller build
index from losing a previously feasible continuation. Yet two
continuations with the same state can need incompatible output
capacities. The [experiment](../bench/results/runtime-accounting/stream/staged.tsv)
changes which allocations have to overlap. It permits both continuations
under the same byte limit. The opt-in policy is
`MemoryBudget::with_staged_spill_growth()` together with streaming.
Direct-order output and the default join keep their previous behavior.

```text
Before
    reader + index → charged old headers + full replacement
                   → move rows → move tags → release both old headers

After
    reader + index → one reservation covering the largest of three stages
                   → move larger headers → move smaller headers
                   → shrink reservation to full planned result capacity
```

## One reservation for a known sequence of moves

Suppose `n` occupied slots grow to `j>n`, `d` is the ID-array payload per
row, and `L≥S` are the two header sizes for a row and its order tag,
sorted by size. Let `p=d+L+S`. The previous rule charged `U=pj+(L+S)n`.
The new [output owner](../crates/triplelight-exec/src/join/spilled/stream/ordered/staged.rs)
uses the conservative maximum

$$
W(n,j)=\max\{pn+Lj,\ (d+S)n+(L+S)j,\ pj\}.
$$

A move can temporarily hold the entire old and new vectors. Existing
IDs stay where they are. During the first move the old result is still
live. During the second only the smaller old header array remains.
The third term covers a future fully occupied result with no old
headers. A newly emitted row is charged separately by the reader
until its ownership transfers. No ID buffer needs to move with its
header. The budget is charged once before both moves, then reduced
to `pj`. A failed reservation changes neither vector. A later allocation
failure unwinds the entire tentative result.

Moving the larger headers first minimizes this worst-case request
among the two sequential orders. Moving the smaller ones first incurs
`(d+L)n+(L+S)j` during the second move. This dominates both overlap
terms above by `S(j−n)` and `(L−S)n` respectively. The final term is
the same. Each term in `W` is also bounded by `U`.

With fixed space `M`, the greatest admissible `j` is the minimum of

$$
\left\lfloor\frac{M-pn}{L}\right\rfloor,\quad
\left\lfloor\frac{M-(d+S)n}{L+S}\right\rfloor,\quad
\left\lfloor\frac{M}{p}\right\rfloor .
$$

The implementation limits a step to doubling, starting at one.
A nonfinal contributing file follows the original flat plan's exact
step while that plan can still grow. This includes the zero-margin
case of a decoded build. Otherwise the new rule spends the available
space. When even one more slot cannot fit, the ledger records the
cost of that required move. The bound and its integer inverse assume
a stable budget and representable sizes.

The guard's earlier induction still protects every completion of the
original flat plan. Before the last pair each original growth fits
because `W≤U`. In the last pair the new policy has at least the old
space, and both policies double until one reaches its first truncated
capacity. The old rule cannot reach a later capacity after truncation,
and the staged rule can take at least that many slots on this step.
As before, this assumes successful allocation, readable files, no
interrupts and no concurrent changes to the query budget. This guarantee
has a particular baseline. It does not imply dominance over every
other staged variant.

## An unknown suffix after 257 compatible pairs

The [controlled file probe](../crates/triplelight-exec/src/join/spilled/stream/tests/growth.rs)
uses two 925-row inputs, each with three ID slots. It fixes partition
order independently of randomized hashing. Both build files and
probe lengths are identical across suffixes. Both keys have exactly
one build record that can match a planted hit. All other records
conflict on a bound slot. The two probe variants preserve encoded
record lengths. All calls write 24,432 bytes and restore the original
order using both source ordinals.

With a 64,089-byte limit and 40 bytes of metadata the first pair's
513-row table costs 28,712 bytes decoded or 20,376 bytes retained.
After its reader the output has 30,792 or 38,086 bytes respectively.
The second pair's 412-row build file uses a full-width slot and fails
the packed size gate. Its decoded table costs 20,576 bytes. For any
capacity considered below the reader costs 4,224, leaving 39,249 for
output. Here `d=L=S=24`.

**Restricted lower bound.** Fix the common state with exactly 256
occupied slots, both arrays full, and the 257th match in hand. Permit
any first step up to doubling under the old overlap charge. The policy
knows all build data and run sizes but cannot inspect unconsumed probe
records, trim existing capacity, restart, delay output or spill the
result. The first 257 probe records are identical.

* Suffix A ends the first pair's hits immediately and yields 102 more
  in the second pair. Its total is 359. The first capacity `j` cannot
  exceed `floor((38086−48×256)/72)=358`. Reaching 359 later requires
  `72×359+48j≤39249`, hence `j≤279`.
* Suffix B needs 358 hits in the first pair and none later. If `j<358`,
  a later growth in that pair would require `72×358+48j≤38086`,
  hence `j≤256`. Thus the first step must select exactly 358.

No such policy can guarantee both. For a randomized policy facing a
fixed unknown suffix, the two success probabilities sum to at most
one. Choosing 257 or 358 equiprobably attains the worst-case success
probability of one half. The 257 choice admits 373 in the next file,
and 358 fits directly for B. This is a state-specific result. Earlier
preallocation, a different layout or looking ahead can change it.

Staged growth with the guard takes 257 on both prefixes. The next
step can reach 384 in the first file even with a decoded table, or
514 in the second file. Either suffix completes. A third suffix with
420 early hits and none late separates the staged layouts. Retaining
the compressed bytes permits 514 early slots, while a decoded build
still stops at 384.

## Results and losses

| Policy | Completed / 20 | Refused / 20 |
|---|---:|---:|
| Original decoded | 5 | 15 |
| Retained, no guard | 6 | 14 |
| Retained, guard | 7 | 13 |
| Staged decoded, no guard | 13 | 7 |
| Staged decoded, guard | 13 | 7 |
| Staged retained, no guard | 14 | 6 |
| Staged retained, guard | 17 | 3 |

The 140 [registered forecasts](../bench/results/runtime-accounting/stream/staged-plan.tsv)
at `a73938ae0853a2efa43d8694f4d42eb2762a70cd` froze statuses, row counts,
reservation peaks, denied and unwound bytes, aborted run bytes and
packed-index decisions before execution. All 140 statuses and all predicted counters agree.
For completed calls the Rust test compares every row against the
independently constructed ordered answer. For refusals it verifies
that no partial result escapes, every spill run is abandoned and no
reservation or temporary file survives.
The [summary](../bench/results/runtime-accounting/stream/staged-summary.json)
keeps changes by suffix. Protecting decoded staging loses `(385,0)`
and gains `(257,257)` even though its aggregate completion count
stays the same. All policies fail on `(513,2)`, `(257,258)` and
`(257,290)`. The first two need 515 final slots and the third needs
547. Even though `515×72` fits in the second file's 39,249 bytes,
growing from 514 to 515 needs 49,392. The last request exceeds the
545-slot final payload ceiling itself. These are planted boundaries
with no estimate of their workload frequency.

## What these bytes bound

The reservation measures simultaneous **requested payloads** and
the eventual logical output capacity. Temporary reader space and
the index have distinct charges. The input mappings were already
owned before this operator, and the output reservation ends on
return to the caller. The ledger does not count every query
allocation, allocator size classes, cached frees, filesystem cache,
fragmentation or process RSS. An exact vector reservation can still
obtain more capacity than requested. In [5,290 boundary checks](../bench/results/runtime-accounting/stream/staged-capacities.tsv)
at five widths and old capacities from zero to 32, 165 one-byte-short
requests refused before either array moved. All 5,125 successful
requests reported exactly the requested vector capacities on this
host. The test independently enumerates both move orders and every
candidate capacity within the geometric step.
Even exact reported capacities tell us nothing about padding hidden
inside an allocator. There is no finite portable upper bound on an
arbitrary allocator's excess.

For an explicit sensitivity analysis let `A(x)` be a nondecreasing
per-allocation upper envelope, with `A(0)=0`. Replace the three terms
in `W` by

$$
\begin{aligned}
 nA(d)+A(nL)+A(nS)+A(jL),\\
 nA(d)+A(nS)+A(jL)+A(jS),\\
 jA(d)+A(jL)+A(jS).
\end{aligned}
$$

The order proof still holds because `A(jS)≥A(nS)` and `A(nL)≥A(nS)`.
If rounding adds at most `q−1` bytes plus `H` metadata per allocation,
the resulting peak is at most `W+(j+2)(q−1+H)`. During either move
there are at most `n+3≤j+2` allocations, and in the final state at
most `j+2`. The bound assumes freed storage ceases to count immediately
and only the listed allocations are charged. It does not bound
retained heap pages.

For the transition 257→514 the following are hypothetical output
bytes alone. The [checker](../bench/vldb/spill/staged_report.py)
also compares both move orders and the simultaneous bound on 29,592
small integer cases.

| Allocation model | Sequential peak | Simultaneous bound |
|---|---:|---:|
| Exact requests | 37,008 | 49,344 |
| Round up to 16 bytes | 41,120 | 53,472 |
| Round up to 16 plus 16 metadata | 49,376 | 61,760 |
| Next power of two | 49,216 | 65,600 |
| One page minimum, round up to 4,096 | 2,138,112 | 2,154,496 |

The 16-byte scenario alone would exceed 38,086 available bytes.
A completion under the logical charge cannot establish a physical
memory guarantee. This synthetic shared-host diagnostic makes no
latency, throughput or RSS claims.

## Reproduction

The first compilation failed before any attempt because a closure
in the independent test required explicit integer types. The fix only annotates those types. The 63 earlier growth controls
also replayed exactly.
The measured worker is `6b30d0c03ca450a2cca826188fee89fd32ba143f`.
Use a 64-bit target for the pinned layout.

```sh
set -eo pipefail
root=bench/results/runtime-accounting/stream
tmp="$(mktemp -d)"
python3 -B bench/vldb/spill/staged.py | cmp - "$root/staged-plan.tsv"
python3 -B -m unittest bench.vldb.spill.test_staged
python3 -B -m bench.vldb.spill.staged_report | cmp - "$root/staged-summary.json"
git worktree add --detach "$tmp/worker" 6b30d0c03ca450a2cca826188fee89fd32ba143f
(
    cd "$tmp/worker"
    export CARGO_BUILD_JOBS=1 CARGO_TARGET_DIR="$tmp/target"
    export CARGO_INCREMENTAL=0 CARGO_PROFILE_TEST_DEBUG=0 CARGO_PROFILE_DEV_DEBUG=0
    cargo +1.100.0 test --locked -p triplelight-exec --lib \
        join::spilled::stream -- --nocapture --test-threads 1 \
        > "$tmp/suite.log" 2>&1
)
git worktree remove "$tmp/worker"
python3 -B -m bench.vldb.spill.staged_report --extract "$tmp/suite.log" | cmp - "$root/staged.tsv"
python3 -B -m bench.vldb.spill.staged_report --capacities "$tmp/suite.log" | cmp - "$root/staged-capacities.tsv"
python3 -B -m bench.vldb.spill.guarded_report --extract "$tmp/suite.log" | cmp - "$root/guarded.tsv"
```

The [next experiment](runtime-certified.md) uses the same move formula
to identify the last opportunity for a larger reservation and tests
when future file counts certify that it preserves old completions.
