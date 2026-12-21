# Sharing a pair of witnesses across guarded rows

A literal shared with half the reverse tapes can cut a product in half.
If the other half has a second shared literal, visiting those positions
again on every row can still be quadratic. The second literal may only
arrive **during** a paired round. It may be different on every other row.

The [reference](../bench/vldb/crj/rectangle_proof/guarded_pair.py) stores
the remaining obligations of two labels, once verified against the live
target positions. On the cyclic example below with seven companions and
256 positions per shore, explicit claims fall from 65,536 to 1,522 and
gap scans from 64,770 under the single witness to 2,026. All variants
still pay the **same 5,088 traversal events**. These are logical prices
on generated inputs. The Rust measurements here validate the two existing
guarded controls. The pair policy runs in the independent Python model.

```mermaid
flowchart LR
    subgraph Before
        A[Qualifying label] --> B[Two scans of ordered gaps]
        B --> C[Weighted replacement]
    end
    subgraph After
        D[Qualifying label] --> E[Probe held forward labels]
        E --> F{Saved pair available}
        F -->|yes| G[Check saved residual positions]
        F -->|no| H[Advance next ordinary gap]
        H --> I[Finish the whole paid round and claim]
        I -->|new hit| G
        I -->|continue| H
        I -->|finished| J[Verify companion in final debit pass]
        G --> K[Weighted replacement]
        J --> K
    end
```

## What the cache certifies

Use the [same guarded product](crj-witness-aliases.md) and the
[shrinking reverse roster](crj-shrinking-bridge.md). One fixed predicate,
`+` or active-aware `*`, retained paired breadth-first tapes, and literal
meetings are required. There are `m,n` selected source and target slots.
An owner has one selected position plus at most one promoted position for
an identity collision. A positive arrival is a delivered literal, excluding
the initial root. A reverse class leaves the roster only on exhaustion
with no arriving demand-bearing source owner. This is a known zero for
its residual nonempty-path contribution. Identities are already credited.

Write `R_j` for the reached literals on the owner tape of target position
`j`. For two distinct literals `h,v` consider the ordered set

```text
B(h,v) = { j still active | h ∉ R_j and v ∉ R_j }.
```

Use the **original target ordinals**, including both positions of a
promoted class. Each `R_j` only grows. Active positions only disappear.
Consequently a past list of `B(h,v)` is a superset of today's list,
including across roster rebuilds. If the forward tape contains both
literals, every active position outside the list is already positive.
This certificate depends neither on the source that discovered it nor
on the direction in which the two labels were named.

Each entry stores an unordered pair and at most `c` residual positions,
where `c` is 0, 1 or 2 in this study. Store at most one new entry per
settled row. A query-local hash table suffices. It requires no table of
pairs of graph vertices, candidate products or per-label lists of all
previous partners.

## Timing, eligibility and accounting

The direct fold keeps priority. When the one-label service offers `h`
on a forward tape, let `L` be the raw remaining suffix width and `M`
the number of its active missing positions **across the whole row**.
Pin `h` under the gate

```text
s (L − M − δ) ≥ M .
```

The previous `reserved` rule always used `δ=1`. The `guarded` version
reserves one position only if a free star identity still lies in the
suffix and is outside this missing set. This includes a retired identity.
Use a lookup of the current literal in the target map, a roster test
and at most one reverse membership. There is no lookup for `+`.

If the forward tape remains open, the ordinary suffix cannot fold.
With no remaining identity, it issues `L` claims against at most `M`.
With the identity inside the missing set it issues `L−1` against at
most `M−1`. With the identity elsewhere in the suffix it issues `L−1`
against at most `M`. These are the three charges above. Once admitted,
keep `h` fixed even if a better label subsequently qualifies.

1. Probe the dictionary for `h` with each other forward arrival held
   at admission, stopping at the first match. While walking the one-label
   gaps, check each newly inserted forward literal until a hit. A hit
   observed during a round **never** interrupts that claim. Finish both
   events and the ordinary verdict before switching.
