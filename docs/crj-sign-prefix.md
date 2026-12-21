# Choosing which occurrence chains to mark

[Linked replay](crj-linked-replay.md) can mark either accepted rows
or rejected rows and invert the mask. Each marked row costs one
occurrence-chain visit. Full minority replay scans every distinct
label's verdict to find the cheaper sign, then validates every verdict
again during marking. The following opt-in rules often stop the first
scan earlier. All return the same stable bag, including duplicates. The
approximation applies only to work.

## Architecture

```text
Before
  proved pair directory -> scan all multiplicities -> exact minority
           |                                              |
           +------------------ full marking pass <--------+
                                       |
                              commit or restore

After
  proved pair directory -> reveal a prefix -> sign certified for unseen mass
           |                                                |
           +------------------ full marking pass <----------+
                                       |
                              commit or restore
```

The [loan](../crates/triplelight-exec/src/path/crj/rows/slot.rs)
borrows the same two bound cells as linked replay. The directory remains
append-only. A prefix needs two counters and the current label position.
No extra per-row buffer is allocated. The second pass still validates
every verdict before compacting. Even when a prefix has already proved
the cheaper sign, a missing later verdict refuses the speculation and
restores both endpoint cells. Cancellation and materialization limits
use the same paths as the full control.

## Work and proofs

For `N` mappings and `D` distinct ordered endpoint pairs, let a label's
weight be its multiplicity, a positive integer. Labels are revealed in
first-occurrence order. Write `P` for the final accepted mass and
`M = min(P,N−P)`. Let `k` count labels read during sign selection and
`A` count occurrence-chain visits during marking. Our structural score
`k+A` excludes grouping, the common validation loop over `D` labels,
mask initialization, stable compaction and rejected-row destruction.
It assigns equal weights to one label inspection and one occurrence
visit. This score does not model hardware cycles.

| `TL_CRJ` arm | Sign choice | Bound |
|---|---|---|
| `linked4` | Always mark positives | `k=0, A=P` |
| `minority4` | Read all labels, mark smaller mass | `k=D, A=M` |
| `minority-exact4` | Stop at an exact certificate | `k≤D, A=M` |
| `minority-twice4` | Stop at a factor-two certificate | `A≤2M` |
| `minority-guard4` | Also pay for any excess marks from saved reads | `A≤2M, k+A≤D+M` |

These controls also support width one and explicit staged policies.
For example `minority-guard-cover` uses minimum-root cover scheduling.
All five rows in the diagnostic use the width-four continuation schedule.

### Sign certificate

Suppose the prefix has revealed `p` accepted and `q` rejected occurrences.
The remaining signs are hidden, even though the engine has already
computed their proofs. For an exact sign with positive ties, mark negative
as soon as `p > floor(N/2)` and positive as soon as `q ≥ ceil(N/2)`.
Until then all remaining labels can be assigned either sign, allowing
opposite decisions. This proves necessity and sufficiency for the fixed
revelation order and tie convention.

More generally let `h = max(p,q)` and choose the sign opposite the larger
revealed mass. If the latter's final mass is `X` then `X≥h` and `A=N−X`.
For `α≥1` the threshold `h≥ceil(N/(1+α))` guarantees `A≤αX`, hence
`A≤α min(X,N−X)`. This also forces zero marks whenever `M=0`.
For `α=2` the unguarded rule inspects at most
`min(D, 2 ceil(N/3)−1)` labels on nonempty input. Before the final
inspection both revealed masses are below the threshold and each
inspection accounts for at least one occurrence.

### Paying for extra marks

The excess over full minority marking is exactly
`A−M = max(0,N−2X)`, at most `max(0,N−2h)`. The guarded rule requires
both `h≥ceil(N/3)` and `N−2h≤D−k`. Consequently `k+A≤D+M`. The
implementation uses `h≥ceil((N−(D−k))/2)` to avoid doubling and
unsigned underflow. Each unread label contributes at least one row.
The argument extends to known per-operation costs by requiring
`cost_mark max(0,N−2h) ≤ cost_read (D−k)`. Only the unit rule is tested.

