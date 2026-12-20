# Two anchored closures and direct closed-path counts

This study separates propagation through a guarded join from the cost
of emitting fixed-length witnesses. The controls below are explicit
opt-ins. Both operators use the [earlier support and component
reductions](crj-producers.md). Neither extends the two-competitive
claim to guard construction, output size or aggregate evaluation.

## Execution

Before

```mermaid
flowchart LR
  A["Fixed link join"] --> P["Evaluate three path tests"] --> B["Bindings"]
  C["Internal edges in cyclic components"] --> W["Emit every fixed witness"] --> N["Count rows"]
```

After

```mermaid
flowchart LR
  A["Recognized anchored chain"] --> G["Freeze both guard sets"]
  G --> F["Propagate seed masks"]
  F --> L["Probe two incident links and test far guard"]
  L --> B["Replay every matching seed"]
  C["Internal edges in cyclic components"] --> D{"Global COUNT(*)"}
  D -->|Eligible| R["Two rolling count columns"]
  D -->|Other| W["Emit fixed witnesses"]
  R --> N["Checked sum"]
```

### Anchored join

Fix two guard sets `S` and `T` produced by directed single-predicate
closures from constants. The remaining relation has the form

$$
s\in S,\quad P^\ast(s,u),\quad A(u,v),\quad B(v,t),\quad t\in T.
$$

The recognizer also handles positive lengths and opposite orientations.
It checks four distinct binding slots, two fixed triple patterns, the
chain of path atoms and a single empty input mapping. For every selected
`s`, propagate its bit through `P`. For positive length, the initial
seed is sent without marking it reached. A later genuine return marks
it reached. Freeze each completed guard as sorted keys before reusing
the traversal state for the next walk. For each supported `u` scan the
two incident relations, test `t` in the last guard and emit a mapping
per seed bit. The existence of two paths to `u` contributes one bit,
whereas two distinct middle bindings each contribute a row. This is
the SPARQL distinction between a closure and a fixed join. Physical order
without `ORDER BY` need not coincide.

`TL_CRJ_BRIDGE=scalar` uses single seeds. `bits` groups at most 64.
Each expansion can be charged to one newly sent seed at that vertex,
and each incident probe to one supported bit. Batching therefore
cannot increase those counters on complete passes. The work limit
bounds speculative walks and the extra two-link expansion has its own
limit. The state budget uses a 208-byte allowance per active key up
to 131,072 keys and at most one quarter of available query memory.
Output is separately budgeted. An unsuccessful attempt can incur
speculation plus fallback.

### Count without listing paths

`TL_CRJ_CLOSED=count` targets a global `COUNT(*)` over an eligible chain
and the returning closure on the same predicate. Repeated intermediate
bindings, grouped or distinct counts and extra graph patterns cannot
silently enter this recurrence. Inside one cyclic component every fixed
walk can return to its source, including a positive return for an already
closed walk. No successful walk crosses components. Write `E` for the
union of internal edges. For `k` fixed links use

$$
d_1(u)=\deg_E^+(u),\qquad
d_{i+1}(u)=\sum_{(u,v)\in E}d_i(v),\qquad
N_k=\sum_u d_k(u).
$$

Induction by the first fixed edge partitions the witnesses even when two
walks share both endpoints. The closure contributes a Boolean test. Two
alternating integer columns maintain the invariant that each round reads
only the preceding length. After building the component relation this
takes `O(k(|V|+|E|))` operations and `16|V|` bytes of counter payload.
All additions are checked. Overflow and inability to reserve state decline
the specialization. This is conventional walk counting combined with
a SPARQL eligibility proof. It cannot answer a projected binding query
by replacing the witnesses with their total.

## Controlled GCP results

Reference `198e542090339656f5ed3cd02a8e35851b1cff90` and candidate
`1a9a5a91866a9f2f2d2f514cafa6d9deffcec27f` used a shared verified
store per suite on one n2-highmem-4 boot. Each worker used four threads
and a 128 MiB cache. Statistics were disabled. Regular trials used a
128 MiB query limit and 8 s timeout. Each interface ran an untimed
diagnostic pass followed by two rotated mirrored blocks with one warm-up
and three timed calls per query per worker start. Every arm used fresh
workers. These are warm synthetic results. Across all phases, **17,994
of 18,234 attempts** matched independent answers. All 240 remaining
attempts reached the query memory limit in the pressure suite.

