# Prefix-safe decisions without advance knowledge

The strongest observed reduction in corpus order is **458,774 B**
of guaranteed source payload and seven grouped reads. It takes
**1,412,304 B** in acquisitions to do that. Of the 38 captures,
33 never serve a hit. Their 1,122,306 B alone exceed the savings.
No registered choice in either order both saves a call and avoids
more payload than it copies. An ordinary scan remains the default.

This [registered study](packed-causal-protocol.md) transfers the
[offline schedule](packed-placement-evaluation.md) to causal decisions.
Both the 170 forced source scans and their reverse were known. The
results describe an offline replay of those two input orders. They
do not measure throughput or establish a workload-independent choice.

## What changes

```mermaid
flowchart LR
    subgraph Earlier
        A[Full future schedule] --> B[All legal lifetimes]
        B --> C[Select disjoint intervals by cumulative calls]
    end
    subgraph Causal
        D[Current request only] --> E[Check resident overlap]
        E -->|Miss| F[Enumerate a whole core or ordered edge offers]
        F --> G[Check call credit and remaining copy allowance]
        G --> H[Fill, hold or release]
        E -->|Hit within budget| I[Reuse verified frames]
        H --> J[One entry and two counters]
        I --> J
        J --> E
    end
```

The causal worker can inspect the current request's directory only.
A prefix and suffix iterator merge offers by decreasing payload. Once
a feasible width appears the worker finishes its ties and then stops.
Cold and hypothetical immediate repeat prices must both be affordable.
The latter checks feasibility on an identical repeat. It predicts no
particular access. A held slot may be replaced only on a miss. A hit
uses the immutable frame with the same validation and clipping assumed
by the offline model. A real implementation would still need to verify
identity, validity, transient ownership, cancellation and end-to-end cost.

An idle slot holds two 64-bit counters. A filled slot pays 176 B in
modeled metadata including those counters and the score, plus its
complete frame payload. The earlier 589,048 B net pool, directory,
demand bounds and adjustable grants are unchanged. The Python control
object's heap, execution CPU and target reads are outside this logical
account. An empty slot and no controller both cost exactly 220 grouped
calls in each order. Their lower and upper bounds agree on every request.

### Prefix certificate

Write `L` for the lower bound on calls for the empty-slot reference
and `C` for the upper bound on calls after an active decision. Missing
a true clip can only reduce the credited bytes. Removing the known
resident interval from the upper span leaves at most two contiguous
outside demands, each safely priced by grouping at the conservative
cap. Charging an unused slot reduces that cap even on unrelated scans.

Initially the call bank is zero. An active step requires `C ≤ L + bank`
and replaces the bank by `min(2^64 − 1, bank + L − C)`. An idle step
uses the identical reference route and leaves the bank untouched even
if rank bounds differ. Induction keeps the bank nonnegative and at most
the true cumulative call saving. The free arm additionally requires
`C ≤ L` for every active step. In the bounded copy arm let `P` denote
the slot payload limit. Stock begins at `P` and becomes
`min(P, stock + saved − copied)`, with no fill exceeding current stock.
Consequently every completed prefix has `copied ≤ P + saved`. In a
fixed-width implementation these inequalities require checked or
saturating arithmetic before each assignment.

Rent gives a separate local guarantee. It starts each lease with a
score equal to its copied payload, adds credited hits up to `P` and
debits each declined eligible offer when holding. A debit must fit.
The sum of those declined widths during that lease cannot exceed its
initial payload plus realized savings. Candidates refused by other
guards, future value and the cost of replacing a useful lease are
outside this guarantee.

## A limit of copy-funded caching

Consider phases of `k ≥ 2` distinct fresh keys followed by one
independent uniform repeat of a key in that phase. Each key has a
disjoint one-frame payload of `w` bytes. No key carries into another
phase. Every cold scan takes one call even while holding one entry.
A hit takes none and always saves `w`. Acquisitions are made only
from the current scan. A current request cannot recover already
discarded frames for free.

After the fresh prefix a causal one-slot controller has the same state
for all continuations. Even with randomization its expected saving on
that phase is at most `w/k`. For two keys the concrete common prefix
`A B` can be followed by either `A` or `B`. The offline schedule
captures the recurring key on its first scan and saves one call and
`w` bytes on either continuation, with no prefix debt. A deterministic
one-slot controller misses at least one continuation.

There is a stronger limit when copies need to be funded. Let `X_j` be
the resident payload from phase `j` just before its final request.
Condition on all past events and private randomness. Expected saving
on that request is at most `X_j/k`. Since phases have disjoint fresh
payloads, `Σ X_j ≤ copied` on every execution. A copy rule allowing
`copied ≤ P + α saved` with `0 ≤ α < k` therefore gives

```text
k E[saved] ≤ E[copied] ≤ P + α E[saved]
E[saved] ≤ P / (k − α).
```

