# Arbitrary compressed intervals under a prefix call budget

The [edge-only comparison](packed-lifetime-evaluation.md) left
3,447 B between the guaranteed saving and an optimistic relaxation
in corpus order. The exact optimum for the registered conservative
cost model is **1,250,973 B**. Moving a cut into the posting
recovers 888 B. The remaining 2,559 B belong to the relaxation.

Requiring the schedule to stay within the baseline after every
completed request reduces the optimum to **1,206,984 B**. It
retains 96.48% of the terminal optimum in corpus order. The same
condition costs 177,211 B in the reverse control. Order matters even
with complete advance knowledge.

| Order | Constraint | Edge lower bound B | Exact B | Grouped calls | Peak excess calls |
|---|---|---:|---:|---:|---:|
| Corpus | Terminal | 1,250,085 | 1,250,973 | 219 | 3 |
| Corpus | Every prefix | 1,206,495 | 1,206,984 | 218 | 0 |
| Reverse | Terminal | 1,285,724 | 1,285,724 | 219 | 6 |
| Reverse | Every prefix | 1,108,438 | 1,108,513 | 213 | 0 |

These values are optimal for the stated **guaranteed** payload
objective, with calls priced conservatively. They are conditional
on 170 forced source scans, a fixed 128 KiB slot ceiling, 176 B
modeled entry overhead, a single complete interval per selected
lifetime and the [same physical bounds](packed-core-evaluation.md).
Exact runtime demand, elapsed time, targets, decoder CPU, memory
copying and concurrency are outside this comparison. Both orders
were known before the [protocol](packed-placement-protocol.md).

## Why terminal and prefix credit differ

Let `d` denote a lifetime's signed change in grouped reads. Let `p`
be the largest cumulative change after any request within that
lifetime, including an initial zero. A schedule arriving with signed
excess `x` can take the lifetime under the prefix rule only if
`x + p ≤ 0`. It leaves with excess `x + d`. The terminal rule checks
only the final sum, which must be at most −1 under either rule.

In the corpus terminal witness the six changes are −1, −1, −4, +7,
+1 and −3. Observing only lifetime endpoints reveals a peak of two
calls, as in the earlier study. The fifth lifetime enters at +1 and
has an internal peak of +2. The true peak of this conservative
schedule is **three**. A terminal certificate permits temporary debt.
A prefix certificate requires the savings to have been earned already.
Neither objective removes knowledge of future reuse.

The zero-resident upper and lower grouping bounds coincide at 220.
Every upper component dominates its matching lower component, so
equality holds request by request. This allows the prefix comparison
to subtract the same pointwise baseline throughout.

## Bounded proof search

```mermaid
flowchart LR
    subgraph Earlier
        A[Prefix or suffix of first scan] --> B[Best terminal schedule]
        C[Independent width relaxation] --> D[Optimistic bound]
    end
    subgraph Search
        E[All start and end pairs] --> F[Box charge and call bounds]
        F --> G{Could improve either objective?}
        G -->|Yes| H[Split or evaluate singleton]
        G -->|No| I[Keep covering bound]
        H --> J[Feasible schedules]
        I --> K[Joint upper bound]
        D --> K
        B --> J
        J --> L[Compare both optima]
        K --> L
    end
```

For each of 268 possible lifetimes place the retained interval
`[a,b)` inside the first compulsory span. Keep only positive
whole-frame widths that fit the ceiling including metadata. The
placement changes grouping on every intervening scan because
its charge reduces the available space. It removes only the
intersection with that key's later requests.

### Box bound

A rectangular range of starts and ends has a least affordable width
among its legal pairs. If none fits, exclude it. Otherwise use that
least charge for all scans, so every admissible read cap is at most
the one used by the bound. Every possible retained interval lies
inside the union from the least start to the largest end.

For an intervening request without a hit, group at the best cap.
For a possible hit, the portions outside this union are compulsory
residuals of the priced span. Count their two greedy partitions
separately. The remaining volume after removing at most the box's
maximum affordable payload gives another lower bound after division
by the best cap and rounding up. Take the larger valid count.
For the objective, credit at most that same removable payload or
the intersection with the visible span, whichever is smaller.

