# Historical incidence readers and numeric scan comparator

This kit recovers the exact standalone Rust sources behind four
incidence experiments. Each historical tree has its original
`SHA256SUMS` file. The separate numeric comparator uses only the Rust
standard library and the raw SPO input.

| Restored root | Files before the manifest | Purpose |
|---|---:|---|
| `src04` | 15 | Earlier pair experiment and Linux layout builds |
| `src10` | 19 | Aligned dual-stars construction and Linux scans |
| `src12` | 19 | Published reference with additional reader checks |
| `src13` | 23 | Alternative construction methods and direct ordered scans |
| `compare` | 4 | Independent six-order comparator with its tests and instructions |

## Restore and verify

Run in `bench/results/incidence-history-01`. Set `WORK` to an existing
writable directory outside this kit and the published base. The
destination `$WORK/history` must be new. Use Python 3.12 or 3.14 and the
standard Linux or macOS `patch` utility.

```sh
set -eu
PYTHON=python3.12 sh verify.sh
python3.12 -IBS -Werror restore.py "$WORK/history"
python3.12 -IBS -Werror restore.py "$WORK/history" --check
```

The default base is [incidence-joins-01](../incidence-joins-01/README.md).
If the two packets live in different places, pass `--base DIR` to
`restore.py` and `verify.sh`. The directory must contain the original
`src` and `six` folders. The read-only `--check` operation works directly
on a restored tree. Put compiled programs and experiment outputs elsewhere.

`restore.py` validates the complete base source and comparator inventories
before creating output. Each reconstruction starts independently from
version 12. The target inventory selects which base files to copy.
The three zero-context patches then restore changed and added files.
The script verifies every resulting digest with zero patch fuzz.
Do not apply a delta to the published tree. A failed attempt leaves
its output available for inspection.

[receipts.json](receipts.json) pins each patch, the [sorted source
receipts](manifests/) and each original source manifest. Version 13
originally listed the root Rust files before the nested scan modules.
Its historical manifest consequently has a different hash from its
lexicographically sorted receipt. Both are verified. The other four
receipts match their original byte order. Reference executable hashes
identify particular historical builds. New binaries can vary by host,
toolchain and build paths.

## Independent comparison

With Rust 1.100.0 installed, the small comparator can be built separately.
The optional verification flags check Rust formatting and run the
comparator's original 108 invocations, including 16,384-row boundaries.

```sh
export RUSTUP_TOOLCHAIN=1.100.0
rustc --edition=2024 -Ccodegen-units=1 -Dwarnings \
  "$WORK/history/compare/compare.rs" -o "$WORK/compare"
PYTHON=python3.14 sh verify.sh --rustfmt --compare "$WORK/compare"
```

To check compatibility with existing executables, pass their paths
instead of compiling new readers. The following commands give a complete
small-data example. The compilation flags here are for correctness checks.

```sh
for rev in 04 10 12 13
do
  rustc --edition=2024 -Ccodegen-units=1 -Dwarnings \
    "$WORK/history/src$rev/main.rs" -o "$WORK/rect$rev"
done
python3.14 -IBS -Werror smoke.py "$WORK/scans" "$WORK/compare" \
  "$WORK/rect04" "$WORK/rect10" "$WORK/rect12" --direct "$WORK/rect13"
```

[smoke.json](smoke.json) records a local verification using the four
archived Apple silicon readers in that order and a newly built
comparator. Each reader scanned a 416-row generated graph in six orders.
Version 13 also ran direct, radix and winner scans. The script checks
that these three used the aligned path and that winner continuation
actually avoided queue operations. All 42 streams matched both the
Rust comparator and a Python numeric sort. One deliberately corrupted
stream was rejected while the adjacent valid stream still passed.
This fixture checks correctness and supplies no latency estimates.

For larger files the comparator accepts a strictly increasing raw SPO
source followed by an order and one or more complete candidate streams.

```sh
"$WORK/compare" "$RAW" POS "$CANDIDATE_A" "$CANDIDATE_B"
```

Records contain three little-endian unsigned 64-bit integers. A POS
candidate stores predicate, object, subject. Sort by the numeric values.
The comparator processes SPO in chunks. Other orders require about
24 bytes per source row for the sorted reference, plus buffer and
allocator overhead. The comparator accepts one raw stream on standard
input when a candidate is `-`. The incidence scan command uses `-`
to discard its output and writes diagnostics to standard output. Use
new regular file paths to capture its candidate streams.

The V5 control sources, including the Linux ordered dump command, are
provided separately in [incidence-native-01](../incidence-native-01/README.md).
Large inputs, compiled readers and scheduling scripts are outside this
source packet.