For the registered rule `α = 1` and `P ≥ w`, the offline schedule
saves `n w` after `n` phases while respecting the same copy budget.
Hence no positive constant fraction of that savings objective, even
with fixed additive slack, is guaranteed by a causal policy. The bound
is tight in the limit for `P = w`. Buy one key per phase until the
first miss. Each hit funds the next attempt, giving expected savings
`w (1 − k^(-n)) / (k − 1)`. The tests enumerate every acquisition
schedule within phases for small `k`. This is a limit on **saved
payload**, with this information and copy model. It says nothing
comparable about the ratio of total read volumes or elapsed time.

## All registered choices

Each order crosses six ceilings, two candidate geometries, four
replacement rules, two call rules and two copy rules. The table gives
the largest guaranteed saving in bytes among the 16 choices per copy
rule at that ceiling that also reduce calls strictly below 220. A dash
means no such choice. Maxima are descriptive and chosen after replay.

| Ceiling KiB | Corpus open | Corpus bounded | Reverse open | Reverse bounded |
|---:|---:|---:|---:|---:|
| 4 | 3,793 | 3,793 | 3,793 | 3,793 |
| 8 | — | 3,793 | 6,461 | 13,429 |
| 16 | 16,060 | — | 16,060 | — |
| 32 | 150,258 | — | 150,258 | — |
| 64 | 458,774 | 3,793 | 426,694 | 6,461 |
| 128 | 400,399 | 31,042 | 392,651 | 3,793 |

| Outcome among 192 choices | Corpus | Reverse |
|---|---:|---:|
| Strict call and payload reductions | 49 | 59 |
| Positive payload saving at unchanged calls | 31 | 67 |
| No hit | 112 | 66 |
| Distinct complete traces | 84 | 89 |
| Distinct triples of calls, saved and copied | 65 | 76 |
| More saved than copied | 0 | 10 |
| More saved than copied and fewer calls | 0 | 0 |

The strict maxima use 64 KiB whole cores with open copies. Large
in corpus order reaches 38.01% of the 128 KiB offline prefix figure,
while Rent in reverse reaches 38.49%, spending 1,968,304 B in 64 fills
for 426,694 B saved and 214 calls. Large in reverse falls to 287,128 B.
Rent in corpus order saves 421,816 B. With equal 128 KiB ceilings
the strongest observed strict results recover 33.17% and 35.42% of
the two offline figures. Both use open edge Rent without spending
earlier call reductions and both test 9,441 alternatives. These ratios
compare observed objectives to the corresponding known future schedule.
A separate geometry check found no same-owner hold during a miss,
so there is no bypassed intervening use to reconcile in these traces.

Allowing call credit to be spent changes seven of the 96 paired arms
in each order. All seven spenders incur more calls than their free
counterparts. Guaranteed savings fall on four corpus pairs and one
reverse pair, never rising. For example, 128 KiB open edge Rent in
corpus order falls from 400,399 B and 215 calls to 286,925 B and
220 calls. More choice under a greedy rule can hurt later access.

The strongest reverse result under a one-for-one copy sensitivity
uses an 8 KiB edge Stay arm. It copies 7,881 B once and saves
132,542 B over 17 hits. Calls stay at 220. Both call and both copy
variants agree on that outcome. In corpus order the best one-for-one
difference is zero. Bytes read and bytes copied are separate resources.
The sensitivity is an accounting comparison without a measured price.

## Reproduction and independent checks

The [anonymous archive](../bench/results/vldb-packed-source-fences/causal.json.gz)
contains all 65,280 transitions in 173 distinct traces, including
offer counts, missed opportunities, credits and occupancy. All
registered executions completed. The producer was publicly pinned at
`2dd48664368464476dc1766e843fcff53cc7841c` before transfer.
One low-priority Python 3.14.5 process on shared arm64 Darwin read
the same frozen sparse geometry. No store or VM was accessed during
transfer. The public replay independently reconstructs every decision
and prefix ledger using the anonymous price quotes. It verifies the
prior placement archive and preserves equivalent arms separately.

```sh
p=bench/vldb/wdbench
a=bench/results/vldb-packed-source-fences/causal.json.gz
shasum -a 256 "$a"
python3 -B "$p/causal_replay.py" "$a" > causal-report.json
shasum -a 256 causal-report.json
python3 -B -m unittest discover -s "$p" -p 'test_causal*.py'
```

* Archive SHA-256 `67966074323e47537ed6b46fce1b4c54c8e50cc6df03cf245c6c4a74c9c99d28`
* Reconstructed report SHA-256 `9d4341c819d90bb82ac9eaf00e1cb76f152811118f72b58e0aaf997797f63318`

The [original inputs](../bench/results/wd-native-routing/README.md)
also allow a second check. It enumerates all 25,937 possible edge
extents per order directly, groups calls from the opposite end,
reconstructs the retained key and exact extent, checks the best
offer and verifies the claimed number of tests. All 32,640 steps
in each order passed. Anonymous prices alone cannot prove that
private geometry.

```sh
python3 -B "$p/causal_check.py" "$WDBENCH" "$WDSTORE"
python3 -B "$p/causal_study.py" "$WDBENCH" "$WDSTORE" new-causal.json.gz
python3 -B "$p/causal_replay.py" new-causal.json.gz > new-report.json
cmp causal-report.json new-report.json
```
