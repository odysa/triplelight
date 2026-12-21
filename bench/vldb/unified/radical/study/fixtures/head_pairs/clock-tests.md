# Lifetime verification and physical interpretation

The [proof](clock-bounds.md) concerns fixed positive-path requests
on an ordered product. These controls keep the pre-existing
[serial study](serial.md) separate. They use no external data.

```text
Before    immutable graph → one source-major order → cumulative requests
After     immutable graph → equal local partner prefixes
                             ├ row, column or mixed strips
                             └ one of two online orders
                          → release private storage at last partnership
                          → same ordered class hits and emitted paths
```

## What is charged

The [replay module](../../../reach/ordered/paired/lifetime.rs) lazily
creates each endpoint's pages from its already computed signature.
Inside a request both cursors use one limited budget for new
allocations. Measure each clock's contribution at its own seed and
at each individual advance. All allocation requests accumulate on
the clock until its last partner. That includes visited pages,
directory headers and earlier capacities, including replaced vectors.
No rebate is claimed during a clock's useful life. At its last use,
drop its queue, positions and reader. Retain the full paged trace in
proof mode and keep the corresponding actual capacities plus an
allowance per live allocation. The refunded amount is the total
charged to that clock minus this remaining storage. All allocation
allowances follow [the earlier page ledger](paged.md).

This implements monotone per-clock reservations. They differ from
simultaneously occupied vector lengths, live allocator footprint, RSS,
cache traffic and total allocations over time. The charged peak
includes each request's allocations *before* both possible drops.
A refused charge cannot publish a partly filled count or witness.
Input grouping, the two cursor directories, one marker per cell and
the profile itself are charged at setup. Proof mode also reserves a
dense maximum of hit slots and one reusable output vector for H+1
raw IDs. The dense observation table is a diagnostic choice that
can dominate large or sparse products. It is not required for the
theorem. In particular the external rule uses only running totals,
frontier indices and the current clocks. In the present implementation
each clock keeps an allocation counter. Profile cells include the
earlier charged pair values needed for replay and hook verification.

The [offline solver](../../../reach/ordered/paired/lifetime/optimize.rs)
charges a separate workspace and needs a completed profile first.
It compares deterministic orders on the same demand. It cannot
make its own profiling cost disappear. No empirical latency or
whole-process memory claim follows from these counters.

## Controls

The [independent comparator](test_lifetimes.py) uses all ideals of
the pair-precedence graph. It reconstructs actual live sets directly
at each possible next pair. On 5,133 binary threshold examples with
persistent outputs it evaluated 91,382 ideals representing 176,606
orders. On 120 deterministic weighted examples through 6×6 it
evaluated 32,328 ideals representing 40,119,449,677,134,024 orders.
The strip optimum and reconstructed path agreed in every case.
Another 1,215 fixed-weight cases matched the weighted pathwidth
specialization. Other checks cover invalid and shrinking inputs,
large straight-sweep regret and transient allocation failures.

The [independent online controls](test_online.py) compare both
frontier schedules with that strip comparator. They verify the
crossing lower bound and both arm invariants at every charge and
promotion. Tested families include all 38,416 two-by-two matrices
with capacities in {0,1,2} and every legal terminal retention, all
117,649 binary three-by-three profiles including retention, 10,266
small threshold/retention combinations and 3,000 deterministic
variable profiles. These families overlap. The tests include the
sharp 2 OPT + Δ construction, the sharp factor two example and
a separate obstruction from transient memory.

The [Rust checks](../../../reach/ordered/paired/tests/lifetimes.rs)
use every three-vertex directed graph. The one empty graph per mode
and policy returns no live demand. The other 6,132 calls combine
511 graphs, six policies and two modes. Every input was run in both
straight orders, the oracle strip order and both online orders.
Check expansion charges, contacts, pending credit, service, reserved
peak upper bounds and exactly ordered interior witnesses. Compare
counts, paths and nominal bytes to the original paged engine. Check
a successful minimum admission and rejection one byte below the
planned charge. The successful deterministic output [table](../../../results/spans/heads/clocks.tsv)
has SHA-256 `a40f43bb74769abf46e13588666ba9a2cdf61fc80a1efa5e0e69b92ebd7424a2`.

## Directed matching complement

Take n disjoint sources and targets with the same index set. Every
source points to all targets except its matching target. Positive
requests have a direct meeting. The first absent partner forces each
side of a paired search to pay for visiting its initial positions.
A straight sweep can keep many such payments live simultaneously.
The ordered strip optimum can alternate releases.

Across n in {4,8,16,32}, four two-direction policies and two modes,
both online rules had identical peaks in this family. They improved
on both straight orders in 32/32 controls. They matched the strip
optimum in 16 proof controls and exceeded it by 2,192 bytes in each
scalar control. This example demonstrates a possible advantage over
straight orders. It cannot discriminate the worst-case factors of
the two online rules.

At n=32 with the funded reader, both directions together charged
10,152 nominal expansion bytes in either mode. The following numbers
are charged bytes, including the fixed setup once.

| Mode | Fixed | Either straight | Mixed optimum | Both online | Largest event | History without refunds |
|---|---:|---:|---:|---:|---:|---:|
| Scalar | 189,342 | 435,758 | 336,126 | 338,318 | 15,264 | 677,790 |
| Proof | 282,774 | 731,798 | 635,382 | 635,382 | 21,696 | 977,046 |

The offline comparison used an additional 85,966 workspace bytes.
All 992 positive pairs in this example are direct and no interior
bridges are needed. Paying for retained traces still increases the
proof-mode bill. The three-vertex controls separately test positive
returns and nontrivial predecessor links.

## Reproduce

From the radical directory, choose an empty output directory. The
table comes from the optimized test binary. It includes every case
with its actual row/column/mixed peaks, strip word, online charges,
increment, service bytes and planning workspace. Capacity sizes are
machine dependent. The measured machine was 64-bit Darwin.

```sh
rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on \
    --cfg 'feature="footprint"' --cfg 'feature="clock-profile"' \
    --test study/paired.rs -o "$OUT/all"
"$OUT/all" --test-threads=1 --show-output > "$OUT/all.log"
cd study/fixtures/head_pairs
python3 -B -m unittest test_lifetimes.py test_online.py
python3 -B clock_panel.py "$OUT/all.log" --match ../../../results/spans/heads/clocks.tsv
```
