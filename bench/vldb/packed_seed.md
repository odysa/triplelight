# Fused unary restrictions in multi-column basic graph patterns

The opt-in seed operator intersects two unary restrictions before expanding their surviving IDs into complete rows. This retains the join order, including the optimizer's tie breaks. The underlying [tail projection](packed_tail.md) is independent of the execution change.

```mermaid
flowchart LR
  subgraph Before
    A[One empty row] --> B[Materialize width w for every first match]
    B --> C[Keep matching IDs from pattern two]
    C --> D[Resume original plan]
  end
  subgraph After
    E[One empty row] --> F[Check first two choices]
    F -->|same variable| G[Plain cursor or compressed intersection]
    F -->|otherwise| H[Original join]
    G --> I[Materialize width w for survivors]
    I --> J[Resume original plan]
  end
```

## Scope and proof

Each participating pattern has a constant predicate, one other constant and one variable. Both patterns must bind the same variable. The input is exactly one empty mapping, the BGP contains at least three patterns and the row width is at least two. The operator declines pushed ranges, active filters, path selections and projected witness elimination.

The leading pattern scans a single ordered two-key interval. Every candidate ID occurs once. Evaluating the second pattern for each candidate retains precisely the sorted intersection of both intervals and binds no additional variables. Expanding only these survivors therefore yields the identical flat sequence, with every other slot still unbound. This also covers repeated restrictions. Later joins retain multiplicity, including repeated visible rows from hidden variables. No DISTINCT semantics are assumed.

In a fixed plan the first two positions are known. In a greedy plan, the second estimate depends on the variables bound by the first step and the initial output row. Seeking the lowest ID under that first prefix reproduces that row exactly. The optimizer uses the usual estimate and tie break. Spoke sampling requires many input rows and a pure set of connected free spokes, which excludes both of these initial decisions. A planner choice of a connecting edge before the second unary constraint remains in force.

With row width `w`, first-prefix size `n` and intersection size `k`, the two-step path first constructs `n * w` IDs. The fused path instead produces `k * w` output IDs. This bound concerns the first two steps alone. A disconnected later product or large answer can still exceed the budget.

## Reproduction

Use the build and graph commands in [the tail protocol](packed_tail.md). The optional ten-case suite uses the same fixture. It checks two output columns, reversed orientation, repeated patterns, hidden multiplicity, ordered slicing and a filtered control. The harness adds a plain cursor arm with all compressed settings disabled. The `packed` arm declines to the original plan when storage cannot project the intersection. The `adaptive` arm uses the plain fusion on that decline.

```bash
python3 bench/vldb/packed_tail.py bench "$work/fixture" "$work/plain" "$work/seed.json" \
  --release "$b" --baseline "$a" --seed packed --layouts adaptive --runs 7 --passes 2 --diagnostics
```

For a timing-free applicability replay, use the private pinned corpus and the mapped billion-triple base. The separate [worker](wdbench/worker.py) uses two Rayon threads, 1024 MiB disk cache, 1024 MiB logical query budget, a 60 second query deadline with two seconds of client grace, 100,000 rows and 32 MiB typed output. Both modes run with statistics disabled. The worker restarts after an aborted response. The diagnostic uses no cgroup and supplies no timing claims. Keep it separate from controlled system comparisons.

```bash
v=bench/vldb/wdbench
cargo build --locked --release --manifest-path "$v/Cargo.toml" --target-dir "$work/ids"
python3 "$v/packed_dispatch.py" "$WDBENCH_SOURCE" "$WDBENCH_BASE" "$work/dispatch" \
    --http "$b/triplelight" --ids "$work/ids/release/wdbench-ids" --cohort pairs
python3 "$v/packed_compare.py" "$WDBENCH_SOURCE" "$work/dispatch" "$JENA_FULL" \
    "$work/checked.json" --export "$work/pairs.json"
python3 "$v/packed_compare.py" "$work/pairs.json" "$JENA_FULL" "$work/replayed.json"
cmp "$work/checked.json" "$work/replayed.json"
```

The structural screen only parses the hash-pinned `multiple_bgps` file. `--cohort all` replays all 2,658 identities without using this screen to exclude other families. Each arm visits the same frozen order in its own fresh worker. The public projection includes the exact typed result size and digest or failure code, worker segment number, allowlisted dispatch counters and embedded result count when present. It exports no query bodies or answer terms. Compare like cohorts only. Access to resident projections depends on warmup history, arm order within a process and worker restarts.

## Observed applicability

The [portable diagnostic](../results/vldb-packed-dispatch/pairs.json) contains 1,840 attempts from the 184 structurally eligible cases only. Of 681 multi-pattern BGPs, 61 had one visible variable with at least two unary restrictions, 123 had several visible variables and a repeated constrained slot, and 497 lacked this shape. The single-output star projector already handles the first group. The seed operator could fuse exactly 73 of the 123 multi-output candidates in this plan.

| Replay | Single-output queries projecting lists | Multi-output fused by a plain cursor | Multi-output fused by compressed projections | Completed typed answers |
| --- | ---: | ---: | ---: | ---: |
| HTTP or IDs, off | 0 | 0 | 0 | 72 |
| HTTP or IDs, plain | 0 | 73 | 0 | 72 |
| HTTP or IDs, stream | 6 | 0 | 21 | 72 |
| HTTP, full | 7 | 0 | 24 | 72 |
| IDs, full | 9 | 0 | 32 | 72 |
| HTTP, adaptive | 7 | 49 | 24 | 72 |
| IDs, adaptive | 9 | 41 | 32 | 72 |

A projection event indicates that at least one posting was built or reused. A fused seed event requires a completed intersection. Across the ten arms, each recorded 85 memory limits and 27 oversized answers. On HTTP these included 17 byte limits, each causing a restart, and 10 row limits. Each embedded arm had 27 row limits and a single persistent worker. Comparisons of the same 72 completed answers agree across all modes and settings. Only two compressed multi-output seed queries finished in each full arm. Streaming had zero completed compressed multi-output seed queries. This test demonstrated no completion improvement. In particular, reducing the first intermediate cannot resolve unbounded final products.

The independent original-HDT Jena pack had SHA-256 `b5ead0fdf9846d425542df1499404e9be9583204dee5423e32ffeabb4b12ecb9`. Replay it as `JENA_FULL` in the final comparison command using the published diagnostic. The output SHA-256 was `dfe6841dab1f0c89f8e9ad36a40a015d3ff14e1bf5c3a31f506151fc6f19b7f7`. Each arm had 70 typed matches totaling 272,160 rows, including ten empty answers, with zero mismatches among completed pairs. Jena returned an unsupported blank-node outcome on `multiple_bgps/450` and timed out on `multiple_bgps/209`. These two candidate answers remain independently unresolved. Both sides were incomplete on 112 cases.

The original graph and [mapped candidate graph](wdbench/variant.json) differ. The [mapping scope](wdbench/audit.md) covers 183 cases, with 69 typed matches. One further match has unknown mapping sensitivity. This comparison is supplementary. A same-graph reference and new benchmark data are needed before considering any change to the default.
