# Read-only replay of POS output schedules

The [first audit](pos-stream-audit.md) verifies proposed shared
projections and independent POS bytes on an immutable snapshot.
This second audit adds [buffered output forecasts](pos-buffer-protocol.md)
and a record for each frame. The original six-arm audit still runs
without a journal when `TL_POS_AUDIT_FRAMES` is unset. Production
builders are single-arm and ignore this flag.

```mermaid
flowchart LR
  subgraph Before
    X[Immutable snapshot] --> A[Read-only placement]
    A --> B[Aggregate counters and POS comparison]
  end
  subgraph After
    Y[Same immutable snapshot] --> C[Read-only placement]
    C --> D[Frame journal in completion order]
    C --> E[Forecasts and POS comparison]
    D --> H[Compress and verify digest]
    H --> R[Standalone replay]
    R --> F[Reconstructed prices and schedules]
    F --> G[Compare all 73 lines]
    E --> G
    B --> I[Check all common output]
    E --> I
  end
```

## Trace format

Each little-endian 64-bit word describes one completed frame. Its
position in the stream is the zero-based completion ordinal. No RDF
terms, term IDs or host paths occur in the binary stream.

| Bits, inclusive | Quantity |
|---|---|
| 0–22 | Logical POS rank |
| 23–35 | Local encoded length in bytes |
| 36–43 | Distinct overlapping (predicate,object) prefixes minus one |
| 44 | First key continues the preceding logical frame |
| 45–58 | Candidate donor bytes, zero when ineligible |
| 59–63 | Selected for light, heavy, highcall, light_transfer and transfer, in order |

The unpriced arm takes every candidate. The encoder rejects ranks
beyond 23 bits, local lengths outside 27–6171, nonzero donor lengths
outside 27–12342, key counts outside 1–256, impossible flags and
unsupported masks. The journal contains exactly eight bytes per
physical POS frame. The reader rejects duplicate ranks, impossible
tail lengths, truncation, trailing bytes and inconsistent price bits.

[Independent Rust replay](../bench/vldb/packed_study/buffer_replay.rs)
uses only the row count and the journal on stdin. It has no engine
dependency. It verifies the choices against each price, reconstructs
stored bytes, all primary and donor reads and the whole-plan vetoes,
and counts surviving continuation edges using a deadline tree. The
engine uses physical slots and a short sorted run queue. The replay
compares 6 veto lines, 18 prices, 42 forecasts, 6 choices and the
final verification counters. Forecasts include pre-veto choices.
A vetoed configuration has no physical output.

The original receipt also binds input geometry, admission, partial
frame peak, PSO boundary bytes and the independent row comparison.
These source-level checks cannot be inferred from the journal alone.
The journal is sufficient for replaying costs on the evaluated geometry.
It neither proves source authenticity by itself nor records actual
physical writes. The [separate physical controls](pos-buffer-results.md)
verify physical products.

## Pinned reproduction

For the engine use
[31edb450](https://github.com/odysa/triplelight/commit/31edb45000f95c1c8ef8ec58da11dd2f639205c8)
in an isolated checkout. Set an absolute `CARGO_TARGET_DIR` and fresh
`RELEASE` and `RECEIPT_DIR` paths. Leave the existing snapshot and
earlier receipts untouched.

```sh
set -eu
test "$(git rev-parse HEAD)" = 31edb45000f95c1c8ef8ec58da11dd2f639205c8
git diff --quiet HEAD -- crates
cargo +1.100.0 build --locked --release -p triplelight-storage --example pos_audit
mkdir "$RELEASE"
git rev-parse HEAD > "$RELEASE/revision"
cp "$CARGO_TARGET_DIR/release/examples/pos_audit" "$RELEASE/"
(cd "$RELEASE" && sha256sum pos_audit revision > CHECKSUMS)
```

For the acquisition and replay tools use
[6f43ac3d](https://github.com/odysa/triplelight/commit/6f43ac3df8a319faa64fbec7c67692c8b2071b38).
Only `buffer_audit.py`, `pos_stream.py` and `stream_certificate.py`
are needed beside the executable on the measurement host. The
default graph is the existing derived-55-v1 snapshot. The six small
controls use the explicit `--control` names in the first audit.

```sh
P=bench/vldb/packed_study
(cd "$RELEASE" && sha256sum -c CHECKSUMS)
python3 -B "$P/buffer_audit.py" run "$RELEASE" "$SNAPSHOT" "$RECEIPT_DIR"
rustc +1.100.0 --edition 2024 -O -D warnings "$P/buffer_replay.rs" -o "$REPLAY"
python3 -B "$P/buffer_audit.py" verify "$RECEIPT_DIR" "$REPLAY" \
  --baseline "$FIRST_RECEIPT_JSON"
```

The runner checks manifest and file identities before and after the
process, caps binary output at its expected size, bounds stderr and
uses a 5,400-second child deadline. The 256 MiB operator budget and
219,971,296-byte estimated WD geometry are unchanged. A 64 KiB
journal buffer is live while the output writer and its 256 KiB
reserve are idle. On the WD geometry the expected raw journal is
39,174,000 bytes. The runner caps raw journals at 40 MiB and gzip
files at 41 MiB. Both files temporarily coexist during a checked
round trip. Reserve 100 MiB for capture separate from compilation.

The recorded process wall time includes writing the raw journal,
both OSP passes, verification and all forecasts. Compression time
is measured separately after the child exits. Directory and file
checks and independent replay are outside the measured child.
The runner retains the raw and gzip byte counts and both SHA-256
digests. It refuses to reuse an existing output directory. Preserve
any failure directory. Do not infer throughput, disk bandwidth,
query latency or cold-cache behavior from this audit.

## Six control replays

On one shared Darwin ARM64 host these [six journals](../bench/results/vldb-pos-journal-v1/)
match all 438 independently reconstructed lines and the six earlier
audit transcripts after removing the schedule diagnostics.
The [regression suite](../bench/vldb/packed_study/test_buffer_audit.py)
also checks every field of all 17,696 frame records against the earlier
independently decoded physical controls. It tests malformed streams
and runs the standalone verifier without a source store.

| Graph | Raw bytes | Gzip bytes | Process peak RSS bytes |
|---|---:|---:|---:|
| Synthetic V5 | 43,832 | 11,590 | 2,736,128 |
| Synthetic V6 | 43,832 | 11,593 | 2,818,048 |
| SP² V6 | 31,264 | 11,067 | 3,358,720 |
| Citations V6 | 11,032 | 5,889 | 2,605,056 |
| Ontology V6 | 2,240 | 1,426 | 2,539,520 |
| Compact V6 | 9,368 | 5,547 | 3,522,560 |

```sh
python3 -B -m unittest discover -s bench/vldb/packed_study -p test_buffer_audit.py
```
