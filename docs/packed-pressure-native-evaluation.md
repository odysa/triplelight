# Small replay allocations reach the fixed-call bound

A direct Rust implementation reached **172,673 B** of live requested
heap over the complete acquisition and five replays, down from
271,832 B on the same worker. The cheapest tested sizing rule
already reaches the [known lower bound](packed-pressure-evaluation.md).
Further optimization trades planning work for smaller total
allocation volume and fewer submitted vector descriptors.

The [protocol](packed-pressure-native-protocol.md) deliberately reused
known cases. This is a mechanism check on 257 contiguous V5 frames,
65,633 synthetic rows, one held interval and a fixed sequence of
demands. It establishes neither a general memory bound for SPARQL nor
an elapsed-time improvement. Every change is inside the staged test
worker. Production paths and defaults are unchanged.

```mermaid
flowchart LR
    subgraph Before
        A[Scoped forward opening] --> F[Full allocation on every replay]
    end
    subgraph After
        B[Price capacity and table together] --> C{Fits grant}
        C -->|Yes| D[One temporary array]
        C -->|No| E[Recorded refusal and aligned scopes]
        D --> I[Checked direct acquisition]
        E --> I
        I --> H[Immutable retained frames]
        H --> J[Price missing flanks]
        J --> K[Allocate only needed replay capacity]
        J -->|Complete hit| Q[Skip temporary allocation]
    end
```

## Native comparisons

Each row aggregates 48 independent ordinary sequences from eight
placements and six grants. The first column of bytes takes a
maximum over every phase and sequence. The next column adds the
48 individual sequence maxima, so it compares independent peaks.
Heap volume adds requested allocations over all phases, including
one opening allocation per retained array. Temporary allocation
counts exclude leases and decoding. All counts are from the same
optimized binary on a shared arm64 Darwin host.

| Policy | Largest live heap B | Sum of sequence peaks B | Heap volume B | Temporary allocations | Positional reads | Vector descriptors |
|---|---:|---:|---:|---:|---:|---:|
| `forward` | 271,832 | 5,542,862 | 12,812,581 | 282 | 1,028 | 113 |
| `shrink` | 172,673 | 4,622,536 | 8,065,024 | 210 | 1,028 | 113 |
| `exact` | 172,673 | 4,608,487 | 7,809,182 | 210 | 1,028 | 113 |
| `memory` | 172,673 | 4,435,469 | 7,536,623 | 210 | 1,028 | 107 |
| `both` | 172,673 | 4,437,507 | 7,661,087 | 210 | 1,028 | 84 |
| `extra` | 172,673 | 4,336,931 | 6,879,583 | 210 | 1,070 | 107 |

* `shrink` retains the earlier scoped forward acquisition and allocates
  the largest original missing group on replay. Across all 48 sequences,
  each maximum declined. The overall maximum fell 36.48%, heap volume
  fell 37.05% and temporary replay capacity fell from 8,099,214 B to
  3,351,657 B. All 72 complete hits skipped the array.
* `exact` rebalances each missing run while keeping the minimum read
  count. The 240 replay capacities sum to 3,095,815 B. Regrouping
  improved 39 replays but lowered only 13 sequence maxima beyond
  `shrink`. On the tight `first` replay at 262,144 B grant, exactly
  170,062 missing bytes, 283 retained bytes and 2,328 decode bytes
  must coexist under this synchronous one-call contract.
* `memory` also optimizes the single opening buffer and maximum table
  together. `both` additionally requires the fewest submitted descriptors
  at the original minimum read count. Both improve 19 sequence maxima
  over `exact`. The latter preserves the same 1,028 reads as `forward`,
  cuts descriptors from 113 to 84, and lowers heap volume 40.21%.
* `extra` permits one more read on each **opening**. It issues 42
  additional reads and lowers nine sequence maxima compared with `both`.
  Replay still sets the largest peak. No rule can cross that bound
  solely by changing the opening under these assumptions.

All policies requested and received exactly 14,010,522 B per ordinary
panel, with 7,067,220 B on openings and 6,943,302 B on replays. They
sent 2,455,032 B directly into the retained arrays and reused
8,832,678 B from them. There was no extra user-space copy into a lease.
These are application submissions and payloads. They do not measure
kernel or device transfers.

## Where the gains cost more

The `memory` policy used more descriptors than `both` in ten openings.
Enforcing the descriptor optimum increased the sum of sequence maxima
by 2,038 B over `memory`, all from one sequence. Compared with the earlier
scoped forward opening, the local capacity of `both` rose on four cases.
The increase was 224 B on `prefix` at 6,171 B, 39,298 B on `prefix` at
131,072 B, and 128 B each on `center` and `straddle` at 6,171 B.
All four sequences had the same peak as `exact` once replay was included.