2. On a hit at entry, visit only the stored positions at or beyond the
   cut. On a later hit, continue strictly after the completed pivot.
   Recheck retirement and membership of both literals before dispatching
   an ordinary cell. Stop the walk at forward exhaustion.
3. When no hit is available, choose a tentative `v` once. After the
   first attempted gap whose reverse tape is active and nonempty, scan
   forward arrivals in insertion order for the first `v≠h` in that tape.
   If none exists give up for the row. The local policy can skip subsequent
   gaps already covered by either literal or retirement. It still inspects
   those gap positions.
4. Replace the **whole** provisional row by the live positive ceiling
   minus negative debits. On a cache hit recheck every stored position,
   including those earlier than the activation. Without a hit, debit
   against the whole primary gap mask. At the same time, test a tentative
   partner on every remaining gap for registration. Give up on saving
   at miss `c+1`, continuing the debit pass. If a roster rebuild occurred,
   the old primary mask can have additional positions. Current retirement
   and literal probes filter them.

Every omitted active claim has a retained meeting. Every retirement is
a proved zero. An ordinary dispatch still checks identity, the designated
payer and its exact class charge, including zero-due pairs that can advance
a tape. It uses the same full paired rounds. Thus induction on paid pivots
gives identical ordered paid events and a subsequence of the **guarded**
claims. The held labels and outer gates depend on the same arrivals
and exhaustion. No events after a successful fold need recovering.
One admitted row never triggers another gate within its settlement.

At a residual negative we charge only its designated payer. A completed
forward tape settles it by target-owner membership. Otherwise a negative
requires a completed reverse tape missing the source owner. Other active
positions have a positive proof or are free identities. The ceiling uses
the exact product of endpoint masses, less diagonal and promoted charges
assigned elsewhere and excluding retired classes. Multiple witnesses
never multiply a path contribution. The existing unsigned mass guard,
checked arithmetic and ordinary fallback remain in force.

## Price of finding the second witness

Let `P_F,R` count distinct forward and reverse insertions including tape
identity, `V` the retained claim count and `S` the savings against the
combined control. Write `M_total` for the sum of initial mask sizes over
all activations, even those skipped by a later hit. The open-row argument
and the [closed-row bound](crj-shrinking-bridge.md) give

```text
M_total ≤ s S + 4 P_F .
```

The latter charge uses one forward owner for each reverse class reached
through `h`, at least half the active classes. Each missing class accounts
for at most two positions, and that forward tape has at most two selected
rows. The [checker](../bench/vldb/crj/rectangle_proof/guarded_pair_checks.py)
tests these additional accounting inequalities. `mask_rows≤m`.

```text
pair_certificates + pair_clip  ≤ mask_rows
pair_slots                     ≤ 2 pair_certificates
pair_ranks                     ≤ 2 pair_clip
pair_rows, pair_choices        ≤ 2 P_F each
pair_probes                    ≤ P_F + pair_rows
pair_targets                   ≤ 2 (M_total + pair_ranks)
pair_memberships               ≤ 2 pair_targets + pair_choices
```

A row either cashes one hit, registers at most one pair or does neither.
It scans existing forward entries once to look up a stored pair and at
most once to choose a candidate. Each later fresh forward insertion can
trigger one dictionary probe. Each primary or saved residual position
has at most two additional target inspections, during traversal and
final accounting. Each inspection tests at most two labels. Choosing a
candidate tests at most one reverse membership per forward entry.
A hit saves the unvisited primary mask suffix **and** its second pass.

This adds `O(m)` words and `O(m+P_F+M_total)` expected auxiliary operations
for constant-time dictionary access. The exact identity test also costs
constant work at an ordinary gate. With the roster and its verified
support detector, `G` diagonal incidences and `E` event callbacks, the
auxiliary total is `O(m+n+G+P_F+R+V+sS+E)`. Original traversal, meeting
probes, role construction, packed-record widths and allocation behavior
are separate costs. In particular `S` may be quadratic. The next family
gives an actual linear bound there by counting positions walked instead
of charging every position offered.