For either sign choice the adverse completion assigns every unseen
label to the sign being marked. Its opposite then has exactly its
already revealed mass. Both safety tests are monotone in that mass,
so failure with the larger known mass cannot be repaired by choosing
the other sign. Thus the guarded rule stops at the first prefix where
one sign is safe under both requirements for all completions. This is
a local statement about the sign-selection information model. It gives
no optimality guarantee over label permutations, correlated graph
verdicts or different data structures. It is separate from the
competitive proof for reachability traversal.

### Counterexample and exhaustive check

For signed multiplicities `(+4,−5,−3)` the unguarded rule stops on the
first label and marks eight rows. It saves two inspections while adding
four visits. The score rises from seven to nine. An early test predicted
the guarded rule could stop at the second label. The independent oracle
rejected that prediction. There is one unread label and the worst excess
is still two, so the guard reads all three. Splitting the last label into
`(−2,−1)` makes two unread labels and permits the second-label decision.

The [independent completion oracle](../bench/vldb/crj/postings/sign_prefix.py)
tests both sign choices over every integer completion between the
revealed positive mass and the largest possible positive mass. It
enumerates all 59,048 nonempty signed compositions through ten rows.
For `n` rows and `d` labels there are `C(n−1,d−1) 2^d` choices, giving
`3^10−1` in total. Grouping occurrences into labels preserves precisely
the weights and first-occurrence order relevant to this decision.

| Rule | Shorter prefix | Lower score | Higher score | Exact 2× marks with `M>0` |
|---|---:|---:|---:|---:|
| Exact | 42,466 | 42,466 | 0 | 0 |
| Twice | 58,324 | 55,604 | 862 | 908 |
| Guard | 56,864 | 54,874 | 0 | 602 |

These are [finite counts](../bench/results/crj-posting-oracle/sign-prefix/model.json)
over compositions. They give no estimate of real-world prevalence.

[Probe-order bounds](crj-sign-minimax.md) show why the guarded rule
can favor an adaptive order even when fixed thresholds favor descending
multiplicity. The current implementation uses the input's original order.

## Synthetic diagnostic

The fixture has 8,192 triples. A SPARQL `VALUES` bag fixes the label
order and multiplicities for each case. Its pairs have either a direct
edge to the target or an edge to a dead end. Projection keeps duplicate
endpoint bindings. The oracle constructs the typed bag directly from
the signed multiplicities. The worker checks the embedded response,
a complete ordered response digest and work counters. A separate
initial audit also compares digests of ordered demands, probe events
and proofs. That block is excluded from timing summaries.

The [published audit](../bench/results/crj-posting-oracle/sign-prefix/report.json)
accepts all 495 [attempts](../bench/results/crj-posting-oracle/sign-prefix/runs.jsonl)
including 45 order checks. All arms reproduce the planted multiset, the
same ordered response and the same traversal work within each case.
The selected sign, prefix length and marked rows match independent
predictions. Counting each of the nine fixtures once gives the
following totals.

| Rule | Inspected labels | Marked rows | Sum | Change from full |
|---|---:|---:|---:|---:|
| Linked | 0 | 18,773 | 18,773 | −11,273 |
| Full | 19,465 | 10,581 | 30,046 | 0 |
| Exact | 13,322 | 10,581 | 23,903 | −6,143 |
| Twice | 7,858 | 11,946 | 19,804 | −10,242 |
| Guard | 7,860 | 10,581 | 18,441 | −11,605 |

The guard saves only 332 units against always marking positives on
this particular mix. Its advantage over the unguarded rule is entirely
from `tight`, the scaled counterexample `(+1365,−1706,−1024)`. The
unguarded rule saves two inspections at the cost of 1,365 extra marks.
The guard reads all three labels. The observed equality of marked rows
between guard and full minority is incidental, as the exhaustive check
shows.

Order matters even with the same signed weights. For 4,096 distinct
labels split equally between signs, the exact rule needs all 4,096 on
both `alternating` and positive-first `clustered` because of the tie
convention. Guard needs 2,731 and 1,366 respectively. One positive
label of weight 3,072 and 1,024 negative singletons require just one
inspection when the heavy label comes first. Moving it to the end
requires 1,025 with each prefix rule.

