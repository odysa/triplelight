# What pays for a compressed acquisition?

Two controlled changes have very different effects.

* With a **separate descriptor charge**, allowing a full-copy fallback
  lets every fixed admission run. Even an offline router still copies
  28,577,004 B over 54,870 full-demand openings including repeated
  policies. The best safe causal control tested copies 29,165,732 B.
* With **phase-scoped temporary space**, a complete V5 frame routed
  directly to its lease can cover all simultaneous vector descriptors
  out of its vacated source-buffer allowance. In this separate model
  all 54,870 openings fit without a copy or extra submission. Some
  layouts require multiple allocations, and fewer descriptors can
  increase peak memory.

This [registered analysis](packed-bank-protocol.md) uses the existing
4,608 paired WDBench source schedules and the 48 earlier synthetic
opening geometries. It is an offline study. The original
[credit failures](packed-credit-evaluation.md) and
[positive-policy classification](packed-history-evaluation.md)
remain in force under their own accounting rules.

```mermaid
flowchart LR
    P[Original grants and prices] --> D[Separate descriptor charge]
    D --> T{Local table fits?}
    T -->|Yes| A[Direct at original price]
    T -->|No| B{Can extra calls be paid?}
    B -->|Yes| C[Align more boundaries]
    B -->|No| F[Ordinary read and full copy]
    P --> S[Separate experiment with phase allocation]
    S --> H[Subtract bytes written to lease]
    H --> V[Fund views in vacated source allowance]
```

## A. Direct only when affordable

Retain every admission and replay the same posting in order. At
opening `i` ask for the **fewest** extra submissions `p_i` that
allow all simultaneous descriptors within the remaining policy
ceiling. First take all zero-price opportunities. For a positive
price, either pay it or read ordinarily and copy all `W_i` held
bytes. This fallback already fits the original copy model. A
full-copy charge can overestimate an implementation copying only
the mixed groups.

The decision rule receives cumulative original credit. An admission
using the `free` condition cannot withdraw prior savings. For those
policies use a direct read if paying its price leaves one previously
earned credit in reserve. For `bank` admissions, which may withdraw
earlier savings, take no extra calls before the declared final
request. There use the same reserve. Always allow zero-price choices.
No added submission is charged twice.

This conservative bank restriction is necessary in a model permitting
arbitrary future withdrawal to zero. Any irreversible expenditure
before the terminal step can be defeated by appending a zero-credit
prefix. A stronger promise about future admissions could allow more
spending. The real observations do include violations. The naive
rule applying free spending to both policies overdraws on reverse
order, ring four, gate zero, policies 154 and 158. Both first fail at
zero-based request 58 and accumulate 112 and 102 deficit prefixes
respectively at each endpoint.

### Weighted offline checks

Choose a subset of the positive-price openings maximizing bypassed
bytes, then the number of direct openings, then minimizing extra
calls. Constrain cumulative payments at every request. Keep one final
saving on previously strict streams. Also solve under the stronger
one-credit reserve at every positive prefix. These are separate
optima. The reserve at every prefix is the test used by the causal
control.

The primary solver keeps a best value at each cumulative spend,
removing entries above the current balance after every step. A second
solver enumerates inclusion of the two-call jobs, with a ten-job
verification cap per schedule. Subtract those fixed debits from each
affected prefix. For the remaining unit jobs insert the current
width into a min-heap, then remove the smallest until the current
prefix fits. In descending weight order this heap keeps the maximum
possible count above **each** threshold. For a threshold `w`, the
count updates as the minimum of the adjusted capacity and the old
count plus the indicator of the new job having width at least `w`.
This is the exact prefix rank recurrence. Summing these counts over
positive integer thresholds gives the maximum total weight. Counting
all jobs gives the maximum cardinality as well. Cases violating the
fixed debits are discarded. Both solvers agreed. Just one opening
at full demand carried a double charge. None did at compulsory demand.

### How much can online choice lose?