Both adverse placements at 8,383 B declined the one-buffer plan in
`memory` and `both`, producing **four recorded refusals**. The
8,431 B minimum exceeds the original allowance by 48 B. All four
instead completed through aligned allocation phases. The two
placements needed five temporary opening allocations per fixed-call
arm, including three in the longer case. The largest requested heap
was 8,826 B. `extra` admitted both openings directly, raising total
reads over those sequences from 23 to 25 and lowering that largest
heap to 8,420 B. These cases remain separate from the 48 above.

| Additional planner work on ordinary cases | Trials | Endpoint jumps | Directory comparisons |
|---|---:|---:|---:|
| Replay with `shrink` | 240 | 412 | 2,449 |
| Replay with `exact` or later | 721 | 4,478 | 26,441 |
| Opening with `memory` | 1,635 | 31,441 | 197,130 |
| Opening with `both` | 886 | 15,936 | 98,411 |
| Opening with `extra` | 2,139 | 41,373 | 256,357 |

These counters cover trials of the new bounds, binary searches for
legal group ends and the new opening assembly jumps. The old grouping
path, fixed arithmetic, continuity checks, decoder and I/O work are
outside those counters. A whole missing flank that fits takes a width
check without an endpoint search. Arithmetic lower bounds on capacity
avoid some trials in the original offline solver. The smaller search
domain for `both` can suppress wide-table trials. On the hardest
observed `extra` opening, `suffix` at 6,171 B, the planner alone made
17,751 comparisons. No throughput inference follows. This planner
cost is one reason to test a cheaper decision rule before integration.

## Verification and accounting

The [receipt](../bench/results/vldb-packed-acquire/sequences.json.gz)
contains all 1,800 phases. Each includes planner work, requested heap,
submitted reads, ordered ID digest and aggregate counters. The verifier
reconstructs V5 input from the independent generator, checks every
answer against the earlier verified controls, solves the allocation
geometry again with the independent path program, and recounts searches
with explicit region predicates. All matched. The fault suite passed
11 tests including interrupted partial reads, unsupported vectors,
invalid ranges, early cancellation, corruption of source and retained
data, and truncation. The measured complete transfers had no short
read, vector fallback or interruption. The four planner refusals above
are separate from I/O errors.

The allocator adapter sums live requested heap above the phase
baseline. The opening includes the lease. Replay adds the lease back
to its measured peak because the slot already exists at entry.
Each return retained exactly its lease on opening and zero extra
bytes on replay. Reaching the final partial frame added 2,328 B for
97 triples of three 64-bit IDs. Local buffer feasibility also charges
the largest simultaneous caller view table. The separate heap measure
excludes that stack table, allocator rounding, kernel state and RSS.
The test uses one thread and one low-priority worker with Rust 1.100.0
and Python 3.14.5. The source was pinned before collection.

* Source `8f440dd788dd5f2a208a3fb00b0d610eca5672b4`
* Worker `7ff271fcd2b57e0ef3d4e72acf90a3e695b4f7607dddd58eb441ef3246ae7b72`
* Archive `a275ad4e1fab557b3a4f337db254ed383a2a582a8a4da9b60c9ffd602b73a851`
* Report `60961ed7ccad6631677f51969dc5dfe65c74ce36d725fea4e4597cf760c03118`

## Replay and recollection

Validate the compact anonymous record, including all answer hashes
and allocation intervals, without a native toolchain.

```sh
p=bench/vldb/packed_study
python3 -B "$p/pressure_native.py" > sequences.json
shasum -a 256 bench/results/vldb-packed-acquire/sequences.json.gz sequences.json
python3 -B -m unittest discover -s "$p" -p 'test_pressure*.py'
```

For native recollection, use a fresh worktree at the worker pin on
64-bit macOS or Linux. The stage script creates a private archive
and installs test-only modules in it. No allocator change is linked
into the production binary. Exact binary identity depends on the
host. A new platform can produce different allocator and partial-I/O
behavior. The collector retains raw diagnostics even on failure.
The verifier requires complete successful transfers for the matched
comparison.

```sh
p=bench/vldb/packed_study
t=$(mktemp -d)
bash "$p/pressure_stage.sh" "$t/work"
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 RUST_TEST_THREADS=1 RAYON_NUM_THREADS=1
nice -n 19 cargo +1.100.0 test --manifest-path "$t/work/Cargo.toml" \
    --locked --release -p triplelight-storage --features pos-vectored \
    --lib --no-run --message-format=json-render-diagnostics > "$t/build"
worker=$(python3 -B - "$t/build" <<'PY'
import json,sys
items = [json.loads(row) for row in open(sys.argv[1]) if row.startswith("{")]
path, = [r["executable"] for r in items if r.get("target",{}).get("name") == "triplelight_storage"
         and r.get("executable")]
print(path)
PY
)
nice -n 19 "$worker" --test-threads=1 disk_index::reader::acquire_probe
nice -n 19 python3 -B "$p/pressure_collect.py" "$worker" "$(git rev-parse HEAD)" "$t/run"
python3 -B "$p/pressure_native.py" "$t/run/sequences.json.gz" > "$t/replay.json"
```
