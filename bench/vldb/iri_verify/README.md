# Verify large IRI answers outside query timing

The optional Rust helper recognizes a small, exact subset of SPARQL Results
JSON. It computes the same typed row count and SHA-256 as
[run_queries.canonical](../run_queries.py) and enforces the structural
checks of [verify_select](../verify_select.md). It examines the entire
answer, independent of the query text and the expected result.

## Data flow

Existing paths

```mermaid
flowchart LR
  input[Complete answer] --> memory[JSON tree and list of typed rows]
  input --> generic[Bounded Python parser and sort]
  memory --> digest[Typed digest]
  generic --> digest
```

With `fast_select`

```mermaid
flowchart LR
  input[Immutable bytes or file] --> parser[Compact JSON checker]
  parser -->|ordered| hash[Incremental SHA-256]
  parser -->|bag| sort[Bounded exact sort and merge]
  sort --> hash
  parser -->|outside grammar| replay[Replay original from byte zero]
  replay --> generic[Strict Python verifier]
  generic --> check[Check complete receipt]
  hash --> check
  check --> result[Typed and wire digests]
```

## Run

Use Python 3.10+ and a current Rust toolchain. This standalone crate has
its own lockfile and adds no dependencies to TripleLight. From the repo root

```bash
set -eu
v=bench/vldb/iri_verify
work=$(mktemp -d)
cargo build --release --locked --manifest-path "$v/Cargo.toml" --target-dir "$work/build"
export IRI_VERIFY="$work/build/release/iri-verify"
cargo test --release --locked --manifest-path "$v/Cargo.toml" --target-dir "$work/build"
python3 bench/vldb/test_fast_select.py -v
python3 bench/vldb/test_verify_select.py -v
```

Call the Python interface from a benchmark in `bench/vldb` after the
response ends and the timer stops. Check transport success and framing
separately. Prefer a private immutable file for large captures. Passing
`bytes` retains the entire body in the driver.

```python
import os
from pathlib import Path
import fast_select

answer = fast_select.verify(
    Path("answer.json"), ordered=False, binary=Path(os.environ["IRI_VERIFY"]),
    max_rows=16_000_000, max_bytes=4 << 30, scratch_bytes=2 << 30,
)
```

The result includes `typed` as `[rows, sha256]`, `ordered`, `bytes`,
`wire_sha256`, `spill_bytes_peak` and `backend` (`iri-verify-v1` or
`verify_select`). Compare the length and wire digest to the capture receipt
and the typed pair to an independent answer on the same graph. For just the
typed pair, use `fast_select.canonical(source, ordered, binary=path)`.
The Boolean order flag comes from the comparison protocol. Set it to true
only if row order is significant and deterministic.

The example uses the defaults for this wrapper. Limits are positive
integers below 2⁶³. Invalid arguments raise `ValueError`. A malformed,
unsupported or over-budget answer raises `verify_select.Rejected`.
A failed executable, inconsistent receipt or I/O failure raises `OSError`.
No partial result is returned. Always use the Python interface, which
controls cleanup, checks the helper receipt and implements strict replay.

## Why the digests match

* The native path requires the exact compact `head.vars` then
  `results.bindings` structure, with optional `"version":"1.2"` after
  the variables. It requires 1–16 distinct nonempty names. Every binding
  must contain each name exactly once in projection order. Each term
  has exactly `{"type":"uri","value":"…"}` in that order. Names and
  values must be plain printable ASCII without escapes. The parser checks
  separators, closing delimiters, record bounds and EOF.
* Printable unescaped strings have the same bytes as canonical Python
  JSON strings. The helper sorts variable names, hashes the JSON projection
  with its spaces, and emits compact cell arrays in sorted column order,
  each preceded by a newline. Ordered answers feed these bytes directly
  into SHA-256.
