# Embedded sensitivity on the positive YAGO packet

This post-hoc campaign follows the [negative HTTP sensitivity](../../results/system-yago-v5/).
It asks whether the positive-only regression persists in the two embedded
Rust interfaces, and which query controls account for the difference.
Use the same executable revision `b936ea84`, the same query and graph
bytes, and require the six store files to match the HTTP evidence by
SHA-256. Compare all eight subsets of the following groups.

| Group | Query controls |
|---|---|
| C | Paired CRJ, two matched factors, project-carry frames, auto sweep |
| F | Auto factorized COUNT |
| P | Calibrated intersection choice with all five packed reader settings |

`base` is the empty subset. `CFP` exactly matches the HTTP `auto`
bundle. The [plan](embedded_packet.py) names each switch in the frozen
[policy](../yago_http/policy.json). P changes both the decision mechanism
and the enabled storage kernels.

Use two single-worker blocks per graph and mode. Start a fresh process
for each policy. Sort names by SHA-256 of `YAGO/7/` plus the policy name.
Use that order on compact IDs in the first block and reverse it whenever
changing mode, graph or block. Reverse the order of modes in block two.
Every worker gets one `id-000` opening request, a graph-count guard,
a first pass over 106 positives plus one predicate histogram, then three
subsequent passes in reverse, forward and reverse order. Use 128 MiB for
the disk block cache, 128 MiB query budget, 8 s engine timeout, 30 s
transport deadline, 50,000 rows and 32 MiB reply cap. No deliberate
page eviction. Keep every result and expired or blocked slot.

After both timed blocks, use two additional ID processes for the empty
and full subsets, only through the first pass, with representation and
CRJ logging enabled. Trace decisions describe the separate runs only.
Never pool their timings into the main results.

Eligibility requires exact graph and histogram checks, an exact first
pass and three exact warm results for that label per contributing
process. Verify typed terms against the independently cross-checked
HTTP manifests. For summaries take the median of six eligible warm
measurements across blocks for each label, per surface. Show all
three-time block medians, the direction of each paired change, their
geometric mean, and the ratio of sums. Pair each prefix of flags with
its counterpart differing by one factor, including all interactions.
Keep first-process, wall, CPU and warm engine time separate. Each Rust
clock covers query execution and a scan of materialized ID or owned
rows before the worker serializes RDF terms for independent checking.

```mermaid
flowchart LR
  subgraph Before
    G[Two verified YAGO projections] --> H[Typed HTTP packet]
  end
  subgraph After
    G --> B[Rebuild exact six-file snapshots]
    H --> S[Positive questions and independent targets]
    S --> M[Eight policy subsets and reciprocal process order]
    B --> M
    M --> D[ID worker]
    M --> O[Owned worker]
    M --> T[Separate decision traces]
    D --> L[Typed body journal and two clocks]
    O --> L
    T --> L
    L --> A[Per-block and pooled sensitivity]
  end
```

## Replay

The [report](../../results/system-yago-v7/) includes the verified
entity ledger. Offline replay uses Python 3.11 or newer.

```sh
suite=bench/vldb/yago_embedded
evidence=bench/results/system-yago-v7
python3 -B -m unittest discover -s "$suite"
python3 -B "$suite/embedded_report.py" "$evidence/ledger.json.gz" "$evidence/summary.json"
```

Follow the [HTTP preparation instructions](../yago_http/README.md)
for `$YAGO_WORK/panel` and the `$CANDIDATE` builder. In a separate
clean checkout at `b936ea84ab187a3485b9511a9ea9c31664bff52d`
use a fresh private `$EMBEDDED` directory and the following commands.

```sh
mkdir "$EMBEDDED"
git rev-parse HEAD > "$EMBEDDED/revision"
CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 CARGO_TARGET_DIR="$EMBEDDED/target" \
  cargo +1.100.0 build --manifest-path bench/vldb/wdbench/Cargo.toml \
  --release --locked --features owned --bin wdbench-ids --bin wdbench-owned
cp "$EMBEDDED/target/release/wdbench-ids" "$EMBEDDED/target/release/wdbench-owned" "$EMBEDDED/"
(cd "$EMBEDDED" && shasum -a 256 wdbench-ids wdbench-owned revision > checksums)
```

A local compiler wrapper initially expired at six minutes after
producing the owned worker. The same offline Cargo command resumed on
the same sources and target and produced both checked executables
before any data run. No benchmark process was retried.

Return to this checkout for a new run. Use a fresh output directory
and the same host guard as the HTTP collector. Reserve 15 GiB free
space with 1.5 GiB headroom for admission. The collector retains
process statuses and private stderr, deduplicates response bodies by
SHA-256, and records every ordered stage. The pack step requires a
complete journal. It recomputes typed answers and validates timings,
guard coverage, body checksums, order, attempts, worker cardinalities,
and file identities.

```sh
nice -n 10 python3 -B "$suite/embedded_collect.py" "$YAGO_WORK/panel" \
  "$CANDIDATE" "$EMBEDDED" "$WORK/embedded"
python3 -B "$suite/embedded_report.py" "$WORK/embedded" \
  "$WORK/report.json" --pack "$WORK/ledger.json.gz"
```
