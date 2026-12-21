# Paying for a moving witness index from observed reuse

On two disconnected positive components, [tracking a half-cover](crj-shrinking-bridge.md)
can add hundreds of thousands of membership checks while skipping no
ordinary claim. The [admission controller](../bench/vldb/crj/rectangle_proof/guarded_acquire.py)
starts on the ordinary schedule. It activates only after observing enough
zero-event calls, reconstructs from retained reverse sets and drops the
live index on an exact insertion budget. This extends the
[fixed-gap gate](crj-guarded-bridge.md) to shrinking active sets and
walks suspended during a paired round.

```mermaid
flowchart LR
  subgraph Before
    A[First request] --> B[Always-on moving threshold]
  end
  subgraph After
    C[Ordinary row] --> D{Reuse exceeds current price}
    D -->|no| C
    D -->|yes and sufficient remaining work| E[Restore live roles and original milestones]
    E --> F[Light replay and exact checks]
    F --> G{Fresh insertion budget spent}
    G -->|no| F
    G -->|yes| H[Freeze the pending mask and finish this row]
    H --> C
    D -->|small suffix| I[Finish on ordinary order]
  end
```

## State visible at a row boundary

Use `m,n` selected slots, `G` nonempty diagonal class pairs and `P`
distinct positive tape insertions observed so far, counting orientations
separately. Define `H=m+n+G+P`. Let `U` count observed zero-event claims
under the actual policy. `H` and `U` never decrease.
Maintain a second counter `X` of exposed reuse. Increment it on ordinary
idle rows and on the remainder of an activated row after suspension.
Ignore reuse while the activated rows are known to agree with the
always-on schedule. The implementation needs just a difference of reuse
counters per idle row and per suspension. Choose integral
prices `r,s≥1`. The gate uses `r` and the sparse settlement inequality
uses `s`. The ordinary comparison is `combined` and the always-on comparison
is `light` with the same `s`.

* While idle, inspect the gate once before each row. If `X≤rH`, run an
  ordinary row. Otherwise, if `X` plus the remaining product of original
  selected slots is at most `(r+1)H`, use ordinary rows until the end.
* Activate at current price `h=H`. Recover the negative roster from
  completed reverse searches. Restore positive support using the shortest
  prefixes among the surviving classes. Preserve the cumulative halving
  milestones described below.
* Process exactly until `h` additional distinct insertions have been
  observed, or until the product ends. On the triggering insertion itself,
  keep the tape update and stop updating the detector. Discard the live
  sketch, support table and current winner. Finish the current paired round
  if only its first event has been issued. Stop **new** settlements. If a
  settlement is already in progress, keep its pinned mask and translation,
  plus the live negative roster, through the end of that row. Continue
  recognizing terminal negative classes for the exact replacement sum.
  At the next row boundary the gate is idle again.

A frozen mask can leave unnecessary positive claims. It can never remove a
required payment. Each removed position was already covered by the witness
or permanently closed at the time of removal. Identities, zero-price aliases,
checked counts and whole-row accounting follow the ordinary guarded rules.

## Why the milestones stay synchronized

Suppose the original class width is `q`. The always-on width changes at
`floor(q/2), floor(q/4), …`. At late activation with `a` classes left,
choose the first such milestone strictly below `a`. Do **not** reset the
calendar to repeated halvings of `a`. The next interval ends no later than
the active count falling to `floor(a/2)`, so the same threshold proof still
holds. New epochs after this short interval start at the original widths.

At any ordinary reconsideration the set of qualifying labels is exact and
depends only on the tapes. The winner minimizes the number of currently
missing selected slots, breaking ties by literal. Ties between witnesses
missing no positions give identical empty walks. A promoted row rescans the
retained forward set at entry. The restored roster removes exactly the same
terminal negatives as the always-on run. Compact orders may use different
index positions, but their live targets occur in the same original order.
During an activated settlement, both runs stop updating the pinned mask on
the same width milestone. This last property matters because a reset leaves
outdated but safe holes until the row finishes.

