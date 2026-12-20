# Exercise join growth under a query budget

This entirely synthetic diagnostic uses the same persistent
[embedded worker](src/main.rs) as WDBench. It needs no query corpus or
real dataset. Run from a checkout containing the driver, with two existing
source trees for the revisions to compare.

```bash
set -eu
export RAYON_NUM_THREADS=2
v=bench/vldb/wdbench
work=$(mktemp -d)
cargo build --release --locked --manifest-path "$BASE/$v/Cargo.toml" --target-dir "$work/a"
cargo build --release --locked --manifest-path "$CANDIDATE/$v/Cargo.toml" --target-dir "$work/b"
cargo build --release --locked --bin triplelight --target-dir "$work/builder"
python3 "$v/join_limits.py" "$work/result" \
    --builder "$work/builder/release/triplelight" \
    --baseline "$work/a/release/wdbench-ids" \
    --candidate "$work/b/release/wdbench-ids" --runs 5
```

`BASE` and `CANDIDATE` are absolute checkout paths. The output directory
must be new. The driver builds one small immutable store. Each ABBA block
launches a fresh worker with no statistics, a 32 MiB cache, a 1 MiB logical
query budget and a 20 second engine deadline. All cases run once per
iteration in fixed order. Sample indices -2 and -1 are warmups. Every
refusal is immediately followed by a successful typed answer on the same
worker. A failure, unexpected restart, wrong bag or changed wire digest
prevents a completed receipt.

## Work performed

```mermaid
flowchart LR
  subgraph Before
    A[Input rows] --> B[Repeat equality scan per row]
    A --> C[Separate expanding tasks]
    C --> D[Check combined row size after expansion]
  end
  subgraph After
    E[Input rows] --> F[Filter independent equalities once]
    F --> G[Bound exact copies per match]
    E --> H[Group and count connected matches]
    H --> I[Shared limit across parallel tasks]
    I --> J[Append admitted rows in input order]
    G --> J
  end
```

`equal0`, `equal128` and `equal3` combine 4,096 independent rows with
8,192 candidate triples. The repeated variable requires equality between
two positions. Respectively zero, 128 and three triples match. The first
and last cases fit the budget, yielding zero and 12,288 rows. The middle
case must report `memory_limit`. The raw candidate interval alone does
not determine the charge.

The other cases exercise connected joins. Each pair has a large fan-out
that exceeds the query budget and a one-match control. The dense control
uses a different key on each of 16,384 input rows. Join names denote the
intended shape. The driver observes answers and refusals from the public
worker protocol. Direct executor tests check the individual access paths.

| Shape | Input rows | Distinct input keys | Refusal fan-out |
| --- | ---: | ---: | ---: |
| Generic predicate | 2,048 | 1 | 128 |
| Sorted merge | 8,192 | 1 | 128 |
| Hash | 16,384 | 2 | 32 |
| Cursor | 2,048 | 1 | 128 |
| Sort and gather | 16,384 | 2 | 32 |

No test would generate more than 1,048,576 answer rows even with delayed
budget checks. The admission limit counts logical input and output IDs
for a join step. It excludes allocator slack, temporary sort and scan
buffers, hash tables, dictionary and index caches, and the copy made
during final concatenation. Process isolation remains a separate control.

## Read the receipt

`measurements.json` records binary and graph identities, worker controls,
expected answers, and every attempt. A null expectation requires
`memory_limit`. Expected typed bags come from enumerating the generated
matches independently. The driver checks each full response and compares
raw SHA-256 across all blocks.

- `ids_ns` covers parsing and execution through the last ID consumed, or
  time to report the refusal. Successful typed serialization follows the
  ID timer.
- `wall_ns` includes request exchange and answer transfer. Python checks
  follow both timers.
- `worker_cpu_s` is child user plus system CPU time for one entire worker
  lifetime, including startup, warmups and answer serialization.
- `peak_kib` is Linux `VmHWM` read near the end of the block, or null when
  unavailable. It describes all cases in that process together.

Report completed queries and refusal costs separately. Preserve both
warmups and measured samples. Process restarts leave OS page cache state
uncontrolled. Results on these generated joins do not estimate corpus
coverage or query throughput.
