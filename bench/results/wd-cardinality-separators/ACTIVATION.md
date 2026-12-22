# Predicting a separated product before opening the graph

The [existing registration](README.md) fixes 220 questions and their
crossover order. This additional audit predicts where the split
interpreter can compile and execute a product. It does not change a
question, the budget, the Java bodies, either control gate or the
order. The syntax assignment uses the same private checkout, parser
shape receipt and historical selection. No reference HDT or new
numeric answer is an input to that assignment.

### Before

```mermaid
flowchart LR
  R[Registered grammar and order] --> E[Single and split]
  E --> C[Counts and all statuses]
  C --> V[Control checks and work totals]
```

### After

```mermaid
flowchart LR
  R[Registered grammar and order] --> E[Unchanged execution]
  E --> C[Counts and all statuses]
  C --> V[Unchanged checks]
  R --> S[Compute allowed splits]
  S --> P[Pin 220 predictions]
  P --> A[Review compiled and activated products]
  V --> A
```

## Syntax assignment

| Cohort | Cases | At entry | Later | No split | Estimate-sensitive | Refused | Required on any positive completion |
|---|---:|---:|---:|---:|---:|---:|---:|
| Focus | 165 | 49 | 97 | 16 | 2 | 1 | 144 |
| Earlier comparison | 55 | 10 | 18 | 25 | 1 | 1 | 28 |
| All | 220 | 59 | 115 | 41 | 3 | 2 | 172 |
| Typed controls within earlier comparison | 14 | 2 | 3 | 8 | 0 | 1 | 5 |

The four supported classes concern a **completed compilation**. A
node-budget refusal can occur before a later product would be installed.
Each at-entry case also requires runtime activation on every completed
count, including zero. Other classes have weaker guarantees.

The [predictor](../../../docs/vldb/cardinality/separator_scope.py)
tracks the remaining mandatory triple patterns, ordered OPTIONAL
blocks and already-bound names. Build a hypergraph over the still-free
names. A mandatory pattern is one edge. Each unentered optional block
is a single edge even if it contains several patterns. Every fully
bound edge is its own component. Two or more components force a
product. This uses the [registered factorization proof](../../../docs/vldb/cardinality/separators.md)
for a flat sequence of BGP right operands. A nested OPTIONAL receives
the existing syntax refusal.

If there is just one component and mandatory work remains, the
interpreter maximizes four times the indicator that an endpoint
variable is already bound, minus the number of unbound variable
positions. A repeated unbound variable therefore costs two. It then
minimizes the fixed triple estimate, preserving source order for
remaining ties. The first pass explores every tied priority choice.
For each it recurses with the other patterns and the enlarged bound
set. Names no longer used cannot affect subsequent priorities or
components, which justifies omitting the compiler's liveness mask here.
With only optionals, the compiler explores both the first block as
mandatory and its absence. Later blocks remain intact in each child.

At a priority choice, union the possibilities and intersect every
guarantee. At a left join, both branches are compiled. If either always
contains a product, the whole plan does too. Reusing an earlier DAG
node preserves that statement because the earlier installation already
compiled the same residual. The approximation permits inconsistent
tie choices and can therefore miss a true guarantee.

Refine each of the five ambiguous WDBench plans by assigning a common
estimate rank to every identical wildcard probe and enumerating all
weak orders over the distinct probes. A probe uses the fixed predicate,
fixed terms in their original roles, and a wildcard at **every**
variable occurrence, even when already bound at runtime. Absent
constants and a fixed dictionary give repeatable probes as well.
Three probes have thirteen weak orders. Ties within each order follow
the source. All actual orders must occur among those considered when
the frozen parser and static access estimates are stable. Some
enumerated orders may be unattainable on the graph.

| Zero-based assigned rank | Weak orders | Orders compiling a product |
|---:|---:|---:|
| 41 | 3 | 2 |
| 130 | 1 | 0 |
| 156 | 1 | 0 |
| 161 | 13 | 9 |
| 205 | 13 | 4 |

