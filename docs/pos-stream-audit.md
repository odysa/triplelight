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

## Published local checks

The [six retained receipts](../bench/results/vldb-pos-stream-v1/) use
the same ARM64 Darwin boot, compiler 1.100.0 and optimized executable.
This shared host supplies verification and capacity observations only.
Each replay reuses the original independent control for that graph
and inspects every eligible donor, including rejected choices.

| Input | Rows | References | PSO body B decoded | Peak unfinished frames | Process peak RSS B |
|---|---:|---:|---:|---:|---:|
| Synthetic V5 | 1,402,467 | 1,483 | 9,606 | 19 | 2,752,512 |
| Synthetic V6 | 1,402,467 | 1,483 | 3,022 | 19 | 2,818,048 |
| SP² V6 | 1,000,206 | 1,748 | 36,687 | 46 | 3,178,496 |
| Citations V6 | 352,807 | 1,379 | 549 | 1 | 2,408,448 |
| Ontology V6 | 71,496 | 28 | 3,899 | 9 | 2,424,832 |
| Compact V6 | 299,694 | 114 | 61,714 | 65 | 3,506,176 |

The independent Python replay reconstructs key overlap and physical
placement from the [earlier decoded frames](../bench/results/vldb-pos-order-v1/).
It matches 108 cost records, including both placements and the independent
control for all prices. The zero-call bound certifies every one of 36
positive-call placements. The complete dynamic program confirms each.
For the original 24 priced controls the earlier overflow bound certified
21. This new equality does not imply that the local rule always solves
the problem. The [one-cut counterexample](pos-order-results.md)
survives. Its 927 ranks are all optional at q = 1,000 and c = 239,
and its zero-call bound still leaves a gap of one primary read.

The [small exhaustive test](../bench/vldb/packed_study/test_stream.py)
checks 36,864 instances with three ranks, all physical permutations,
mixed-key continuations, widths through half the 100-byte cap and
three price pairs. It enumerates every eligible subset to check the
two set inclusions and cost interval. It also preserves a counterexample
when the half-cap assumption is removed.

The [allocation probe](../bench/results/vldb-pos-stream-v1/capacity.txt)
touches all 4,896,750 slots, 17,208 unfinished row arrays, routing
maps and fixed scratch for the published WDBench geometry. The
1.100.0 debug test executable has SHA-256
`9698d102fff303463f51d9955bb8ee4e18ec8eb7dc31762e1c852b23b7868b05`.
Darwin reported 195,313,664 bytes peak RSS and zero block I/O.
The [earlier run](../bench/results/vldb-pos-stream-v1/preliminary.txt)
before adding the sixth price reported 195,444,736 bytes. This
allocation stress test does not load WDBench triples. The six small
audits and the allocation probe create no spill files. These findings
do not bound the RSS or scratch of the rest of a store build. The
[local failures](../bench/results/vldb-pos-stream-v1/failures.txt)
record a disk-guard interruption and a mistaken summary field lookup.

```sh
python3 -B bench/vldb/packed_study/stream_controls.py bench/results/vldb-pos-stream-v1
python3 -B -m unittest discover -s bench/vldb/packed_study
cargo +1.100.0 test --locked -p triplelight-storage --lib capacity_probe -- --ignored --nocapture
```

For an isolated memory measurement invoke the built test executable
directly with the exact test name under the platform time utility.
Measuring the Cargo process also includes compilation.
