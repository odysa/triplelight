# Preregistered projection-order experiment

The [activation study](runtime-real-plan.md) contains a synthetic
counterexample to treating a blocking join's reservation peak as
a bound on materialized inputs. Here we vary the order of subtree
evaluation only. A separate [cost model](runtime-scope-bound.md)
studies the best possible peak under explicit hypotheses.

This study covers **synthetic queries only**. All 2,658 original
requests in the preceding census exclude the target blocking join.
No item below contributes to a WDBench completion total.

```text
Current outer-first order
    evaluate left unary projection → keep its rows
        → evaluate right projected subtree → join(left, right)
                                        ↑ all outer left rows still resident

Proposed optional order
    validate entire SELECT before evaluation
        → only a right-deep chain of identical single-variable scopes
        → optional two POS counts at the innermost leaves
        → choose bottom order → join(left, right)
        → evaluate next outer left leaf → join(left, right) → repeat
    otherwise → unchanged general evaluator
```

## Scope and semantics

Each leaf is a one-triple basic graph pattern returning the same
subject variable. Predicates and objects must be fixed IRIs. Each
projection exposes that variable alone and each join takes a
projected leaf on its left and a projected subtree on its right.
There are at least two leaves. The root projection is the entire
SELECT on a plain snapshot with simple entailment. Refuse the
optimization on other forms, hidden variables, correlated groups,
FILTER, EXISTS, BIND, VALUES, OPTIONAL, aggregation, expressions,
ORDER BY, LIMIT/OFFSET, datasets, named graphs, services and user
functions. There must be no speculative execution before a complete
shape check.

The unchanged projection on the right starts from one unbound row.
The preceding left solutions affect only the join performed **after**
that projection. Each projected variable is a bound subject whenever
a row exists. No projection hides any columns. Thus evaluating the
right inner query first and later joining back to the same left
solutions preserves operand order and the full result bag.
Evaluate both sides even if one is empty. A storage error, timeout
or cancellation aborts the query. A change of execution order can
change which of several competing faults is encountered first.

## Registered grid

Freeze [the generator](../bench/vldb/spill/scope_plan.py) and
[the full panel](../bench/results/runtime-accounting/stream/scope-plan.tsv)
before measuring. Intervals are half-open subject-number ranges
in left-to-right leaf order. Each leaf uses its own predicate.
The expected typed bag is the intersection of the subject sets,
with every matching subject exactly once.

* The eight `equal` and `split` cases use 2, 4, 8 and 16 leaves.
  All ordinary leaves have 2,048 subjects. The two bottom leaves
  of `split` are disjoint halves. The empty final answer isolates
  retained inputs. The expected outer-first to inner-first ratio
  of used input rows at the busiest join is `d−1` for split
  and `d/2` for equal.
* Seven other cases cover partial overlap, both orders of a
  128-fold bottom skew, empty outer and inner leaves, a middle
  disjointness and an unequal five-leaf game instance.
* Cross all 15 cases with memory only, forced ordinary spill,
  forced streaming with scratch reuse and forced streaming with
  inline packing, packed-build eligibility and staged growth.
  Each gets an 8 MiB quota. The force threshold is zero, subject
  to the ordinary join eligibility checks. Use both raw IDs and
  fully owned results. Compare unchanged, instrumented outer-first,
  uncounted inner-first with left bottom first and counted
  inner-first with the smaller bottom leaf first, breaking ties
  to the left. This gives 480 ordinary attempts.
* Add 32 pressure and fault controls on an eight-leaf disjoint
  chain with 2,048 subjects per leaf. At 63 KiB a leaf should fail
  before spill. At 96 KiB without scratch the bottom table should
  fail. An unusable forced scratch path should return a storage
  error. At 96 KiB with automatic streaming the join should
  complete via scratch. That last prediction is empirical under
  the partition seed. Try both result interfaces and all four
  orders in every case.

Every ticket gets a fresh budget. Store attempted and unexpected
outcomes, exact answer checks, peak reservations, spill writes,
retained input row counts and actual vector payload capacities.
Compare observed maximum held and simultaneous row counts with
the independent formulas. Also check no leaked reservation or
run, include unsuccessful requests, and record scratch errors.
Retain mismatches or resource failures alongside any rerun.
Partition seeds can change individual reservation peaks and input
capacities. Report byte observations separately from mathematical
used-row guarantees. This is a structural diagnostic with no
elapsed-time acceptance criterion. None of these modes is enabled
by default.
