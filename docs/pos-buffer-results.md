# Buffering interleaved POS output

The [preregistered model](pos-buffer-protocol.md) counts one run
for a contiguous body write and its paired directory write. The
[compact planner](pos-stream.md) already knows completion order.
Can it reduce physical output fragmentation without a spool, a new
format, or a larger buffer?

```mermaid
flowchart LR
  subgraph Before
    P[Rank plan] --> O[One open output run]
    O --> W[Paired writes]
  end
  subgraph After
    R[Rank plan with completion ordinal] --> A[Exact schedule comparison]
    A --> B[Original on ties]
    A --> C[Bounded continuation queue]
    R --> D[Replay and encode]
    D --> B
    D --> C
    B --> F[Count and directory checks]
    C --> F
    F --> V[Validate and seal]
  end
```

## Physical controls

The [event stream](../bench/results/vldb-pos-buffers-v1/events.jsonl.gz)
contains all 192 attempts. Four policies on six earlier snapshots each
run through the original writer, six forced queue sizes and the automatic
minimum. The three heavy policies without a useful proposal decline
before scheduling. This accounts for 24 vetoes, with no file produced.
All 168 emitted files have the same size and SHA-256 as their earlier
[physical controls](pos-order-results.md) and passed the writer's
internal forecast and directory checks. A separate Python reconstruction
recovers each schedule from the earlier physical ranks, independently
recomputes all pricing and admission decisions, and verifies file
identities and diagnostics. No partial files or mismatches occurred.

Each entry shows **original runs → automatic runs (slots)**. A dash
inside parentheses means the original writer won the tie. Light and
heavy use the original (100,256) and (1000,64) prices.

| Input | Inline | Unpriced sharing | Light | Heavy |
|---|---:|---:|---:|---:|
| Synthetic V5 | 3997 → 85 (8) | 3996 → 72 (8) | 3996 → 74 (8) | 3997 → 83 (8) |
| Synthetic V6 | 3996 → 45 (16) | 3996 → 40 (16) | 3996 → 41 (16) | veto |
| SP² V6 | 1029 → 83 (4) | 1029 → 80 (4) | 1029 → 81 (4) | 1029 → 83 (4) |
| Citations V6 | 4 → 3 (1) | 1 → 1 (–) | 2 → 2 (–) | 4 → 3 (1) |
| Ontology V6 | 104 → 9 (8) | 104 → 9 (8) | 104 → 9 (8) | veto |
| Compact V6 | 501 → 78 (8) | 501 → 77 (8) | 501 → 77 (8) | veto |

Across the 21 admitted cases the original issues 33,916 pairs and
automatic selection issues 1,035. Each file has two additional fixed
writes for the header and footer. These totals weight the synthetic
graphs heavily. The original wins ties on two already contiguous
citation layouts. In the inline citation case, forcing 32 slots raises
the run count from 4 to 100. Smaller batches can fragment a single
predicate even when many slots are idle.

| Slots | Original | 1 | 2 | 4 | 8 | 16 | 32 | Auto |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Total pairs | 33916 | 24143 | 14703 | 7285 | 1151 | 1531 | 2811 | 1035 |
| Regressions vs original | 0 | 0 | 3 | 4 | 4 | 4 | 4 | 0 |

The independent offline ablations minimize over slot counts separately
for each admitted case. Least-recent continuation eviction takes 1,164
pairs. Fixed longest-prefix boundaries with deadline eviction take
1,039. Dynamic boundaries take 1,035. All four incremental savings
over fixed boundaries come from SP². The combined pressure and capacity
lower bound summed over these per-case grids is 786. Optimality on
this panel remains open. The [two-slot counterexample](pos-buffer-protocol.md)
precludes a general optimality claim.

## Cost and limitations