Per-call latencies below are pooled milliseconds. QPS divides completed
timed calls by their summed wall time. RSS is the maximum worker
high-water mark in MiB. `main` is the frozen reference.

| Suite | Interface | Arm | p50 | p95 | p99 | QPS | RSS |
|---|---|---|---:|---:|---:|---:|---:|
| Anchored | Rust | main | 11.44 | 519.69 | 2091.12 | 8.66 | 77.3 |
| Anchored | Rust | bits | 0.29 | 1.89 | 2.09 | 941.91 | 24.8 |
| Anchored | HTTP | main | 12.80 | 515.03 | 2086.54 | 8.65 | 109.4 |
| Anchored | HTTP | bits | 1.11 | 3.33 | 4.54 | 600.11 | 86.6 |
| Counts | Rust | main | 0.07 | 0.32 | 1.34 | 4823.58 | 15.4 |
| Counts | Rust | count | 0.04 | 0.06 | 0.09 | 8531.93 | 13.4 |
| Counts | HTTP | main | 0.46 | 0.85 | 2.20 | 1676.75 | 35.4 |
| Counts | HTTP | count | 0.41 | 0.50 | 0.84 | 2012.28 | 24.7 |

The [complete ledger](../bench/results/crj-bridges/effects.json) gives
paired geometric means of per-case latency ratios after collapsing
repetitions within each block and then blocks by medians. The count
suite uses 42 small cases and the anchored suite 33. A loss is a
slower case median under treatment.

| Reference → treatment | Rust ratio | Losses | HTTP ratio | Losses |
|---|---:|---:|---:|---:|
| Anchored main → meeting | 6.150 | 1/33 | 4.558 | 0/33 |
| Meeting → scalar | 3.168 | 3/33 | 2.172 | 2/33 |
| Scalar → batched | 1.442 | 4/33 | 1.168 | 9/33 |
| Prior integrated → add batched bridge | 4.544 | 0/33 | 2.600 | 0/33 |
| Count main → component enumeration | 1.764 | 0/42 | 1.111 | 9/42 |
| Enumeration → direct count | 1.129 | 6/42 | 1.046 | 13/42 |
| Count main → direct count | 1.991 | 0/42 | 1.162 | 6/42 |

Across anchored diagnostics, batching reduced edge visits from 82,129
to 10,833, list openings from 24,709 to 6,373 and incident probes from
40,456 to 2,824 while preserving 34,572 emitted bindings. This workload
includes overlapping frontiers by design. A WDBench check against a
[separate HDT evaluator](../bench/results/crj-bridge/independent.json)
gives 183 rows for `c2rpqs/217`. It is a correctness target. It does
not establish a comparable performance gain on real data.

The **16 MiB pressure** run used 16 cases, a 5 s timeout, one mirrored
block, no warm-up and one timed attempt per start. On each interface
both main and disabled completed 0/16 cases, component enumeration
8/16 and direct count 16/16. All counts matched the [fixture formulas](crj-closed-counts.md).
The largest result was `2^56`. There is no common successful set for a
paired latency claim. The 240 failures include diagnostics and both
starts. Small cases sometimes run more slowly, especially through HTTP.

## Reproduction

```sh
r=bench/results/crj-bridges
python3 -B bench/vldb/crj/replay_campaign.py "$r" > summary.json
cmp "$r/summary.json" summary.json
python3 -B bench/vldb/crj/bridge_effects.py "$r" > effects.json
cmp "$r/effects.json" effects.json
```

Build the [pinned binary pairs](crj-producers.md#reproduction-and-independent-validation)
and supply a fresh scratch directory on an idle Linux machine. Use
the [independent reference procedure](crj-workloads.md) for the HDT
inputs.

```sh
bash bench/vldb/crj/bridges.sh "$base" "$candidate" "$scratch"
python3 -B bench/vldb/crj/reference/closure_check.py "$hdt" "$work/anchored.json" \
  --source "$src" --tool "$tool" --index "$index" --anchored
```