All per-request call bounds hold simultaneously as inequalities.
Summing gives a lower bound on `d`. Applying the maximum to the
prefix sums of the same lower bounds gives a lower bound on `p`.
Both bounds favor the search, while the byte estimate is an upper
bound. The cheapest charge and largest removable payload need
never coexist in one real placement.

### Dominance and interval combinations

One placement dominates another in a lifetime when it needs no
larger `d` or `p` and saves at least as many bytes. An incoming
balance feasible for the second then remains feasible for the
first. Its outgoing balance is no worse. Replacing such choices
preserves both objectives.

For each box the search also examines optimistic disjoint prefix
and suffix schedules from the prior relaxation. If even the box and
those schedules cannot improve an incumbent, retain its optimistic
bound for the final certificate. Otherwise split it or price the
singleton exactly. The search keeps a lower frontier of attainable
placements for each lifetime.

The upper certificate combines the retained box bounds with the
[earlier relaxation](packed-lifetime-evaluation.md#optimality-and-uncertainty).
Any useful real placement covered by an unresolved box has an
optimistic alternative in each set. Take the larger lower bound
on calls and peak excess, and the smaller upper bound on saved
bytes, over every pair of alternatives. The resulting set still
covers that placement. A neutral option with zero savings is
dominated by skipping the lifetime. A censored lifetime uses the
original relaxation as its entire upper set.

Solving the same disjoint scheduling problem with the feasible
frontiers below and the combined frontiers above gave equal
values in all four cases. The pruning heuristic need not be trusted
to establish this last comparison. The separate geometry check
verifies coverage by the emitted frontiers and the public replay
solves the full combination before pruning by observed score.

## Search size and audit

| Order | Legal frame intervals | Visited boxes | Singleton evaluations | Censored boxes |
|---|---:|---:|---:|---:|
| Corpus | 12,021,197 | 5,120 | 3 | 0 |
| Reverse | 12,022,189 | 153,314 | 181 | 0 |

The limit was 500,000 boxes per order. A second pass recovered
all 2,756 edge offers and 2,762 accepted offers from their widths
and independently evaluated every intervening request. It covered
the same 24,043,386 legal placements in 157,882 boxes by checking
the final frontiers directly. The first public replay draft accessed
a missing split counter on unsplit roots. The corrected checker
treats that sparse count as zero and requires exactly one visited
node in each such tree. Tests retain this case, a deliberately
censored tree, a six-byte interior choice improving a small optimum
from 13 to 14 B, and another instance dropping from 22 to 17 B when
temporary debt is disallowed.

The solver was published before transfer at
`2096ede3de179e5f1abfc4e74eac1cac01deea1d`. Replay used the same
frozen private rank receipts under a single low-priority Python 3.14.5
process on shared arm64 Darwin. The [anonymous certificate](../bench/results/vldb-packed-source-fences/placements.json.gz)
and prior archive suffice for the backward scheduling checks.

```sh
p=bench/vldb/wdbench
a=bench/results/vldb-packed-source-fences/placements.json.gz
shasum -a 256 "$a"
python3 -B "$p/placement_replay.py" "$a" > placement-report.json
shasum -a 256 placement-report.json
python3 -B -m unittest discover -s "$p" -p 'test_placement*.py'
```

* Certificate SHA-256 `d9f45c2f1f5c1fd934cb31f4c98d107c0ffe8fa23a8d5e84f1af04a16909474b`
* Reconstructed report SHA-256 `9f8bd8665d0bc8f93f4da22fd40ec7447078c0adb22fbbe510164c4dfe414efd`

Using the [original inputs](../bench/results/wd-native-routing/README.md)
also verifies geometry and reproduces the search.

```sh
python3 -B "$p/placement_study.py" "$WDBENCH" "$WDSTORE" new-placements.json.gz
python3 -B "$p/placement_check.py" "$WDBENCH" "$WDSTORE" new-placements.json.gz
python3 -B "$p/placement_replay.py" new-placements.json.gz > new-report.json
cmp placement-report.json new-report.json
```
