# Pre-launch checks for the ordered direct-hit guard

This registration fixes event counts before the G14 experiment.
It makes no prediction of elapsed time or physical table capacity.
The [reader](role_guard_prices.py) reuses the byte reader and
class definitions of the [support oracle](role_support.rs).
The [guard simulation](role_guard_prices.rs) constructs adjacency
lists directly from the original triples. It uses neither the
physical image nor measured guard decisions.

```mermaid
flowchart LR
  subgraph before["Immediate"]
    H[First positive class hit] --> A[Settle the class pair]
  end
  subgraph after["Guarded"]
    H --> F[Remember first list]
    F --> C{First list closed or selected ID passed?}
    C -- Yes --> S[Settle selected request]
    C -- No --> P[Keep checking direct and literal proofs]
  end
  R[Original weighted product] --> M[Fold mass on first selected proof]
  S --> M
```

## Arms and observables

For a direct hit, accept the selected original term only when
the class has been reached and its first list is finished, or
the last returned term on that list is at least the selected ID.
Retain the usual positive literal witnesses independently.
Paired and Meeting always advance both sides on an unresolved
pivot. The forward side starts first. Do not defer opening it,
prepay a future demand or use saturation. Last-use retirement
does not change the logical events. Reverse-only can interchange
the outer and inner loops while preserving within-column order.

In each input bag ignore zero weights, accumulate duplicate
weights and select the first positive ID of each class. On `*`,
first pay the weighted active diagonal in the original IDs and
remove every identity mass from the positive product. When the
two initially selected IDs in a cell coincide but residual mass
is positive, also select the next distinct positive target of
that class. If absent, select the next distinct positive source
instead. Visit the resulting selected product in **original
encounter order**. Skip the original diagonal on `*`. Pay a
class cell only once at the first selected positive proof, but
test every selected nondiagonal pair. Even if a later test need
not contribute mass, it can require work.

The [packet](../../bench/results/role-prefix-panels/guard.json)
contains 26 ordinary and 20 supplementary panels. Each covers
six projections, four policies and two path forms. Stream shares
the event sequence of Marks. Call `variants(lines)` to obtain the
following four profiles per tuple `(mode, policy, star)`.

* Raw uses original IDs and ignores the projection.
* Immediate uses the projection and unguarded class hits.
* Guard uses the selected product with the direct test above.
* Fallback uses Guard unless the initial selection has any
  positive-due diagonal collision. In that case, abandon it
  **before search** and run Raw from empty state.

`cells` counts distinct class pairs with nonzero due and `pairs`
counts positive-path tests, including later zero-payment tests.
`reuse` counts tests charging no events. `diagonal` is the identity
contribution to the complete `mass`. `ends` includes each delivered
list end. The two directional event counts, starts, meetings and
selected axis lengths are separate fields. These are predicted
counts and do not authenticate an ordered event digest.

On each path form the ordinary Guard and Immediate forecasts
tie in events in all 624 comparisons. There are no positive-due
collisions there. Keeping both path forms is a semantic control.
Each policy contributes 156 comparisons including the original
Raw mode, which must tie by construction. Against Raw on the
same input, Guard saves events in 104 Forward, 126 Reverse,
100 Paired and 100 Meeting comparisons per form. The supplemental
inputs include both increases and decreases against Immediate.

## Two additional stress cases

The [generator](role_guard_cases.py) uses width 128. Both packets
contain positive shortest path lengths in occurrence order. The
replay derives the star mass separately. Every supplied ID in these
packets is active, and the queried predicate occurs.

| Case | Plus mass | Star mass | Star diagonal | Role Marks Meeting rounds on star, Raw / Immediate / Guard / Fallback |
|---|---:|---:|---:|---:|
| lag | 39 | 60 | 21 | 130 / 257 / 130 / 130 |
| collision | 113,476 | 113,476 | 390 | 8,536 / 8 / 9 / 8,536 |

The fourth lag cell is an identity on star. The three other cells
force the immediate scheduler to leave a shared prefix too short.
An auxiliary predicate keeps the common continuation live under
the global mask. The collision case has three positive-due diagonal
collisions on role classes. It uses both choices of second endpoint,
interleaving the original selected ranks. The nine due cells require
17 guarded tests. The same graph exercises zero weights, repeated
IDs and a shared group of joint twins. Choosing the compact fallback
on this case can forfeit nearly all the event savings.

## Replay

Start at the repository root. `SNAPSHOTS` contains the original
registered input folders. The third command also reconstructs
the four earlier pressure families and the four alias controls
under both class partitions.

```sh
python3 -B -m docs.vldb.role_guard_prices
python3 -B -m unittest docs.vldb.test_role_guard_prices
python3 -B -m docs.vldb.role_guard_cases /tmp/new-guard-inputs
python3 -B -m docs.vldb.role_guard_prices "$SNAPSHOTS" | cmp - bench/results/role-prefix-panels/guard.json
```

Keep over-budget trials and other failures separate from completed
comparisons. There is no claim that fitting one logical trace
ensures the physical implementation fits a record or byte budget.