## A cyclic family with a sharp retained-prefix price

The [padded generator](../bench/vldb/crj/rectangle_proof/guarded_pair_cases.py)
uses `n≥4`, `1≤k<n`, `b=floor((n−1)/2)`. Demand the positive closure on
every `s_i,t_j`, numbered from zero with weights `1+i mod 5` on each shore.
Make `s_i→X_i` and `X_i→H,B_(i mod k)`. For the first `n−b` columns give
`Y_j` the single predecessor `H`. For the last `b` give it all the
companion predecessors `B_0,…,B_(k−1)`. Add `Y_j→t_j`.

For each `0≤l<3n` add the arcs

```text
H → D_l → A_l → U_l → H
          A_l → V_l → B_0 .
```

Use the numeric order `U,V,D,A,H,B,X,Y,s,t`, each block ascending.
The source and target roles are distinct. Each padding block retains
its distinct steps under Marks. For example `U_l` have the same outgoing
neighbors but different incoming ones. Companion labels have different
incoming sets. Thus both Raw and Marks begin with these tapes, where
`end` costs one event.

```text
forward i     X_i, end, H, B_(i mod k), end, D_0,…,D_(3n−1)
broad reverse Y_j, end, H, end, U_0,…,U_(3n−1)
other reverse Y_j, end, B_0,…,B_(k−1), end, V_0,…,V_(3n−1)
```

**Ordered execution.** Take `s=1` in the activation rule. Row zero
spends three rounds per column to meet through `H` or `B_0`. The forward
tape stays in the displayed prefix. Prior to each new column, that
column and all subsequent columns are still untouched, so no label
can leave fewer than `L` missing positions. There is no activation.

Every later row spends three rounds on the first broad column to reach
`H`. The reverse tape has that label and remains before the private
`X` block. The remaining width `n−1` admits `H` with exactly `b` gaps.
The old one-position reserve admits it only at even widths. At odd
width the companion has too little support to qualify and the first
witness never gains any more columns. Thus the old gate misses the
entire opportunity for those widths.

In rows `1,…,k−1` each narrow column needs one round to acquire the new
companion `B_i`. The first such round also adds it to the forward tape.
The rest of that forward tape stays inside the displayed padding.
For rows `k,…,n−1` all narrow columns already hold the needed companion.
The first narrow claim costs one round to reach it forward. Subsequent
narrow claims in that row are free. Thus

```text
E = 2 [3n + (k−1)(3+b) + 4(n−k)]
  = 14n + 2b(k−1) − 2k − 6 .
```

Let `Q=n+(n−1)(b+1)` and `T=3n−k−1+(k−1)b`. An exposure is a position
yielded by the primary mask iterator in either pass.

| Policy | Claims | Primary exposures |
| --- | ---: | ---: |
| combined | n² | 0 |
| reserved, odd n | n² | 0 |
| reserved, even n | Q | 2b(n−1) |
| guarded or entry only | Q | 2b(n−1) |
| last partner, k≥2 | Q | 2b(n−1) |
| local only | T | 2b(n−1) |
| memo only, or last partner k=1 | T+b−1 | 2bk+n−k−1 |
| live with any of the three caps | T | 2bk+n−k−1 |

The first `k−1` settled rows retain all narrow claims. At row `k`
the local rule can omit the last `b−1` by testing individual positions.
The memo-only rule must still issue those claims. Every one of these
first `k` activations can record the companion at the debit pass,
including `B_0` for the first time at row `k`. From then on a live
lookup succeeds during the first narrow claim, so only its single gap
is exposed. The entry-only policy always looks too soon. Keeping just
the most recent partner of `H` loses every hit whenever `k≥2`.