Thus every fully funded row has exactly the always-on claim list. In a
suspension row, the two lists agree through the triggering paired round.
Thereafter the gate may issue extra calls because its frozen mask lacks new
deletions, or because new settlements are disabled. The same ordinary
forward fold still has first priority. Idle rows use the unmodified combined
controller. For all three schedules the paid sequence is identical. With
`⊑` denoting ordered subsequence this gives

```text
claims(light) ⊑ claims(gated) ⊑ claims(combined).
```

## Replay charge and excess claims

Let `H_f,U_f,X_f` be final counters. Write `h_i` for activation prices and
`B=Σ h_i`. Each completed activation consumes `h_i` fresh insertions, so
the next price is at least `2h_i`. At every activation `rh_i<X_f`. Hence

```text
B ≤ 2H_f,    rB ≤ 2X_f ≤ 2U_f,    Σ completed h_i ≤ P_f.
```

The initial short interval visits at most `h_i` distinct starting reverse
entries. Subsequent intervals halve ordinarily and together start from at
most three times the maximum live-history insertion total reached while
funded, which is at most `2h_i`. The **sum** of starting incidences in the
activation is therefore at most `7h_i`. Add at most `h_i` fresh entries.
The earlier geometric argument gives at most `32h_i` sketch replay entries
and at most `128h_i` candidate-verification class headers. The class widths
of all local epochs total at most `3q≤3h_i`, including the short interval.
These are conservative logical bounds, independent of later growth in a
large row.

A suspension may occur inside a call arbitrarily far from its end. The
detector ignores later insertions that row. It can still check terminal
completion at most once per reverse tape and process at most `n` pending
positions. The event callbacks themselves remain separately charged.
For roster walks, each active position produces an ordinary claim, an
identity, a start of settlement or a direct fold. Ordinary paid claims in
a funded prefix are bounded by `3P` plus the number of tape slots as
in the [fixed service](crj-guarded-bridge.md). Charge a fresh arrival,
a negative exhaustion or a newly matured direct threshold. Each first
demand-bearing owner has at most two selected thresholds. A repeated
literal can mature a threshold in the current adjacency list. In one activation
this is `O(h_i)` before suspension. Identities and row boundaries contribute
`O(m)` across the query. The earlier walk inequality therefore gives total
additional expected work

```text
O(m + U_f + B + sS),
```

where `S` counts actual omitted baseline claims and dictionary lookups have
expected constant cost. Tapes, baseline claim processing and initial
factor construction are shared expenses. Include `O(E)` dispatch if each
event calls the gate instead of receiving the existing insertion and
completion notifications. The references dispatch on all events.

For the excess over always-on, every additional claim uses zero events in
an idle row or after suspension. The triggering paired claim is necessarily
paid. This makes `X` an observable upper bound on the actual excess.
If the small-suffix check fires, all future exposures together can add at
most the residual product, so `X_f≤(r+1)H_f`. Otherwise consider the last
ordinary row admitted by `X≤rH`. At its entry `X≤rH_f`. It adds at most
`n`, and later suspended rows add at most their completed prices, at most
`P_f` altogether. Since `n+P_f≤H_f` the same bound follows. Without any
gate-wait rows just charge the suspension tails. Therefore

```text
0 ≤ calls(gated) − calls(light) ≤ X_f ≤ min(U_f, (r+1)H_f).
```

An ablation tests `U≤rH` in place of `X≤rH` while retaining the exposed
suffix check. Its purchase guarantee uses `rB≤2U_f`. The excess bound
continues to hold because `X≤U`. If the underlying service is ineligible,
both use ordinary execution and there is no excess.

This is an additive comparison in **claims**. Claim costs vary with both
tape sizes. Neither this inequality nor the detector's budget bounds elapsed
time relative to another controller.

## Experiments

