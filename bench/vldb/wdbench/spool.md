# Large complete answers on the derived graph

`wdbench-spool-v1` is an optional untimed diagnostic. It compares two
fresh executions over the same derived graph. It cannot change a primary
timeout, oversized answer, disagreement or latency. Report both sets of
denominators separately.

## Data flow

Before this change, the primary workers returned bounded in-memory bodies.
Larger results had only an overflow status.

```mermaid
flowchart LR
    A[HTTP client] --> D[In-memory response cap]
    B[Java reference] --> D
    C[Embedded ID worker] --> D
    D -->|Complete| E[Canonical typed bag]
    D -->|Too large| F[Primary overflow]
```

The primary HTTP path now requires complete framing. The optional replay
uses a separate capture path. It reads only the selection and provenance
from primary runs. Every replayed answer starts from a fresh execution.

```mermaid
flowchart TD
    A[Primary candidate and reference] --> B[Original receipts]
    B -->|Overflow IDs only| C[Select frozen cases]
    D[Whole gate or full suite] --> C
    C --> E[Java reference]
    C --> F[HTTP or embedded export]
    E --> G[One capped private file at a time]
    F --> G
    G -->|Complete frame| H[Bounded parser and external sort]
    H -->|Digest and counts checked| I[Compare complete typed bags]
    G -->|Failure| J[Incomplete pair]
    H -->|Failure| J
    I --> K[Separate replay receipts]
    J --> K
```

## Reproduce

Follow the [WDBench protocol](README.md) to prepare the query checkout,
bare candidate base, source HDT and private reverse index. Use this
checkout's Java sources, including `HdtSpool.java`. Keep the import and
collision audit receipts. Candidate workers check cardinality at startup.
A manifest hash alone cannot prove graph equivalence.

Use a private disk-backed workspace with at least 640 MiB free for one
raw response and its compressed runs at default limits. Allow additional
space for filesystem overhead, engine scratch and other processes. Use
Python 3.10+ on Linux and the Java classpath from the primary build.

```sh
umask 077
w=bench/vldb/wdbench
mkdir -p "$work/spool-tmp"
export TMPDIR="$work/spool-tmp"
javac --release 17 -cp "$tool/lib/*" -d "$tool/classes" "$w/jena/"*.java

python3 "$w/spool.py" "$src" "$store" "$hdt" "$work/spool-gate" \
    --http "$http" --tool "$tool" --index "$work/foq" --suite gate \
    --capped-from "$work/checked-derived-gate" --capped-from "$work/derived-gate" \
    --max-rows 2000000 --max-bytes 536870912 --scratch-bytes 134217728

WDBENCH_HTTP="$http" WDBENCH_REFERENCE="$tool" python3 "$w/test_spool.py"
```

Omit both `--capped-from` flags for the entire gate. For the full suite
use `--suite full` and corresponding full-suite inputs. Each specified
directory must contain the complete samples of either a primary candidate
or a same-variant Java reference. The selection is the union of all
`oversized_rows` and `oversized_bytes` cases in those inputs, across all
their modes, in frozen query order. An empty union is an error. The runner
checks the source, graph, query identities and sample order and records
the hashes of each receipt and sample stream. It uses no primary answers
in the comparison. Use a fresh output directory for every invocation.

## Separate embedded check

For an embedded comparison build the optional `wdbench-export` binary.
It uses the same raw-ID execution API as `wdbench-ids` and sends no timing
measurements. It writes JSON through `serialize_ids_to` in bounded windows.
The engine still materializes the ID result before applying the row cap.
Keep the query memory budget and the answer file cap separate.

```sh
cargo build --locked --release --manifest-path "$w/Cargo.toml" \
    --features spool --bin wdbench-export --target-dir "$work/build"
exporter="$work/build/release/wdbench-export"
python3 "$w/spool.py" "$src" "$store" "$hdt" "$work/spool-embedded" \
    --ids-export "$exporter" --tool "$tool" --index "$work/foq" --suite gate \
    --capped-from "$work/checked-derived-gate" --capped-from "$work/derived-gate"

WDBENCH_HTTP="$http" WDBENCH_REFERENCE="$tool" WDBENCH_EXPORT="$exporter" \
    python3 "$w/test_spool.py"
```

Choose one candidate per run. The receipt records `candidate_mode` as
`http` or `ids_export`. Both modes run a fresh Jena pass. A pairwise
comparison between the two candidates alone would share an executor.

The [local fixture log](../../results/wdbench-fixtures/spool.txt) records
the combined regression run. The 58-triple fixture exercises an explicitly
converted candidate graph and the Java dictionary view. Both candidate
modes check a 55 × 55 × 55 product against Java and an independently
enumerated digest. The fixture also changes one triple without changing
cardinality and requires a mismatch. These checks establish verifier
behavior only. Follow the [Linux instructions](cgroup.md) to exercise
the three delegated tests skipped on macOS.

## Checks and limits

The runner first opens the read-only Java view with the same 55 checked
substitutions and 56 forward and reverse incidences. It completes that
pass before starting the candidate. Each process verifies the
triple count on every start. A deadline of 60 seconds with two seconds
of exchange grace bounds each capture by default. Use `--timeout`,
`--grace` and `--startup-timeout` to adjust those limits. Java heap,
query memory and cache have separate budgets. This command imposes no
process-wide RSS limit.

Each worker has a private scratch directory. Java acknowledges a closed
file with its row count, byte count and SHA-256 after observing the end
of iteration. Rust uses the same acknowledgement after exporting all
IDs. HTTP uses strict frame boundaries and counts and hashes
the response body during transfer. The [bounded verifier](../verify_select.md)
then reopens the file outside the capture deadline, validates the projected
names and typed bindings, recomputes the wire hash and byte count, checks
any worker-reported row count, and computes the canonical unordered bag digest.
Only that digest and count must agree across engines. Whitespace, variable
order and row order may differ. Blank nodes remain unsupported.

Both captures limit raw response bytes while writing. Java also checks
the row cap during iteration. HTTP checks the row cap during offline
verification after a complete bounded transfer. Scratch and record limits
apply as described in the verifier guide. The raw file is removed after
each attempt, including rejected answers. A forced process kill can leave
private files. Clean these up before reusing the machine.

`receipt.json` names the protocol, complete suite and selected IDs, inputs
and budgets. `samples.jsonl` contains one record per attempted case and
engine. A failed attempt has no typed digest. A timeout or broken exchange
that leaves a worker in doubt causes a restart. `coverage.json` preserves
each pair as `agree`, `mismatch` or `incomplete` and counts unattempted
cases after a handled interruption. A mismatch returns 1. Use
`--require-complete` for exit 2 on any incomplete pair without a mismatch.
A startup or provenance failure aborts the diagnostic. No row text, query
fragments or raw responses belong in the public artifacts.