For fixed `k` the live auxiliary work is linear in `n`. Apply the
recognition bound to `R≤E` and count actual primary exposures in place
of the initial mask lengths, whose sum is quadratic. There is no roster
rebuild. Masks cost constant work per yielded position on this contiguous
suffix, including the single-position early exits. The ordinary pre-claim
meeting scan has a short side as well. It sees a new tape in the first
row or first column, a reverse set of size `O(k)` during training, and
a fresh short forward prefix on the first narrow claim thereafter.
Neither the quadratic ordinary claim count nor the quadratic sum of
initial mask sizes measures actual gap work in this example.

### Exact comparator

For both Raw and Marks, price one retained prefix per demanded role,
allowing direct positive arrivals and every shared literal. Prefixes do
not share physical postings. The optimum is

```text
OPT = 7n + (k−1)b,       E = 2 OPT − 2k − 6 .
```

Buy four forward events per row and three per broad reverse role,
`k+2` per narrow role. Every pair now meets. For the converse measure
deficits and surpluses relative to this feasible vector.

* One forward depth below three loses the broad hub and all companions.
  Every reverse role must pass its entire `3n` padding before meeting
  the private source neighbor or reaching the source. That surplus
  exceeds all possible forward deficits combined. If the only forward
  deficits have depth three, one narrow column alone must pass its
  padding to meet even one deficient row, enough to cover at most `n`
  missing events. There is at least one narrow column.
* One broad reverse deficit loses `H`. Every forward role must pass the
  `D` padding to reach the target branch. Together they provide more
  than `3n²` surplus events, covering all reverse deficits. Otherwise
  suppose some narrow role is short. Choose one missing a maximum of
  `r≥1` companion labels. Every narrow deficit is at most `r+2`.
  For each missing companion choose one different source row using it.
  None can meet this column without going beyond the forward padding.
  Their combined surplus exceeds `3nr≥b(r+2)`.

Both arguments use the displayed disjoint tape prefixes. Each charges
a deficit on one side only to surplus on the other. Adding gives the
lower bound. For fixed `k`, the event ratio therefore approaches two
even when the index work is linear.

The [independent pricing pass](../bench/vldb/crj/rectangle_proof/guarded_pair_prices.py)
runs the exact [minimum cut](../bench/vldb/crj/oracle/cut.py) over
578,550 demanded pairs on 196 parameter combinations in each of two
modes, for 392 solves. It builds full first-arrival maps. Given any
known meeting `(i,j)`, every other undominated meeting has strictly
earlier depth on at least one side. Seed by a hit among the first
four forward events, scan each earlier prefix against the opposite
dictionary and include both direct thresholds. The pass also compares
the resulting frontier with a full common-literal scan for each of
88,560 pairs at `n≤32`.

For `n=256,k=7`, Marks gives `OPT=2,554`. Building all maps reads
2,691,953 complete-tape events. Forming the frontiers uses 196,608
seed probes, 260,358 earlier probes and 131,072 direct lookups.
Scanning the smaller full map per pair instead would visit 209,709,989
entries before those direct lookups. These are separate verifier costs,
excluding flow solution time. The four-step seed exists by construction
on this family. It is not a promise for general inputs.

## Measurements and failed generalizations

The [ten-policy series](../bench/results/crj-rectangle-proof/cover-pair-series.jsonl)
includes `s=1` and `s=3`. The first row supplies each policy's field
names. `entry` probes only at activation, `last` remembers one most
recent partner for a fixed primary key, and `memo` remembers all
zero-residual pairs. These three disable tentative local skips.
`local` suppresses within a row without saving any pair. `live0`,
`live1` and `live2` combine both mechanisms with the indicated caps.

| Generated case | s | Events | Combined | Guarded | Local | Memo | Live 2 | Live 2 primary exposures |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| padded-256-7 | 1 | 5,088 | 65,536 | 32,896 | 1,522 | 1,648 | 1,522 | 2,026 |
| third-256-2-2 | 3 | 4,328 | 65,536 | 33,909 | 17,909 | 33,909 | 2,532 | 886 |
| third-256-2-3 | 3 | 4,326 | 65,536 | 33,909 | 18,037 | 33,909 | 18,037 | 64,768 |
| except-256-2 | 3 | 3,580 | 65,536 | 33,911 | 2,286 | 33,911 | 2,286 | 508 |
| alias-source-127 | 3 | 2,130 | 32,131 | 16,495 | 8,721 | 16,495 | 1,238 | 433 |
| alias-target-127 | 3 | 2,132 | 32,131 | 16,624 | 8,722 | 16,624 | 1,491 | 686 |

