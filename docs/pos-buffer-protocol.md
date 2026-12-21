# Forecasting POS output work within one 256 KiB writer buffer

The [compact planner](pos-stream.md) removes complete directory
allocations but still issues two positional writes per output run.
This follow-up targets that concrete cost. The six earlier physical
graphs and their frame completion orders are development data.

## Model

Each logical rank i has completion ordinal tᵢ from the first OSP sweep.
Its weight bᵢ is the chosen POS payload plus one 36-byte directory
entry. A writer emits a contiguous increasing interval of logical
ranks with one body and one directory write. A buffered interval
accepts frames only in increasing rank order. There is no prepend,
overwriting, sparse file staging, output readback for reordering or
temporary file. The objective counts pairs of application write
requests. It does not model page writeback or throughput.

For every pair of adjacent logical ranks with tᵢ < tᵢ₊₁, retaining
the former until the latter saves one pair of writes. It occupies
one slot for the half-open interval [tᵢ,tᵢ₊₁). Successive retained
adjacencies share their run's slot at equal endpoints. A slot has
byte cap C. All frames in a run, including directory bytes, must fit.
An arrival can also be written immediately without retaining a slot.

**Fixed boundaries.** Split each increasing chain into longest
prefixes fitting C. Forbid edges across those boundaries. Feasible
joins now correspond exactly to subsets of the remaining intervals
with depth at most k. Use the classical online interruption algorithm
of [Faigle and Nawijn, section 3](https://doi.org/10.1016/0166-218X(95)00112-5).
On overflow discard the active interval with latest finish, including
the incoming one. A discarded continuation flushes its accumulated
prefix. The [offline interval coloring problem](https://www.eecis.udel.edu/~elloyd/papers.d/kcoloring.pdf)
is also classical. The scheduling rule itself is prior work.

**Dynamic boundaries.** Run the same deadline policy but suppress an
edge only when the actual accumulated prefix plus its next frame would
overflow. Let Q count forced chains before any byte cuts, A denote
the resulting run count, and D count byte suppressions. Let P be the
optimal run count ignoring byte limits, and H the optimal run count
ignoring slot pressure. Then for the best forward schedule OPT,

```text
max(P,H) ≤ OPT ≤ A ≤ P + D ≤ P + H − Q ≤ 2 OPT − Q.
```

*Proof.* In the pure slot problem, consider the earliest time with
more than k unresolved intervals. An optimal subset must discard an
active one. If it keeps the latest-ending interval, swap that interval
for an omitted active one. Before this time even keeping everything
respects k, and afterwards the replacement occupies a subset of the
discarded interval's remaining time. Repeat to obtain the greedy
rule. Fixed boundaries reduce immediately to that problem. After
a dynamic run, deleting exactly its suppressed edges in advance gives
the same decisions. This yields A ≤ P + D by removing at most D
edges from the pure slot optimum.

Each suppressed edge ends a witness consisting of the currently
buffered ranks and the overflowing successor. This witness exceeds
C. Every feasible forward schedule must cut at least one edge in
it. Distinct witnesses have disjoint edge sets. The next witness in
that chain cannot start before the successor, even if another chain
interleaves its arrivals. At unlimited slots every chain needs one
run plus those cuts, so H ≥ Q + D. The remaining inequalities follow.
A longest-prefix packing of each increasing chain computes H exactly. ∎

**One slot.** Dynamic admission is exact. With earlier accepted
edges fixed, pick the feasible continuation with earliest end. A
later first edge in any optimal suffix can be replaced by this one.
Every edge after the replaced one starts strictly after the earlier
end and thus cannot be a continuation of the replacement. Capacity
of the subsequent runs is unaffected. A rejected candidate before
the earliest feasible finish cannot change the previously accepted
prefix. Induction proves the claim, with deadline evictions
implementing exactly that choice.

With two slots this stronger claim fails. For seven unit records,
C = 2 and t = (1,6,0,4,5,2,3), deadline service needs five runs.
Keeping the 1→6 interval instead of 0→4 leaves room for both
2→3 and 4→5, so four suffice. A separate one-slot witness in the
[enumerator](../bench/vldb/packed_study/test_output_schedule.py)
shows why static byte boundaries can lose.

## Controls

Compare the original adjacent-completion writer, fixed boundaries,
least-recent continuation eviction and the dynamic deadline rule.
Divide the same 256 KiB across 1, 2, 4, 8, 16 and 32 slots. Debit
64 bytes per slot before computing its payload-plus-directory
budget. Retain every adverse result including the one-predicate
case. A policy selecting among forecasts must include the original
writer, favor it on ties and compare the observed output count to
the selected prediction.

Cross each graph with inline, unrestricted borrowing, (100,256)
and (1000,64) prices before the whole-plan veto. Check rank choices,
bytes, primary and donor cost against the immutable prior frames.
Require byte-identical products under each schedule, across fat
and narrow frames, repeated key seams, incomplete last blocks,
empty input and both V5 and V6. Small cases enumerate legal cuts
independently. The shared Darwin host supplies functional and
resource tests only. Measure total process RSS separately from the
writer budget. Retain the unmodified planner and every timing field.
The candidate is opt-in, and a forecast win alone cannot justify a
default change.
