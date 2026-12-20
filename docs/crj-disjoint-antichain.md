# A weaker observed binding can disprove many stricter ones

[Scoped support probes](crj-disjoint-shared.md) ·
[Exact reuse control](crj-disjoint-transcript.md) ·
[Paired results](../bench/results/crj-guard-minimal/summary.json)

An experimental `TL_CRJ_DISJOINT=minimal` mode retains only the least
constrained observed bindings for an emptiness proof. On the original
962 synthetic requests it resolved all eight previously missed groups
that the restricted oracle could certify within budget. A separate
72-request stress test made the opposite cost effect visible. In a live
group, an inexpensive positive probe on a bound seed can make the
guard stop much sooner. Skipping that probe raised one cost from 3
seeks to 32. Both strategies remain off by default.

```mermaid
flowchart TB
  I["At most 32 seeds in one active graph"] --> P["Relevant endpoint bindings"]
  subgraph Exact
    P --> E["First of each equal projection"]
    E --> S["Seek at most 32 times"]
  end
  subgraph Minimal
    P --> W["First of each minimal projection"]
    W --> T["Seek at most 32 times"]
  end
  S --> D{"Every required projection proved empty?"}
  T --> D
  D -->|yes| Z["Empty mandatory input"]
  D -->|no| F["Evaluate all original seeds in bag order"]
```

## Scope, soundness and cost

Use the existing [guard admissibility rules](crj-disjoint-shared.md).
Every proof concerns one mandatory BGP and the same active graph.
For seed $s$ let $P(s)$ contain its bound pairs $(v,t)$ for endpoint
variables in that BGP. Missing variables contribute no pair. A solution
extending $P(t)$ also extends $P(s)$ whenever $P(s) \subseteq P(t)$.
Consequently emptiness for the weaker binding certifies emptiness for
every stronger binding. This implication is one-way. A bound failure
says nothing about all extensions of a wildcard. The proof never moves
between a named graph, a default graph and a merged view.

Select each inclusion-minimal projected set, breaking equality by the
earliest input index. Any skipped seed is covered by a representative.
Descending strict inclusions reduce cardinality, while an equality
step selects the earliest member. Cyclic justification is impossible.
The guard terminates with an empty result only after proving **all**
representatives empty. On any undecided representative the normal
engine receives every original seed with duplicates, original order
and surrounding OPTIONAL semantics preserved. A later unbound seed
can therefore certify earlier constrained ones without reordering
the answer bag.

The implementation compares at most $r(r-1)$ pairs of at most $2m$
variable references for $r \le 32$ seeds and $m \le 16$ atoms. It
retains the original fixed-size incidence table and scans the input
in place. Exact reuse only looks backward. Extra comparisons and
branching have a cost which physical seek counts omit. The trace
counter `support_dominated` counts covered inputs encountered before
the guard stopped, including equal projections. On a fallback these
inputs still run through the engine.

### Dominance on successful exact proofs

For a fixed view, deterministic index and no interruption, each
representative tested in minimal mode is also a representative in
exact mode. Their order is a subsequence. The local probe sequence
for a seed is independent of other seeds except for the remaining
global budget. If the exact guard establishes emptiness after $q$
probes, every minimal representative gets enough budget to complete
its identical proof. The minimal guard must establish emptiness using
at most $q$ probes. This theorem concerns successful whole-group
certificates. It leaves the cost of an unsuccessful guard unconstrained
apart from the common 32-probe cap.

### Exact restricted oracle

Let $d(s)$ denote the [optimal independent proof cost](crj-guard-oracle.md)
for a seed. Permit certificates only for observed bindings, with
reuse by inclusion and no shared work between distinct probe
sequences. Every minimal projected class must be proved because
no other observed class can cover it. Conversely proving those classes
covers every input. The optimum whole-group cost is therefore the
sum of $d$ over the minimal representatives. An infinite summand
means this proof language cannot certify the group. The verifier
independently enumerates every subset of observed frames in each
small fixture to check that sum as a weighted set cover.

This is the standard minimal-element argument for a finite partial
order. It supplies no general competitive ratio for CRJ. It excludes
invented wildcard seeds, partial pruning, cross-seed probe reuse,
combined multi-variable reasoning and other index operations.
The reported worst ratios use successful proofs only.

## Positive and adverse evidence

The first cohort reuses the original exact transcript unchanged.
The second was constructed after seeing the first. In each stress
case the atom count in the star is 2, 3 or 5. Consecutive spokes
alternate odd and even supports through a span of 2, 4, 8, 16, 32 or
64. Either all spokes share a final key or all omit it. One seed binds
this key, one leaves it free and both seed orders are included. A
separate independent factor is present. Exact and minimal use the
same physical snapshot and 32-call budget per group.

| Quantity | Original | Alternating supports |
|---|---:|---:|
| Requests / groups / frames | 962 / 1,058 / 1,974 | 72 / 72 / 144 |
| Empty groups / feasible in 32 | 612 / 610 | 36 / 30 |
| Groups certified, exact → minimal | 602 → 610 | 24 → 24 |
| Frames skipped, exact → minimal | 1,002 → 1,042 | 48 → 48 |
| Seeks, exact → minimal | 5,351 → 4,738 | 1,093 → 1,340 |
| Fewer / equal / more seeks | 89 / 969 / 0 | 24 / 30 / 18 |
| Seeks saved / added | 613 / 0 | 24 / 271 |
| Minimal proof cost / optimum on successes | 2,467 / 1,236 | 258 / 180 |
| Worst observed successful ratio | 4 | 2 |

On the original cases the remaining two empty groups have incompatible
cycles with overlapping projections. In the stress test six failures
have optimum 32. The guard spends one call on its independent factor
and runs out of budget on the alternating supports. The other six
empty failures have optimum 64. All 18 regressions occur when the
bound live seed precedes the wildcard. For `tail-2-64-1-1` the first
seed can check the three patterns individually. Testing only the
wildcard walks the interleaved lists until the limit. Neither arm
prunes a live input.

The verifier recomputes physical successors from triples and checks
the logical proof steps, the inherited decisions and the entire
projected bag. It retains every changed group, every missed empty
group and all probe streams. These are physical operation counts
on synthetic snapshots. They provide no statement about compressed
bytes, HTTP latency or production hit rates.

## Replay

```sh
o=bench/vldb/crj/guard_oracle
d=bench/results/crj-guard-minimal
python3 -B -m bench.vldb.crj.guard_oracle.antichain "$d"
python3 -B -m unittest discover -s "$o" -t .
```

With the locked Rust dependencies installed, the next command
regenerates all four probe streams without changing stored results.
The final two commands exercise both modes and their fallbacks.

```sh
python3 -B -m bench.vldb.crj.guard_oracle.antichain "$d" --action rebuild
cargo test --locked --offline -p triplelight-exec --lib bgp::product
cargo test --locked --offline --test graphs disjoint_star::
```