Ranks 130 and 156 thus move from ambiguous to absent. The remaining
three stay sensitive. These fractions have no probability interpretation.

## Required execution

Write **C** for a product guaranteed somewhere on any completed
evaluation, and **P** for the same on any positive completion. A product
sets both flags, even if its first argument is zero. An empty suffix
sets neither. At a mandatory extension, clear C since there may be
no match. A positive answer requires a positive suffix evaluation,
including when the last-use optimization multiplies by a folded
multiplicity. Carry P from that suffix.

At a left join let Y be the attempted mandatory right block and
continuation, and N the continuation after failure. The frozen evaluator
always tries Y. It tries N exactly when Y contributes zero. Therefore
safe flags are

```text
C = C(Y)
P = C(Y) or (P(Y) and P(N)).
```

Positive completion either follows a positive Y or a positive N.
Unentered optional atoms are never evaluated individually as if each
had its own fallback. Both flags are sufficient conditions and can
underpredict. In particular ranks 57 and 119 have forced later product
nodes without a proven activation on every positive completion. The
tables start empty per query and arm. A cache hit can reuse a certified
result only after an earlier completed evaluation of that same state
and live arguments. Tracing those hits backward preserves the
query-wide activation claim. A timeout proves no runtime absence.

A completed compilation with zero product nodes has exactly the
unsplit steps. At each encountered state the same mandatory choice or
pair of optional successors is taken. Induction over the deterministic
construction order preserves node IDs, hence also memo indices. For
two completed arms with stable static estimates and identical graph
iteration, all measured work counters and sizes must match. Component
checking still has an unmeasured CPU cost.

## Work and refusals

The [observer](../../../docs/vldb/cardinality/separator_observed.py)
keeps the original status pairs, one row per rank, and work sums over
all attempts separately from jointly completed matching counts. A
registered syntax refusal, compile limit, node absence, compiled-only
product and executed product are distinct outcomes. Changes in
searches (including static estimates), consumed triples and recursive
calls are measured for matching counts only. A weak decrease in all
three with at least one strict decrease is a win, the reverse is a
regression. Preserve ties, mixed directions, incomplete pairs and
disputes separately. The report includes plan counts, folded rows,
fallbacks, products and memo hits without assigning fabricated
conversion costs. It gives the three largest increases per work
coordinate, breaking ties by earlier rank. The original raw stream
retains every change. Group by syntax, runtime outcome, workload,
prior comparison, controls and crossover order. Only the two
assignment cohorts partition the whole workload by study phase.

The comparison retains both the all-thirteen and post-calibrated
observed-work gates. A contradiction rejects the audit while printing
its diagnostics. The observer makes no new count admissions. The
shared mapping, fixed ordering and independent cooperative deadlines
exclude latency claims from these counters.

## Tiny graph diagnostic before the new reference run

Two existing fixture streams reproduce the [same audit](activation-tiny.json).
Of 3,432 inputs, 12 are deliberate refusals. The fixture reader
renames variables and removes 107 repeated atoms within their own
blocks, preserving the first occurrence, to match the pinned Java
shape reader. It leaves ambiguous synthetic cases with more than
three probes unrefined. This diagnostic excludes the two separate
compiler-pressure tests. Both memo configurations satisfy all bounds.
In each, 2,954 queries executed a product, 87 compiled one without
reaching it, and 379 compiled none.

| Memo configuration | Matching counts | Wins | Regressions | Mixed | Ties |
|---|---:|---:|---:|---:|---:|
| Normal | 3,420 | 461 | 1,948 | 530 | 481 |
| One numeric slot | 3,420 | 534 | 2,108 | 296 | 482 |

The lower aggregate normal work reported at registration coexists
with many small regressions. The [planted delayed family](README.md)
matters. Excluding the seven delayed widths leaves 455 wins, 1,948
regressions, 530 mixed cases and 480 ties. Changing to one slot
reverses 36 normal regressions to wins, even though product activation
is unchanged throughout this fixture. This is a synthetic
counterexample to treating syntax eligibility as a benefit estimate.

