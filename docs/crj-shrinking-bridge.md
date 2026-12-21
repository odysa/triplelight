# Meeting certificates as reverse roles disappear

A shared label present on 191 of 384 reverse roles falls short of a majority.
If the other 193 searches close without ever reaching a demand-bearing source,
the same label covers every remaining role. Simply lowering a threshold on a
frequency sketch can miss the label entirely. Replaying every surviving tape
at each size change can repeatedly scan one very long prefix.

This [reference schedule](../bench/vldb/crj/rectangle_proof/guarded_rebase.py)
recovers every current half-cover by replaying a subset of the retained
reverse tapes. At every prefix the starting sets used for recovery total
**at most three times** the distinct reverse insertions so far. The proof
includes labels on omitted tapes, intermediate cuts, alias collisions,
temporary gap masks and reconfiguration during a paid row.

```mermaid
flowchart LR
    subgraph Before
        A[All reverse classes] --> B[Fixed support threshold]
        B --> C[One or two uncovered classes]
    end
    subgraph After
        D[Unproductive reverse exhaustion] --> E[Remove both demand positions]
        E --> F{Active width halved}
        F -->|yes| G[Sample shortest retained tapes]
        F -->|no| H[Update support and erase gaps]
        G --> I[Verify against all active roles]
        H --> I
        I --> J[Choose one witness on current row]
        J --> K[Visit ordered live gaps]
        K --> L[Replace weighted row]
    end
```

## Interface and scope

Use the [combined guarded order](crj-witness-aliases.md) and the
[retained literal semantics](crj-guarded-bridge.md). A newly opened root
does not count as a positive arrival. The reference handles one fixed
predicate, `+` and active-aware `*`, forward-first paired rounds with ordinary
meetings, and complete retained sets. Neither axis is evicted. Without
meetings the ordinary controller runs unchanged.

Let `m,n` be the selected source and target slots. A class contributes one
primary position and at most one more for a guarded diagonal collision.
Let `q` count original target classes and `G` the nonempty diagonal class
cells. Let `P_F,R` count distinct positive literal insertions into the forward
and reverse tapes and `P=P_F+R`. Each incidence includes its tape identity.
These are counters of active data structures, with costs for membership
and iteration. Physical probes, memory residency and latency require a
separate evaluation.

A reverse class is retired exactly when it exhausts and has no arrival in
any demand-bearing source class. Its nonempty-path contribution is zero.
An active-domain star identity was already paid outside this service. No
future pair with that class can advance either tape. Remove both selected
positions, when present, from a global live roster. A class can retire only
once. A role with even one arriving source owner remains active, including
if the corresponding selected pair has zero residual mass.

## Exact recognition from light tapes

Define an epoch by its initial active class set `X` of size `A`. Start a
new one when the remaining count `a` first satisfies `2a≤A`, ending the
service at zero. Within an epoch choose the shortest `A−floor(A/8)` reverse
sets by current cardinality once, breaking ties by initial position.
The set of anchors stays fixed, including the retained prefixes of anchors
that later retire. [Selection](../bench/vldb/crj/rectangle_proof/guarded_epoch.py)
uses groups of five on positive lengths, bypassing selection when enough
sets are empty. Group medians leave at most `7A/10+O(1)` on either strict
side, giving linear worst-case comparison work. Zero lengths take two
simple scans in the bypass case.

At any active cut a qualifying label occurs on at least `ceil(a/2)` classes
and therefore has at least

```text
d = ceil(A/4) − floor(A/8) ≥ A/8
```

anchor occurrences. Initialize the [frequent-item service](crj-guarded-bridge.md)
from the anchor sets. Continue feeding distinct new occurrences on those
tapes only. Nomination is permanent within the epoch once the approximate
counter reaches `ceil(d/2)`. Verify a nominee against the retained sets of
**all** active roles and thereafter update it on every new insertion,
including on the omitted roles. A skipped tape affects the exact score and
the gaps just like any other tape. Its labels need not enter the sketch.

