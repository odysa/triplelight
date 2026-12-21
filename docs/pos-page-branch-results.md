# From simultaneous page bounds to feasible write schedules

The [registered bounded search](pos-page-branch-protocol.md)
reduces the sum of feasible paired writes from **774 to 750**
over the 30 distinct placements in the six local control journals.
The aggregate optimum is between **732 and 750**. We establish
the exact optimum on 24 placements for each terminal rule.
The six unresolved placements all belong to synthetic V5.

This is an offline solution for fixed compressed widths, fixed
completion order and forward output. It assumes advance knowledge
of the schedule and no recomputation. A paired write is a logical
run. These observations do not measure the number of system calls,
the work of applying cuts in a real builder, or elapsed ingestion.

## Where the improvements arise

All 42 descriptor labels remain in the archive. Only proposals with
identical descriptor sets on an input share a search. The table
counts each distinct placement once. The two service rules reach
the same pair counts at each placement, so their aggregate tables
coincide. Equality of censored upper bounds leaves open the
possibility of different optima.

| Input | Distinct | Prior lower | Initial feasible | Capacity | Future | Ordered | Final lower | Exact |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Synthetic V5 | 6 | 165 | 186 | 183 | 183 | 183 | 165 | 0 |
| Synthetic V6 | 3 | 45 | 47 | 47 | 47 | 47 | 47 | 3 |
| SP² V6 | 6 | 293 | 326 | 316 | 305 | 305 | 305 | 6 |
| Citations V6 | 6 | 15 | 15 | 15 | 15 | 15 | 15 | 6 |
| Ontology V6 | 4 | 20 | 20 | 20 | 20 | 20 | 20 | 4 |
| Compact V6 | 5 | 175 | 180 | 180 | 180 | 180 | 180 | 5 |
| All | 30 | 713 | 774 | 761 | 750 | 750 | 732 | 24 |

**SP² contributes 21 of the 24 fewer pairs.** Inline, heavy and
transfer each fall from 56 to 51. Unpriced falls from 53 to 50,
light from 52 to 51 and light transfer from 53 to 51. All six
optima are certified. In contrast the earlier 180 pairs on compact
are already optimal under the model. The remaining improvement is
one pair each on synthetic V5 unpriced, heavy and light transfer.

## Ablations, work and censoring

The [postponement lemma](pos-page-branch-proof.md) restricts the
children at a first overload. The Capacity arm uses only individual
run minima to prune inside the tree, in addition to the common root
bound and incumbent. Future also considers the remaining event
prices. Ordered visits the children of that same priced tree in
increasing conditional cost. The price table was prepared once
for all three arms. These are comparisons by tree and event work.
The experiment does not isolate wall-clock cost by arm.

| Service | Arm | Visited nodes | Swept events | Improvements | Censored / 30 |
|---|---|---:|---:|---:|---:|
| Direct | Capacity | 459,449 | 7,601,577 | 13 | 14 |
| Direct | Future | 237,224 | 17,261,051 | 24 | 6 |
| Direct | Ordered | 212,426 | 15,643,670 | 11 | 6 |
| Staged | Capacity | 459,450 | 6,902,305 | 13 | 14 |
| Staged | Future | 240,823 | 17,513,289 | 24 | 6 |
| Staged | Ordered | 215,303 | 15,823,036 | 10 | 6 |

Improvements count all strictly improved witnesses visited on the
way to the final one. Each arm improves nine distinct placements.
Price pruning reduces the number of nodes and unfinished trees,
but sweeps **more** events than Capacity. Ordering never improves
the final pair count over Future on these controls. Fewer pairs
can also require more staging. Under the direct service rule the
initial witness set requires 29,643,632 canonical staging bytes,
versus 29,660,968 for Ordered. These are model counts, excluding
any extra work of a delayed eviction implementation.

All 52 censored trees out of 180 reach the 32,768-node cap. None
reach the sweep, alternatives, depth or wall limits. Across both
modes the [archive](../bench/results/vldb-pos-page-branch-v1)
retains 1,824,675 entered nodes, including those in censored
trees. Each event log contains a hexadecimal DFS walk. An entry is
the selected logical break plus one, or zero at the root. A return
is `ff00` plus the [stopping code](../bench/vldb/packed_study/page_branch_check.py).
Partial trees have an explicit cap return on every unfinished
ancestor. They can be replayed from the pinned inputs. We keep
one complete visited log per arm and do not infer unexplored
children were infeasible.

The largest suffix table contained 2,341,676 continuation entries
and used 37,794,920 bytes including its arrays. Peak worker RSS
was 41,500,672 bytes. This is an offline reference on a shared
Darwin arm64 host, well beyond the simulated 256 KiB output workspace.
The point of the reference is to distinguish a scheduler gap from
a model limit on these controls.

## Verification

The [small suite](../bench/vldb/packed_study/page_branch/tests.rs)
exhausts all partitions for 30,720 small input and budget
combinations plus 1,024 seeded pressure cases. It checks all three
search arms, the individual interval lower bound, the root price
and the best cut sets against enumeration.

Every improving and returned plan was checked by rebuilding the
event-by-event page and slot counts outside Rust. Eleven placements
already match the prior page certificate for each terminal rule.
For the other 13 proved cases per rule, the independent
[proof verifier](../bench/vldb/packed_study/page_branch_proof.py)
takes one completed tree per claim. Its
[report](../bench/results/vldb-pos-page-branch-v1/proof.json)
covers 34,037 supplied nodes and 25,547,865 directly enumerated
suffix intervals. Of 33,754 inspected nodes it finds 5,446 complete
branch covers and closes 10,255 nodes by cut count, 9,112 by
individual capacity and 8,941 by an event price. Descendants of an
already certified node can be skipped.

## Reproduction

The search and driver are frozen at
`3f7fde0e3b6e29bb46c13093a52e2d4bdf27cbc6`.
The checker consumes the [earlier rates](pos-page-cut-results.md)
and the same six journals. Its independent proof stage has a
300-second limit, a 20-million-interval cap per case and the
registered event and node ceilings.

```sh
set -eu
p=bench/vldb/packed_study
a=bench/results/vldb-pos-page-branch-v1
t=$(mktemp -d)
rustc +1.100.0 --edition 2024 -O -C overflow-checks=yes -D warnings \
  --test "$p/page_branch.rs" -o "$t/tests"
"$t/tests" --test-threads 1
python3 -B -m unittest discover -s "$p" -p 'test_page_branch.py'
python3 -B "$p/page_branch_run.py" "$a" --verify
python3 -B "$p/page_branch_proof.py" "$a" --verify "$a/proof.json"
```

A fresh bounded search writes to a new directory. The runner
reserves a 15 GiB free-space margin on the local volume. Compare
the deterministic solution summaries after decompression.

```sh
rustc +1.100.0 --edition 2024 -O -C overflow-checks=yes -D warnings \
  "$p/page_branch.rs" -o "$t/worker"
python3 -B "$p/page_branch_run.py" "$t/fresh" --record "$t/worker"
gzip -dc "$a/certificate.json.gz" > "$t/original.json"
gzip -dc "$t/fresh/certificate.json.gz" > "$t/replay.json"
cmp "$t/original.json" "$t/replay.json"
```