### A measured reversal

Fixture rank 427 uses the following pattern, with test namespace
`<urn:test:>`. The two optional groups reuse one required edge and
join a subject to an incoming edge.

```sparql
PREFIX : <urn:test:>
SELECT * WHERE {
  ?s :p :c .
  ?s :p ?x
  OPTIONAL { ?s :p ?x }
  OPTIONAL { ?z :q ?s }
}
```

| Case | Searches | Triples | Calls | Memo hits | Compiled nodes |
|---|---:|---:|---:|---:|---:|
| Unsplit, normal | 14 | 15 | 22 | 3 | 7 |
| Split, normal | 14 | 15 | 26 | 0 | 8 |
| Unsplit, one numeric slot | 17 | 21 | 28 | 0 | 7 |
| Split, one numeric slot | 14 | 15 | 26 | 0 | 8 |

There are m qualifying subjects with positive outgoing p and incoming
q degrees (dᵢ, rᵢ). The observed pairs are (1, 1) and (4, 2). Define
D = Σdᵢ, R = Σrᵢ and B = Σdᵢrᵢ. Each qualifying subject contributes
dᵢrᵢ solution occurrences, so the result has B = 9 rows. The unary
anchor has higher priority than the binary left atom. Once the
subject is bound, the two factors share no remaining free names.

Assume a duplicate-free graph, all constants present in the applicable
dictionary roles, positive rᵢ for each qualifying subject, the frozen
compiler and successful completion. For unsplit with full reuse of the
last optional per subject let K = m and H = R. For unsplit with one
numeric slot, K = D and H = B because return through the bound repeated
edge evicts the last optional and its child before the next left row.
The split arm always uses K = m and H = R. These two unsplit settings
describe conditional extremes. Partial collisions could hit only a
child and require separate accounting.

There are four static probes, the unary search, m outgoing searches,
D repeated-edge checks and K incoming searches. The corresponding
triples consumed are m + 2D + H. For unsplit, count the root and m
outgoing calls. Each outgoing row incurs a call to the first optional,
its repeated-edge extension, and a last-optional lookup. Each miss
adds the incoming extension and its terminal, giving 1 + m + 3D + 2K
calls. For split, replace each last-optional lookup with a terminal
and add the per-subject product and last-optional entry. The total
is 1 + 5m + 3D. Thus full reuse makes splitting lose 2m calls with
equal search and triple counts. With one numeric slot and D ≥ 2m,
splitting weakly decreases calls and strictly decreases the other two
work counts. It still builds one additional plan node. The fixture
checks all registered counters under both conditions. The witness was
selected after inspecting the synthetic results.

## Reproduction

From the repository root, set the private input variables as in the
[existing replay](README.md). The first block opens no benchmark
graph. Run the fixture step in a fresh directory or reuse a matching
previous tiny capture.

```bash
set -euo pipefail
r=bench/results/wd-cardinality-separators
shasum -a 256 -c "$r/SHA256SUMS"
shasum -a 256 -c "$r/activation.SHA256SUMS"
python3 -B -m unittest docs.vldb.cardinality.test_separator_scope
nice -n 15 python3 -B -m docs.vldb.cardinality.separator_scope "$WDBENCH" | cmp - "$r/activation.json"
nice -n 15 python3 -B -m docs.vldb.cardinality.separator_fixture \
  "$TOOL" "$SCRATCH/tiny" | cmp - "$r/fixtures.json"
nice -n 15 python3 -B -m docs.vldb.cardinality.separator_tiny_scope \
  "$SCRATCH/tiny" | cmp - "$r/activation-tiny.json"
```

After an authorized capture, validate the **unchanged** stream with
both observers. Keep any errors and refusal counters.

```bash
h=bench/results/wd-cardinality-hdt
python3 -B -m docs.vldb.cardinality.separator_comparison "$SCRATCH/measured" "$h"
python3 -B -m docs.vldb.cardinality.separator_observed "$SCRATCH/measured" "$h"
```