The middle five policy columns count claims. In `third`, one additional
hub serves the indicated last positions. With three such positions,
`live2` never registers a pair and spends 98,660 extra pair membership
tests. The `except` case instead allows only the first source to reach
the last positions. It exercises 506 negative debits. The alias examples
exercise overlapping star factors and promoted positions.

A tighter identity gate can accept a weaker label earlier. A larger
residual cap can cash a pair before a better one is found. Consequently
the claim subsequence is guaranteed relative to `guarded` for the pair
policies, but no such guarantee holds between caps or between `guarded`
and `reserved`. The [regression ledger](../bench/results/crj-rectangle-proof/cover-pair-regressions.json)
records every violation of the proposed stronger subsequences in the
two seeded runs. Of 15 and 18 violating comparisons, respectively five
and two increased the number of claims. Seed 17, case 2021 goes from
12 to 13 under the tighter gate. Case 4117 goes from 59 at cap zero
to 60 at either larger cap. Seed 1303, case 59 goes from 274 to 275.
No count or paid chronology changed.

The [full check](../bench/results/crj-rectangle-proof/cover-pair-checks.json)
includes 24,576 exhaustive three-term settings, 5,000 seed-17 settings,
64 seed-1303 settings and 187 exact family cases across all ten policies.
Under seed 17, `guarded` issues 87,335 claims and `live2` issues 86,797
while adding 13,095 pair memberships. Under seed 1303 those numbers are
64,854, 50,555 and 60,247. These prices argue against unconditional
activation without evidence about the cost of the replaced claims.

## Prior work and reproduction

The contact predicate is a direct relative of
[two-hop reachability labels](https://epubs.siam.org/doi/10.1137/S0097539702403098).
Taking the union of two label supports is ordinary
[disjunctive itemset coverage](https://www.sciencedirect.com/science/article/pii/S0306437903000024).
Sharing set computations among similar queries also has established
precedent in [set containment joins](https://arxiv.org/abs/1603.05422).
Here the certificate is verified on partial tapes during a changing
guarded product, survives negative closures, and can first take effect
between paid claims after admission. This is a scheduling result for
that model. It makes no general priority claim for union, memoization
or two-hop labels.

Use the [frozen G15 baseline worker](crj-shrinking-bridge.md).
The [native ledger](../bench/results/crj-rectangle-proof/cover-pair-native.json)
contains 92 selected and combined aggregate checks on 46 generated graphs.
The [offline ledger](../bench/results/crj-rectangle-proof/cover-pair-prices.jsonl)
contains the complete-prefix verifier prices. Report a rebuilt binary's
own hash separately when comparing the normalized payload.

```sh
work=$(mktemp -d)
module=bench.vldb.crj.rectangle_proof.guarded_pair
python3 -B -m "$module"_checks > "$work/checks.json"
python3 -B -m "$module"_checks --profiles > "$work/series.jsonl"
python3 -B -m "$module"_prices > "$work/prices.jsonl"
python3 -B -m "$module"_regressions > "$work/regressions.json"
python3 -B -m "$module"_checks --native "$G15_WORKER" "$work/requests" > "$work/native.json"
for file in checks.json series.jsonl prices.jsonl regressions.json native.json
do
  cmp "$work/$file" "bench/results/crj-rectangle-proof/cover-pair-$file"
done
```

Use `--profiles --raw` for named fields with absent zeros omitted.
The policy split leaves the previous [moving](crj-shrinking-bridge.md)
and [admission](crj-bridge-admission.md) ledgers unchanged.
