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
launches a fresh worker with no statistics, a 32 MiB cache, a default 1 MiB
logical query budget and a 20 second engine deadline. All cases run once per
iteration in fixed order. Sample indices -2 and -1 are warmups. Each block
includes successful typed controls after any refusals on the same worker.
A failure, unexpected restart, wrong bag or changed wire digest prevents
a completed receipt.

## Expansion suite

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

## Sorted membership suite

Use a baseline before in-place membership and a candidate containing it.
Reuse the two worker binaries and builder above. Keep both runs, since
their answer requirements differ.

```bash
for budget in 8 1; do
    python3 "$v/join_limits.py" "$work/member-$budget" \
        --builder "$work/builder/release/triplelight" \
        --baseline "$work/a/release/wdbench-ids" \
        --candidate "$work/b/release/wdbench-ids" \
        --suite membership --memory-mb "$budget" --runs 7
done
```

The first edge binds subject and object. The second is a fully bound
membership test with its subject (`pos`) or object (`spo`) supplied by
that row. Each matching input row survives exactly once. The fixture
admits even subject numbers and generates both orientations of each case.
It exercises sorted, uniformly bound input under a query memory budget.
Other inputs retain the existing join paths.

```mermaid
flowchart LR
  subgraph Before
    A[Sorted input] --> B[Full triple probe per row]
    B --> C[Second buffer for surviving rows]
  end
  subgraph After
    D[Check order and count distinct keys] --> E{List size per distinct key}
    E -->|Up to 20| F[Ordered scan]
    E -->|Above 20| G[Seek across gaps]
    F --> H[Compact matching runs in input order]
    G --> H
  end
```

| Case | Input rows | Distinct input keys | Unary list | Matches |
| --- | ---: | ---: | ---: | ---: |
| large | 49,152 | 49,152 | 73,728 | 24,576 |
| dense | 16,384 | 16,384 | 24,576 | 8,192 |
| duplicates | 16,384 | 8,192 | 24,576 | 8,192 |
| sparse | 4,096 | 4,096 | 131,072 | 2,048 |

At 8 MiB all answers must match. At 1 MiB both `large` cases require a
baseline `memory_limit` followed by a successful control. Their two-column
inputs occupy 768 KiB and the separate outputs require 384 KiB. Compacting
in place should return the complete 24,576 rows within the query limit.
Only compare successful latency when both sides completed. Candidate-only
answers still require agreement with independently enumerated bindings
and identical bytes across attempts.

## Anchored chain sensitivity

Use a baseline with the join growth limits and a candidate with the
anchored tail operator. Each run builds the same small graph. The 64 MiB
arm requires both engines to answer every case, including all projected
duplicates. The 1 MiB arm checks which outputs are recoverable when the
ordinary plan would exceed the limit before testing endpoint membership.
At this budget the driver expects 25 refusals from the baseline and 38
fully verified answers from the candidate.

```bash
for budget in 64 1; do
    python3 "$v/join_limits.py" "$work/anchor-$budget" \
        --builder "$work/builder/release/triplelight" \
        --baseline "$work/a/release/wdbench-ids" \
        --candidate "$work/b/release/wdbench-ids" \
        --suite anchor --memory-mb "$budget" --runs 5
done
```

The queries contain two predicate sequences. Parsing each sequence adds
a hidden variable. The five-column intermediate has three projected
columns. Matching bindings with different hidden values remain distinct
occurrences in the result bag.

```mermaid
flowchart LR
  subgraph Before
    A[512 bindings] --> B[Expand front edge]
    B --> C[Expand back edge]
    C --> D[Filter by permitted labels]
  end
  subgraph After
    E[Permitted labels] --> F[Probe back edge in reverse]
    F --> G[Order all middle and endpoint pairs]
    H[512 bindings] --> I[Intersect front edge with permitted middle IDs]
    G --> I
    I --> J[Emit every endpoint witness in input and index order]
  end
```

The 36 main cases cross three front fanouts `f` (1, 8, 32), three back
fanouts `g` (1, 16, 64) and four numbers `h` of admissible labels
(64, 32, 4, 0 out of 64). Each front-edge binding has one potentially
eligible endpoint. The remaining `g − 1` values never match. Unreachable
labels pad the unary list, so changing the miss rate (0%, 50%, 93.75%,
100%) leaves its size unchanged. The baseline reaches its largest
intermediate when `512 × f × (g + 1)` five-ID rows are live. The answer
has `512 × f × h / 64` rows.

A further case with three hidden endpoint witnesses (`m3`) multiplies
the surviving rows by three. The final `wide` control makes the reverse
probe exceed its speculative work limit while the ordinary plan remains
small. All cases use numeric IDs assigned by the builder. No answers
depend on assumptions about the assigned ID order. The driver requires
the same complete response bytes in each block that produces an answer.

The operator only combines the last three greedy steps under a query
budget, with a bound input key and two fresh variables. Prefix counts
must prove that the ordinary order would reach the unary test last.
Sampling, a live filter, a path selection, a DISTINCT witness or a
range restriction keeps the separate steps. Reverse expansion stops
at the smallest of 65,536 pairs, 20 per input row or one per 128 bytes
of free logical budget after the input. These bounds cap speculative
work. The live pair table and its keys count against the query budget.
If either the table or the answer cannot fit, the operator releases
its state and resumes the original plan. This sweep measures the
sensitivity of this family of joins to fanout and selectivity.

## Read the receipt

`measurements.json` records binary and graph identities, worker controls,
expected answers, and every attempt. Apply `baseline_overrides` to
`answers` only for worker A. A null expectation requires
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
