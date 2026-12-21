# Read-only POS replay on an existing four-order snapshot

Use the executable from the pinned [streaming source](https://github.com/odysa/triplelight/commit/b9fda48ccb614179e32296be0e5f138c94e5267a).
The replay implements the [placement plan and price envelopes](pos-stream.md).
A snapshot is the directory containing `MANIFEST`, `dictionary.unified`,
`spo`, `pso`, `pos` and `osp`. The default input is the existing
[derived-55-v1 WDBench base](../bench/results/vldb-wave48/import.json).
The runner checks its exact manifest SHA-256, file lengths, index
versions, row counts and footer identities. No import or copy is needed.

## Frozen source and runner

From an isolated checkout at the pinned source, use a new release directory.

```sh
set -eu
test "$(git rev-parse HEAD)" = b9fda48ccb614179e32296be0e5f138c94e5267a
git diff --quiet HEAD -- crates
cargo +1.100.0 build --locked --release -p triplelight-storage --example pos_audit
mkdir "$RELEASE"
git rev-parse HEAD > "$RELEASE/revision"
cp "$CARGO_TARGET_DIR/release/examples/pos_audit" "$RELEASE/"
(cd "$RELEASE" && sha256sum pos_audit revision > CHECKSUMS)
```

Set `CARGO_TARGET_DIR` to an absolute target directory before building.
The separate runner consists of `pos_stream.py` and `stream_certificate.py`
from this release's `bench/vldb/packed_study` directory. A fresh receipt
path outside the snapshot is required. Run alone on the benchmark host.

```sh
(cd "$RELEASE" && sha256sum -c CHECKSUMS)
python3 -B pos_stream.py run "$RELEASE" "$SNAPSHOT" "$RECEIPT"
python3 -B pos_stream.py verify "$RECEIPT"
```

The process has a 256 MiB operator reservation. The published geometry
charges 219,971,296 bytes. The calculated plan has zero temporary data
files. The executable opens file handles read-only. The runner writes
one small receipt, and compilation requires its own target directory.
A receipt contains the binary digest, boot digest, platform, file
inventory, raw stderr counters, exit status, `wait4` peak RSS and work
counters. The wrapper records a failure before returning an error and
refuses to overwrite a prior receipt. Keep every failed receipt.
It checks file identities and modification/change times again afterwards.
Only pre-existing immutable snapshots are valid inputs.

## Scope

A single pricing pass compares six scenarios on exactly the same ranks.

| Scenario | Scans per thousand | Bytes per call |
|---|---:|---:|
| unpriced | 0 | 0 |
| light | 100 | 256 |
| heavy | 1,000 | 64 |
| highcall | 1,000 | 256 |
| light_transfer | 100 | 0 |
| transfer | 1,000 | 0 |

The last two supply the zero-call upper choice envelopes. Report the
independent, scatter and ordered scores, proposal decisions including
ties, certified intervals and exact pre-veto counts. The score uses
one **separate** donor request for each overlapping key. It cannot
predict a reader that batches or reuses OSP donors.

The second OSP pass recomputes every proposed payload. At each rank
it compares canonical payload length, bytes, directory CRC and last
key against POS, then independently decodes POS and compares all rows.
For every eligible reference it invokes the existing shared reader on
the OSP file and compares the projected rows as well. A first-pass
SHA-256 directory check binds each source to its footer, with CRC-32C
and order checks on every decoded PSO boundary and every OSP frame.
This verifies projection equivalence to POS, without validating every
PSO payload, SPO row or dictionary entry.

The two OSP sweeps, donor lookups and positional POS comparisons make
this a diagnostic. No cold-cache reset is implied. The elapsed time
includes independent checks and excludes physical output writes.
Do not use it for build throughput or query performance. A theoretically
favorable score warrants an actual held-out build and workload trial
before any policy decision.

For a small control, append `--control synthetic-v5`, `--control synthetic-v6`,
`--control sp2-v6`, `--control citations-v6`, `--control ontology-v6` or
`--control compact-v6` and point to the corresponding independent base
from [the physical study](pos-order-results.md). These explicit controls
allow their own inputs and are excluded from WDBench claims.