The candidate is opt-in under `TL_POS_OUTPUT=stream` and the existing
`TL_SHARED_POS=share` or `transpose` path. `TL_POS_BUFFERS=auto`
compares six queues with the original, breaking ties first toward
the original and then fewer slots. A fixed choice of `1`, `2`, `4`,
`8`, `16` or `32` compares only that queue and forces it even on a
loss. The default is `off`. `TL_POS_OUTPUT_TRACE=1` records forecasts
and actual paired requests. The counts refer to application-level
`write_all_at` operations. Short writes can require retries. Neither
page writeback nor device operations can be inferred from this count.

The inverse completion order temporarily occupies the high half of the
existing packed rank word. It is replaced by a 48-bit byte offset once
the forecast is complete. Slot size stays 16 bytes. The queue divides
the same 256 KiB among k runs, deducting 64 bytes per run before using
the page for forward payload and reverse directory growth. A compile-time
check bounds each allocated run descriptor. Fixed stack state uses the
existing planner scratch. Reversing the 36-byte records before flush
preserves byte order. No spool, second rank array or format change is
needed. Forecasting costs a pass per choice, with at most k moves
inside the small queue per event. That extra work can dominate a cheap
write.

The shared Darwin ARM64 host supplies functional and resource evidence.
Whole-worker peak RSS ranges from 3,997,696 to 5,423,104 bytes. Among
the 21 admitted cells, automatic selection raises peak RSS in ten
comparisons. The paired change ranges from −212,992 to +344,064 bytes.
All process timings and kernel block counters are retained. Darwin
reports zero block outputs even for completed files. Each worker runs
once per setting, always in the same sequence. There is no cache
control or paired timing inference. The experiment isolates assignment,
encoding, writing and sealing on prebuilt immutable sources. It does
not establish full ingestion speed or any query effect. No default
policy changes follow.

## Reproduction

Use the six independent input snapshots from the
[ordered writer study](pos-order-results.md) under
`$STORES/<graph>/independent/db`. Use a fresh release directory and
absolute Cargo target path. Build in an isolated checkout at
[7089b339](https://github.com/odysa/triplelight/commit/7089b339db8e7ff73c6514383270344372c74eb8).

```sh
set -eu
test "$(git rev-parse HEAD)" = 7089b339db8e7ff73c6514383270344372c74eb8
git diff --quiet HEAD -- crates
mkdir "$RELEASE"
git rev-parse HEAD > "$RELEASE/revision"
cargo +1.100.0 test --locked --release -p triplelight-storage --lib --no-run \
  --message-format=json > "$RELEASE/messages.jsonl"
python3 - "$RELEASE" <<'PY'
import json, pathlib, shutil, sys
r = pathlib.Path(sys.argv[1])
items = map(json.loads, (r / 'messages.jsonl').read_text().splitlines())
exe, = [i['executable'] for i in items if i.get('executable') and
        i['target']['name'] == 'triplelight_storage' and i['profile']['test']]
shutil.copy2(exe, r / 'pos_buffer_test')
PY
```

From the [frozen driver](https://github.com/odysa/triplelight/commit/6319d61996cf53eda3c9049c0dca58093789398d)
run the first two commands. Use the evidence checkout for the last
two. `$SCRATCH`, `$OUTPUT` and `$DETAILS` must be new paths outside
the controls. The physical run retains every generated POS file.

```sh
P=bench/vldb/packed_study
python3 -B "$P/output_trial.py" "$RELEASE" "$STORES" "$SCRATCH" "$OUTPUT"
python3 -B "$P/check_output.py" "$OUTPUT" --details "$DETAILS"
python3 -B "$P/check_output.py" bench/results/vldb-pos-buffers-v1/events.jsonl.gz
python3 -B -m unittest discover -s "$P"
```

The earlier [structural failure](../bench/results/vldb-pos-buffers-v1/initial-cycle.txt)
on `3a771d97` linked the queue to the whole mutable replay plan.
The measured revision instead hands encoded frames to a bounded
sink. The planner owns replay, and the queue only consumes completed
records. The repository allowlist is unchanged.