Let `M` be the payload ceiling after the fixed header and ring.
Any positive price implies less than 48 B remains, so
`M−47 ≤ W_i ≤ M`. When each paid opening requires one extra call
and no three-slice table is forced, the interval sharpens to
`[M−31,M]`. This follows from the **space** constraint, independent
of how frequently a posting reappears.

On free streams with this unit-price geometry, accepting whenever
affordable maximizes count under the stronger prefix reserve.
Balances never decrease, and each update is exactly the preceding
rank recurrence. If the count is `k`, the causal route therefore
loses at most `31k` B against the weighted optimum on paid jobs and
earns at least `(M−31)/M` of its value. Here `M≥3,400` B, giving at
least 99.08%. Against the final-only rule add at most one missed job
worth `M`, since deducting one from the prefix limits changes rank by
at most one. This statement concerns the incremental opportunity
to avoid fallback copies. It does not price CPU or general cache
replacement. With two-call jobs, taking a double before two later
unit jobs can halve the count.

| Fixed choices across both orders | Copied bytes | Copied openings | Schedules using copy | Extra calls |
|---|---:|---:|---:|---:|
| Original full copy | 1,254,672,741 | 54,870 | 3,712 | 0 |
| Direct when free of extra calls | 29,492,272 | 2,155 | 560 | 0 |
| Safe causal control | 29,165,732 | 2,150 | 555 | 5 |
| Offline with prefix reserve | 28,642,312 | 2,146 | 551 | 9 |
| Offline with final reserve | 28,577,004 | 2,145 | 550 | 10 |

The copy counts and volumes agree at both demand endpoints. The
safe control attained the stronger weighted optimum on every free
stream. Four bank runs missed it. At full demand it uses 23,125
vector submissions, compared to 25,280 for direct acquisition
with the original number of calls and unrestricted placement
scratch. Totals pool repeated schedules. They are not the cost of
one corpus pass.

### Preserve the previous screen

Of 138 positive corpus-order and 114 positive reverse-order runs
under the earlier call and copy sensitivity, **four corpus-order
runs need copy fallback**. The narrow model requires the same
15,666 B copy in each, even with full hindsight. These are the
four choices failing by 10 B under direct-only accounting. The 51
original policies positive in both orders are a different subset.
All their 102 runs fit without fallback. No result here changes
the original screening criterion.

## B. Charge the bytes that remain in temporary storage

A separate design reuses budget across a sequential acquisition.
Assume a contiguous immutable V5 posting, unique triples, whole
frames, a single retained interval, and one synchronous submission
at a time. Let `C` be the original temporary byte grant capped by
the posting width. For each physical group write `g` for its width,
`k` for bytes delivered straight to the lease and `t=g−k` for the
temporary bytes. Caller-side descriptors cost `v∈{0,32,48}`.
With the group order fixed, a newly sized temporary buffer and live
vector table can fit jointly if `t+v≤C`.

**Why a full frame suffices.** A [standard V5 triple frame](../crates/triplelight-storage/src/block_codec/mod.rs)
has a 27 B header. At least one packed lane must have positive
width on a full frame of distinct triples. Otherwise both nonleading
columns are constant and every first-column delta is zero. Thus a
complete 256-row frame costs at least `27+256/8=59` B. This proof
uses only one bit per row. Delta coding of the leading column
precludes assuming the full eight-bit distinctness bound per row.

Every mixed group includes either a complete retained frame or the
index's final partial frame as its only retained frame. In the
latter case the group has earlier nonretained bytes and no later
bytes. Its retained interval then consists entirely of that final
frame. Consequently `k≥min(59,W_i)` on every mixed group. If this
bound covers `v` then `t+v≤g≤C`. On the earlier directory every
lease has at least 923 B. The argument certifies all openings
without changing calls or holding bytes, including the four above.
This reasoning does not extend to arbitrary adaptive, referenced,
duplicate-bearing or split-frame layouts. A final 27 B frame after
a 59 B frame gives `59+32>86` for a mixed read with exactly 86 B
available. Fall back if the bound or an exact local check fails.