For completeness, the sketch begins when its input reaches `d`. At a
rebuild horizon `T` twice the initial input or twice the previous horizon,
use `floor(2T/d)` counters. Each full cancellation consumes one more item
than the counter count. Before the next rebuild this can happen strictly
fewer than `d/2` times. Every unpromoted label has therefore lost fewer
than `d/2` occurrences. A label with `d` occurrences is necessarily promoted.
Replay skips existing exact labels and updates an existing nominee before
a triggering live insertion is replayed. The construction uses
[Misra–Gries cancellation](https://www.cs.utexas.edu/~misra/scannedPdf.dir/FindRepeatedElements.pdf)
and exact confirmation. No probabilistic error is admitted.

Maintain support and covered position count. On reaching current half
coverage, create a [deletion-only mask](crj-gap-masks.md) of missing active
positions in the epoch's compact order. Arrival on a missing reverse tape
erases all its positions. Each retirement examines every exact record.
It subtracts one support if present, otherwise erases the missing positions
from an installed mask. Check the new denominator on **every** record.
A declining fraction can make a label ineligible without invalidating
its mask, since its formerly covered live positions remain covered. Keep
that mask, update it and offer it again if it requalifies.

## Amortization and memory

Write `X_j` for the active set at an epoch start and `A_j` for its size.
After three halvings `|X_{j+3}|≤floor(A_j/8)`. Use empty sets past the
end of any measured prefix. The anchor cost, measured by the total
starting lengths, is at most the total length of the sets in
`X_j ∖ X_{j+3}`. Indeed the chosen number of shortest sets is no greater
than the cardinality of that difference. Replacing the latter lengths
by their final values can only increase the bill. Each class contributes
to at most three such differences because active sets are nested. Thus

```text
sum of starting incidences  ≤ 3R
sum T_j                     ≤ 4R
sum A_j                     ≤ 2q
```

where `T_j` now denotes the total anchor input of epoch `j`, including
new insertions. Actual sketch replays within an epoch sum to at most
`4T_j` by geometric growth. A rebuild visits `O(A_j)` tape headers only at
input size at least `d≥A_j/8`, so those header visits are also linear in
`T_j`. Every exact record needs at least `A_j/16` distinct input items.
Their number is at most `16T_j/A_j`. Consequently each of the following
costs `O(T_j)` for the entire epoch.

* Verify every nominee against up to `A_j` active class sets.
* Install at most one mask per record, scanning at most `2A_j` selected
  positions and paying for every eventual erasure.
* Rescore all records against the held forward tape at each retirement.
  This includes clearing the previous winner and recomputing after a reset.

The initial selection, compact translation tables and their rebuilds add
`O(q)` over all epochs. The recognition service therefore costs `O(q+R)`
expected dictionary and word operations, plus the cost of querying it and
walking its outputs. Constant expected dictionary probes are assumed.
No label-dependent randomness is needed for correctness.

For word width `W`, the current epoch's record headers and sketch use
`O(1+T_j/A_j)` words. A single mask has at most `O(A_j+W)` bits by the
dense option. Compact position translations, live links and selection
scratch use `O(q)` words. At most one old mask and translation array survive
a reset for the row currently on the stack. The auxiliary bit bound is

```text
O(qW + T_j + W T_j / A_j).
```

Here each label ID and rank fits a word. The tapes, their membership
tables, the existing guarded factors and numeric count fields are external
to this bound. Small active widths can leave many candidate headers.
The `bounded` policy switches permanently to the negative roster below
64 active classes on the 64-bit implementation. In general switching below
`W` gives `O(qW+R)` auxiliary bits. After that cut at most `2(W−1)` live
slots per row remain. Even allowing the original row iteration to continue
over `n` old positions, this adds at most `2(W−1)m+n` claims relative to
the always-on service.

## Exact settlement on the guarded order

1. Track the currently held qualifying label with smallest live missing-slot
   count `M`, breaking ties by label ID. A tie at zero is immaterial. Probe
   the index on each new forward arrival and check held forward membership
   on a reverse offer. A promoted source position scans its own retained
   forward set once. Re-score after every retirement or epoch change. Only
   the newly arrived label can improve between those changes.
2. At an ordinary reconsideration, give the combined direct fold first
   priority. Even if the roster skipped closed targets, use the **original**
   successor ordinal to decide that fold. The first retirement can occur
   during an ordinary loop. Its old iterator can safely finish the row.
3. With `L` original positions in the remaining suffix, activate a witness
   only when `s(L−M−1)≥M` for a fixed positive integer `s`. Pin the label,
   its mask and translation. Visit surviving missing positions in order
   starting at the original cut. Keep identity tests and all ordinary
   zero-payment calls. Never filter a slot merely because a different
   representative pays for that class. Stop at forward exhaustion.
4. During a visit the pinned mask may lose positions, which an active walk
   handles. If width halves, retain just this mask and translation from
   the previous epoch. In that frozen representation a later positive can
   leave an unnecessary ordinary call. Every formerly covered position
   remains true. Skip newly closed classes using the actual tape state.
   The verifier includes resets during a suspended settlement.
5. Replace the whole row's provisional contribution by its live positive
   ceiling less the negative class charges. Iterate the surviving missing
   positions again and charge a negative exactly at its designated paying
   pair. At forward exhaustion test the target class in the completed
   forward owner set. Otherwise a negative requires reverse exhaustion
   without the row owner. Exclude all globally closed classes from the
   ceiling and any negative corrections.

For `*`, let the positive charge of a class pair be the product of its
masses less their common-term diagonal. Identities are already separate.
For a primary row the ceiling multiplies its source mass by remaining
target mass, subtracts surviving diagonals and removes any charge assigned
to the promoted row. A promoted row gets only that charge. Re-examining the
diagonal costs at most `G` tests over the primary rows. A promoted row
checks the same single collision directly. The arithmetic guard requires
the maximum source-class mass times total target mass to fit the existing
unsigned accumulator. Otherwise the optional controller declines before
processing the product. A baseline overflow is preserved as a failure.

**Chronology.** Retirement can skip only a negative known on the retained
reverse prefix. Every skipped witness position has an existing literal
meeting. These statements also hold for aliases. The unmodified paired
controller would issue no paid event for either kind of skipped cell.
The combined forward fold is tested before the cut. If forward exhaustion
later occurs during settlement, no remaining query in that row can advance
a tape. Thus every explicit claim is a subsequence of the baseline claims
and the ordered paid sequence is identical, including both halves of each
round. Recomputing the ceiling and checking each remaining paying position
proves equality of weighted totals. No multiplication by the number of
distinct path witnesses occurs.

**Walk charge.** Let `S` be the number of avoided claims. If a settlement
ends with the forward tape open, the baseline could not have used the
forward fold in its suffix. It would have tried at least `L−1` claims,
as at most one position is the current literal identity. The settlement
tries at most `M`. Its two mask walks therefore cost `O(1+sΔS)` plus
erasures already accounted for. If the forward tape exhausts, its final
owner set contains at least the `ceil(a/2)` classes reached by the held
witness at activation. There were at most `2 floor(a/2)` missing slots.
Consequently `M≤2|F.first|` and the two possible selected rows of that
source class contribute at most `4|F.seen|` initial mask positions.
Summing over all rows gives

```text
open_load ≤ sS,    closed_load ≤ 4P_F.
```

Let `V` denote the actual claims issued. Forward membership offers, exact
rechecks, roster walks, settlement, diagonal repair and detector processing
together require `O(m+n+G+P+V+sS)` operations, assuming expected constant
dictionary access. In particular the live roster has a per-visit price.
This count excludes ordinary traversal, ordinary claim probes, initial
factor construction and the native byte cost of any index. The reference
still dispatches a hook per event. Include `O(E)` for that dispatch if
it cannot be attached to the existing fresh-insertion and terminal paths.

## Why the light subset matters

For a power of two `q≥8` use one source `s` and targets `t₀,…,t_{q−1}`.
Take `q` private paths `s→d_i→a_i`, `q` paths `w_i→u_i→t₀`, the direct
edge `s→t₀` and `p_j→t_j` for each `j>0`. In both orientations order IDs
as in [heavy](../bench/vldb/crj/rectangle_proof/guarded_window_cases.py),
with all `d_i<t₀` and `u_i<s`. The continuations keep the required first
neighbors distinct in `Marks`. The first pivot reaches the direct endpoints
after `q+1` paired rounds. Each remaining reverse tape consumes one predecessor
and a list end, with enough forward continuations to stay live. Thus the
count is one, `E=6q−2`, `P=4q` and `R=2q`.

At every halving the surviving first target has `q+1` entries. All other
survivors are empty. Full replay charges `(q+1) log₂ q` starting incidences.
Light replay omits the long tape while `A≥8`, paying exactly `3(q+1)` at
widths four, two and one. This separates the two concrete replay policies.
It is not a lower bound on every method for discovering half-covers.

| Width | Full starts | Light starts | Bounded starts | Full sketch replay | Light sketch replay | Bounded sketch replay |
|---:|---:|---:|---:|---:|---:|---:|
| 128 | 903 | 387 | 0 | 1,129 | 679 | 243 |
| 4,096 | 49,164 | 12,291 | 0 | 56,334 | 21,516 | 9,176 |

The starts are input cardinalities used by the recovery proof. The sketch
replay columns count actual enumerations, including replays of those starts
and later doubling. Do not add both columns as separate scans. Every
controller still issues all `q` claims on this example.

## Verification and limits

The [mask checks](../bench/results/crj-rectangle-proof/window-mask-checks.json)
are independent of reachability. A second [service audit](../bench/results/crj-rectangle-proof/window-epoch.json)
enumerates 436 small streams and 30 seeded streams including active
retirements. Both the full and light implementations match an explicit
set oracle at 71,502 label thresholds each.

The [reachability checks](../bench/results/crj-rectangle-proof/window-checks.json)
cover 24,576 three-term settings and 5,000 seeded larger settings. There
are ten arms including the baseline. The verifier independently computes
the raw weighted closure. It compares every ordered event and explicit
claim subsequence and checks the load inequalities. It tests all six
projections, direct and meeting schedules, star identities, loops,
disconnected terms, overlapping classes, hidden cycles and zero weights.
Separate arithmetic tests retain 54 fallback successes and 54 true
overflow declines. Full and light recovery give identical claim lists.
The static `ef`, `dense` and `auto` controls give identical schedules.

Here `combined` is the previous controller, `renew2` the two-gap witness
intersection, `auto` the best payload for a single witness missing at most
half of the original classes, and `closed` the same with permanent negative
retirement. `light` changes the threshold with the active width. `bounded`
stops below 64. `slack3` uses `s=3` in place of one. All rows below count
claims on generated instances, including zero-payment calls.

| Case | Paid events | combined | renew2 | auto | closed | light | bounded | slack3 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 384, 7 omissions | 4,584 | 147,456 | 147,456 | 4,958 | 2,277 | 2,277 | 2,277 | 2,277 |
| 384, 192 omissions | 4,212 | 147,456 | 147,456 | 147,456 | 1,998 | 1,995 | 1,995 | 1,995 |
| 384, 193 omissions | 4,210 | 147,456 | 147,456 | 147,456 | 73,537 | 1,994 | 1,994 | 1,994 |
| 384, 288 omissions | 4,014 | 147,219 | 147,219 | 147,219 | 37,057 | 1,799 | 1,799 | 1,799 |
| 127, 64 omissions | 1,384 | 16,129 | 16,129 | 16,129 | 8,065 | 645 | 8,065 | 645 |
| 127, promoted target | 1,454 | 32,131 | 32,131 | 9,034 | 906 | 906 | 906 | 906 |
| 64, suspended chain | 2,234 | 4,096 | 4,096 | 4,096 | 763 | 763 | 2,358 | 411 |
| 384, two lanes | 446,202 | 99,728 | 99,728 | 99,728 | 99,728 | 99,728 | 99,728 | 99,728 |

In the 193-omission case `light` avoids 434,010 ordinary horizon and meeting
membership tests. It adds 1,718 anchor checks, 1,600 owner lookups, 2,733
witness offers, six held-forward tests, 191 support checks, 191 slot checks,
1,662 replayed entries, 2,745 weak counter probes, 2,152 cancellation reads,
2,993 mask word reads and 797 mask word writes, among other counters.
A zero-mask exit can still require an aggregate calculation. The
[series](../bench/results/crj-rectangle-proof/window-series.jsonl) retains
the individual ledgers. A rank comparison, hash lookup, payload write
and native path event have different implementation costs.

Two lanes are a substantive loss. The light detector saves zero claims
yet performs 295,680 support memberships, 295,296 slot memberships and
152,262 mask reads. In the three-term exhaustive run, 5,592 claims are
removed at a cost including 78,935 mask reads alone. If 63 classes survive
the cutoff can lose most of the benefit. The observed 127-wide example
illustrates this directly. The reference does not select a production
default.

## Reproduction

Run on CPython 3.14 from the repository root. The first line of each JSONL
record set defines its per-arm column order. Pass `--raw` with `--profiles`
for explicit keys, with absent fields read as zero. Set `G15_WORKER` to the
frozen G15 executable at revision `19ea09492d0bc2d21b74e728a04e0c09177d0d57`.
The [native baseline receipt](../bench/results/crj-rectangle-proof/window-native.json)
compares 212 selected and combined controls on 37 generated graphs against
the Python baseline. The additional policies execute only in the reference.
A rebuilt worker can differ in binary hash. Check the normalized payload
and failure fields separately in that case.

```sh
work=$(mktemp -d)
pkg=bench.vldb.crj.rectangle_proof
python3 -B -m "$pkg.guarded_epoch_checks" > "$work/epoch.json"
python3 -B -m "$pkg.guarded_window_checks" > "$work/checks.json"
python3 -B -m "$pkg.guarded_window_checks" --profiles > "$work/series.jsonl"
python3 -B -m "$pkg.guarded_window_checks" --heavy > "$work/heavy.jsonl"
python3 -B -m "$pkg.guarded_native" --window "$G15_WORKER" "$work/requests" > "$work/native.json"
for file in epoch.json checks.json series.jsonl heavy.jsonl native.json
do
  cmp "$work/$file" "bench/results/crj-rectangle-proof/window-$file"
done
```

The [heavy series](../bench/results/crj-rectangle-proof/window-heavy.jsonl)
tests every power of two from eight through 4,096. Native verification uses
only the four sizes specified by `guarded_window_cases.native`. No values
in this note are WDBench latency or throughput measurements.