* For bags, the helper sorts full canonical rows including punctuation.
  For example, `urn:a!` precedes `urn:a` because `!` sorts before the
  closing quote. It proves a common byte prefix across a batch, stores
  it once per run and caches the next eight bytes as a big-endian sort
  key. Ties compare the complete suffix. Adjacent equal rows can share
  storage, and every copy contributes separately to the hash.
* Other forms, including sparse bindings, literals, escapes and Unicode,
  cause a full replay through the strict generic verifier, even after
  earlier complete batches. Its [term and validation limits](../verify_select.md)
  apply, including rejection of blank nodes and quoted triples. Neither
  path validates the lexical grammar of IRIs.

## Resources

The native parser uses a 256 KiB input window and caps the compact header
and each binding at 128 KiB. The unordered path batches at most 32 MiB of
row data and 524,288 sort entries (12 MiB on the measured system). When
needed, a heap merges up to 128 gzip runs with one open reader per run.
The merge checks record lengths, gzip integrity and total multiplicity.
Provide enough file descriptors. Each compressed byte is charged before
writing. If the run count or scratch cap would be exceeded, the wrapper
cleans up and retries the generic algorithm with the same limits. Its
different packing may fit. The spill peak in the receipt describes the
successful backend only.

Choose a private disk-backed `TMPDIR` with room for the raw capture and
scratch. Filesystem metadata, block rounding, process memory and page
cache are separate. Forced termination can leave temporary files
containing answer data.

## Synthetic checks

[Raw measurements](../../results/iri-verify/synthetic.jsonl) contain one
observation per configuration on a shared Darwin arm64 machine with
Python 3.14.5 and Rust 1.100.0. These data measure verifier cost only.
The generator encodes fixed-width numeric suffixes. It computes the
expected typed digest independently in known numeric order for bags and
in emitted order for ordered answers. Mixed inputs visit `65537 i mod n`
with coprime `n`. The other inputs reverse the order or repeat each rank
up to 500 times. Every run checks the typed digest. Both bounded paths
also check the byte count and wire SHA-256.

| Mixed bag | Rows | CPU s | Driver peak MiB | Helper peak MiB | Spill bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Python in memory | 100,000 | 0.4661 | 116.31 | — | — |
| Python bounded | 795,970 | 15.6214 | 37.42 | — | 3,657,270 |
| Rust from file | 795,970 | 0.3850 | 29.25 | 42.77 | 2,042,312 |
| Rust from bytes | 795,970 | 0.4253 | 106.00 | 42.80 | 2,042,312 |
| Rust from file | 8,000,000 | 4.7519 | 29.02 | 44.78 | 25,663,282 |

Each command uses a fresh process. The clock excludes input generation
and loading resident bytes. CPU includes driver and child user and system
time, including subprocess startup. Peaks are separate lifetime
`ru_maxrss` observations including setup and resident input. They need
not occur simultaneously. Wall times vary with other work on the host.
The largest generated file occupies 808,000,048 bytes.

```bash
profile_iri_verifier() {
    nice -n 18 python3 "$v/measure.py" "$@"
}
profile_iri_verifier canonical --rows 100000
profile_iri_verifier bounded --rows 100000
profile_iri_verifier rust --binary "$IRI_VERIFY" --rows 100000
profile_iri_verifier rust --binary "$IRI_VERIFY" --rows 100000 --as-bytes
profile_iri_verifier bounded --rows 795970
profile_iri_verifier rust --binary "$IRI_VERIFY" --rows 795970
profile_iri_verifier rust --binary "$IRI_VERIFY" --rows 795970 --as-bytes
profile_iri_verifier rust --binary "$IRI_VERIFY" --rows 795970 --ordered
profile_iri_verifier rust --binary "$IRI_VERIFY" --rows 795970 --layout descending
profile_iri_verifier rust --binary "$IRI_VERIFY" --rows 795970 --layout repeated
profile_iri_verifier rust --binary "$IRI_VERIFY" --rows 8000000
```