### Allocation phases

For each group the allowed temporary capacities are precisely
`[t,C−v]`. A single reusable allocation serves consecutive groups
exactly when their intervals intersect. The longest feasible prefix
rule minimizes allocation phases. Removing that prefix from any
solution can only shorten later phases. Ignore all-direct groups
that can run without any temporary allocation.

For one retained interval there are at most two mixed groups, with
any groups between them entirely retained. When the 59 B argument
applies, both mixed groups accept `C−48` bytes. One middle allocation
and at most two pure-temporary outer allocations suffice. This bound
is tight. For group widths `123 | 59,59 | 123` with the third frame
held and cap 123, both outer allocations need all 123 bytes. The
middle needs 59 temporary bytes plus two descriptors. It cannot
share the capacity of either neighbor. Releasing the previous
allocation before the next gives peak 123 B and cumulative
capacity 305 B.

An independent partition DP minimizes phase count, then total
requested capacity and finally simultaneous peak. For each feasible
last phase add one allocation at its maximum temporary width and
charge that width plus its largest vector table. An entirely held
phase needs no allocation. Use the best prior prefix for this
lexicographic order.

| Earlier 48 opening geometries | Calls | Vectors | Descriptors | Temporary allocations | Cumulative capacity B | Sum of simultaneous peaks B |
|---|---:|---:|---:|---:|---:|---:|
| Fixed full scratch only | 452 | — | — | 48 | 3,000,212 | 3,000,212 |
| Scoped forward | 452 | 54 | 113 | 42 | 2,006,911 | 2,008,303 |
| Scoped descriptor minimum | 452 | 40 | 84 | 42 | 2,028,214 | 2,029,366 |

All six whole-demand leases use zero temporary allocations. The
other 42 need one. Every modeled peak falls below the previous
temporary grant. However, minimizing descriptors increases
simultaneous peak in six cases and improves four, with 38 ties.
For the prefix fixture at cap 131,072 the peak rises from 62,666
to 101,964 B despite fewer descriptors overall. A sum of local
peaks is a comparison over repeated cases, never an RSS estimate.

These are geometric capacities, conditional on a scoped allocator
and correct routing into compact temporary slices. The earlier
native worker used full scratch and fixed views. Live leases,
decoder state, allocator rounding, stack frames beyond the charged
descriptors, kernel buffers and concurrently active requests are
separate. No heap or throughput observation is implied.

## Reproduction

The [anonymous archive](../bench/results/vldb-packed-acquire/bank.json.gz)
retains every control, copy fallback, placement, insufficient prefix
and both phase plans. Ordered rows use the same keys and exposure as
the credit study. A path digit gives the extra direct price and
`-` denotes a copy. Bills list copied volume, copies, extra calls,
descriptors, vector submissions and local peak. Failure indices
are zero based. The complete-direct and naive paths are diagnostics.
A shortage does not imply that an over-budget read was issued.

```sh
p=bench/vldb/wdbench
a=bench/results/vldb-packed-acquire/bank.json.gz
python3 -B "$p/bank_study.py" new-bank.json.gz
python3 -B "$p/bank_replay.py" "$a" > bank.json
python3 -B "$p/bank_replay.py" new-bank.json.gz > new-bank.json
cmp bank.json new-bank.json
shasum -a 256 "$a" bank.json
python3 -B -m unittest discover -s "$p" -p 'test_bank*.py'
```

* Frozen solver `783840b8c79475bba7e3181d0408743f312bc9d8`
* Archive `2ac77ba6f2323359746a5c9c19e72b6d10ad87dc4c30eef218c82e39f2ec6eff`
* Report `7445cc37645a867a14e62ab9cebd3642ddc1c040aaa12629afeb757055d250fb`

All passes ran in one low-priority Python 3.14.5 process at a time
on shared arm64 Darwin. Tests enumerate direct and fallback choices
over three openings and both reserve rules, and allocation splits
on small layouts including insufficient terminal width. No live
store was opened.