The [profile ledger](../bench/results/crj-rectangle-proof/acquired-series.jsonl)
retains 116 generated scheduling cases. `light1` is always on with `s=1`,
`slack1x1` and `slack1x4` use `s=1` and the indicated activation price.
`all1` uses all reuse at unit price. `light3`, `slack3x1`, `slack3x4` and
`all3` repeat the check with `s=3`. Each entry below is a claim count,
apart from the common event count and the `X_f` column for `slack1x1`.

| Input | Events | combined | light1 | slack1x1 | X_f | all1 | slack1x4 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 384, 7 omissions | 4,584 | 147,456 | 2,277 | 5,343 | 3,068 | 5,343 | 13,725 |
| 384, 193 omissions | 4,210 | 147,456 | 1,994 | 4,200 | 2,302 | 4,200 | 11,058 |
| 384, 382 omissions | 3,080 | 134,264 | 1,016 | 3,202 | 2,186 | 3,202 | 11,556 |
| 384, two lanes | 446,202 | 99,728 | 99,728 | 99,728 | 98,961 | 99,728 | 99,728 |
| 127, promoted target | 1,454 | 32,131 | 906 | 1,881 | 1,199 | 1,881 | 5,381 |
| 224 × 223, repeated long rows | 49,262 | 49,334 | 3,921 | 22,171 | 20,119 | 21,961 | 48,680 |
| 64 × 64, late chain | 6,130 | 4,096 | 494 | 2,857 | 2,408 | 2,857 | 4,096 |
| 64 × 63, late chain | 6,124 | 4,032 | 491 | 2,814 | 2,368 | 2,814 | 4,032 |

The 382-omission row attains the measured `X_f` certificate exactly. Both
384-wide disconnected lane controls make zero activations. Their always-on
runs still pay all the checks reported in the
[negative controls](crj-shrinking-bridge.md). Prior reuse inside a funded
interval can be useful as a trigger. On the 224 × 223 example `all1` makes
210 fewer calls than `slack1x1`. Both activate and suspend three times.

For the [late chain](../bench/vldb/crj/rectangle_proof/guarded_acquire_cases.py),
every target except the final one is behind a common witness. Every source
except a middle row has a direct edge to that final target. Add long disjoint
chains from the exceptional source and into the last target. The activation
budget expires while paying its outstanding negative. With 32, 64 and 128
sources and the same number of targets, suspension occurs just after a
reverse insertion. With one fewer ordinary target, it occurs just after a
forward insertion. All six schedules preserve the event in the other half
of the round and the complete count.

The [independent replay](../bench/results/crj-rectangle-proof/acquired-checks.json)
includes all 24,576 three-term settings, 5,000 small seeded cases and 64
additional mixtures of variable support and promoted aliases. The first
two suites never activate, so their evidence concerns ordinary fallback.
On the 64 mixtures `slack1x1` activates 43 times and suspends twice, issuing
149,390 claims against 268,643 ordinary and 64,949 always-on. Raising the
activation price to four reduces activations to 15 and increases claims
to 248,637. The all-reuse unit arm issues 148,896 claims. The audit separately
checks ordered events, claim subsequences, integer weights, acquisition
charges and the observed excess on every schedule.

## Reproduction

Use the [same G15 worker and native controls](crj-shrinking-bridge.md)
as the moving service. Ten further generated graphs add
[20 native baseline comparisons](../bench/results/crj-rectangle-proof/acquired-native.json).
All detector variants execute in the Python reference. The native worker
validates only the corresponding baseline counts and scheduling counters.

```sh
work=$(mktemp -d)
module=bench.vldb.crj.rectangle_proof.guarded_acquire_checks
python3 -B -m "$module" > "$work/checks.json"
python3 -B -m "$module" --profiles > "$work/series.jsonl"
python3 -B -m "$module" --native "$G15_WORKER" "$work/requests" > "$work/native.json"
for file in checks.json series.jsonl native.json
do
  cmp "$work/$file" "bench/results/crj-rectangle-proof/acquired-$file"
done
```

The JSONL header gives the field order. `--profiles --raw` emits named
counters with zeros omitted where absent. For a rebuilt worker compare
the normalized native payload and failures separately from its binary hash.