### Shared-host diagnostic clocks

Each cell shows median sign selection / median replay, in nanoseconds,
across five cyclic orders and their five mirrors combined. Each policy ran
in a fresh worker per block. The sign timer is **inside** replay. The
replay timer ends before compaction and destruction of rejected rows.
The complete filter and embedded ID clocks are retained separately.
The shared machine was running other jobs and cache state was
uncontrolled. These measurements diagnose mechanisms and regressions.
They do not establish an end-to-end speedup.

| Case | Linked | Full | Exact | Twice | Guard |
|---|---:|---:|---:|---:|---:|
| alternating | — / 8687 | 5375 / 13104 | 8417 / 16187.5 | 5479 / 13438 | 6146 / 14083.5 |
| clustered | — / 8708.5 | 4479 / 12896 | 8479 / 16646 | 2896 / 11312.5 | 3250.5 / 11667 |
| yes-first | — / 16083 | 958 / 4625 | 313 / 4042 | 250 / 4000 | 249.5 / 3896 |
| late | — / 16395.5 | 1020.5 / 4520.5 | 2396 / 5646 | 2145.5 / 5375 | 2396 / 5666.5 |
| no-first | — / 3958 | 1646 / 5083 | 270.5 / 3979 | 209 / 3854.5 | 291.5 / 3833.5 |
| all | — / 13083.5 | 5645.5 / 9458 | 4396 / 8104 | 2916.5 / 6646 | 3250 / 7166.5 |
| none | — / 4187 | 3104 / 6979 | 4458 / 8312 | 3020.5 / 6979 | 3250 / 7063 |
| tie | — / 10562.5 | 292 / 10604.5 | 292 / 10625 | 208 / 10416.5 | 250 / 10708 |
| tight | — / 7083 | 271 / 7291.5 | 312.5 / 7333 | 208 / 13875 | 208.5 / 7125 |

A shorter prefix can still cost more. On `alternating`, guard inspects
one third fewer labels than full but its median prefix clock is larger.
The full control reads weights only for positives. Prefix rules read
both signs and test a stopping condition each time. The extra work is
particularly visible on `none`, where positive-only marking can also
avoid sign selection entirely. On `tight`, the unguarded rule has the
lowest prefix clock and the highest replay clock. These outcomes argue
for separating inspection, marking and compaction costs before choosing
a policy. All new modes remain opt-in.

## Reproduction

The command uses a fresh private directory. No `TL_` or `TRIPLELIGHT_`
controls may be inherited. The query budget is 128 MiB with spilling,
the decoded cache is 1 GiB and Rayon uses two threads. The builder is
a debug binary. The measured ID worker is a release binary. Use
`--host gcp-diagnostic` on a separately reserved Linux GCP machine
to additionally record a digest of the kernel boot identifier.

```sh
revision=5b3e2257b31dc3e1374f5e0c4bc8daaa4fc0cacd
tmp="$(mktemp -d)"
git worktree add --detach "$tmp/src" "$revision"
export CARGO_TARGET_DIR="$tmp/target" CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
cargo +1.100.0 build --locked --features server,async --bin triplelight \
    --manifest-path "$tmp/src/Cargo.toml"
cargo +1.100.0 build --release --locked --features runtime-probe --bin wdbench-ids \
    --manifest-path "$tmp/src/bench/vldb/wdbench/Cargo.toml"
python3 -B -m bench.vldb.crj.postings.sign_capture \
    "$tmp/target/debug/triplelight" "$tmp/target/release/wdbench-ids" \
    "$tmp/private" --host shared-host --revision "$revision"
python3 -B -m bench.vldb.crj.postings.sign_report "$tmp/private/runs.jsonl"
```

Replay the published projection and model without the worker.

```sh
python3 -B -m unittest bench.vldb.crj.postings.test_sign_prefix
python3 -B -m bench.vldb.crj.postings.sign_prefix \
    | cmp - bench/results/crj-posting-oracle/sign-prefix/model.json
python3 -B -m bench.vldb.crj.postings.sign_report \
    | cmp - bench/results/crj-posting-oracle/sign-prefix/report.json
```
