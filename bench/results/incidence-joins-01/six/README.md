# Exact comparison of full physical-order scans

`compare.rs` takes one immutable source, one order and one or more
candidate streams. It depends only on the Rust standard library. It
uses no TLRECT reader, candidate code, digests, or samples.

```sh
RUSTUP_TOOLCHAIN=1.100.0 rustc --edition=2024 -O -Dwarnings compare.rs -o "$work/compare"
"$work/compare" "$source" POS "$work/a.POS.bin" "$work/b.POS.bin"
"$work/compare" "$source" POS "$work/a.POS.bin" - < "$work/b.POS.bin"
```

`SOURCE` must be a regular file of strictly increasing, unique SPO
records. Every record contains three little-endian unsigned 64-bit
IDs without a header. The accepted uppercase orders are SPO, SOP,
PSO, POS, OSP and OPS. Candidate fields follow the requested order.
For example POS emits (predicate, object, subject). Ordering is by
numeric tuples. A bytewise sort of little-endian records is incorrect.

For the comparator, one candidate may be `-` for **raw binary stdin**.
In the reviewed `rect550/src04` executable the scan command uses `-`
to discard records and prints diagnostics to stdout. It also requires
a new path for file output. Use completed regular scan files from that
executable, separately capturing stdout, stderr and exit status. Do not
pipe its diagnostic stream into the comparator or precreate the files.
This interpretation follows `Scan::drain` and `walk` in `scan.rs` and
`dump` in `main.rs`. The inspected source manifest SHA-256 is
`0163883d7b9221c34dcd9e4bf70f116d08f44f048f1882fd953dda3ae9eca559`.

## Linux procedure for two executables

1. Pin both binaries, the comparator binary and source manifest, the
   raw SPO file and the corresponding two image files. Keep them
   immutable. Use an isolated directory for each order and run one
   order at a time. Require successful exits from both producers and
   the comparator for every order.
2. Produce both full files with no prefix. For one order the commands
   have the following form. Record each return code even on failure.
   Ensure the output paths are fresh and distinct. A missing or
   incomplete result must remain a failure.

```sh
"$rect_a" scan "$image_a" "$order" "$dir/a.bin" >"$dir/a.log" 2>"$dir/a.err"
"$rect_b" scan "$image_b" "$order" "$dir/b.bin" >"$dir/b.log" 2>"$dir/b.err"
"$work/compare" "$source" "$order" "$dir/a.bin" "$dir/b.bin" >"$dir/check.tsv" 2>"$dir/check.err"
```

3. Retain the input identity, producer codes, comparison logs, scan
   sizes and hashes per order. Keep failures for diagnosis. A pair of
   successful disposable scan files can be retired before the next
   order once that evidence is sealed. Repeat for all six orders and
   require twelve successful scan comparisons. Keep this correctness
   work outside performance runs.

A `reference` line reports the requested order, record and byte counts
and first and last physical tuples. An empty reference uses `-` for
both endpoints. Each candidate has a zero-based argument index, a
quoted path and either `ok` or `failed`. At its first mismatch the
candidate fails, while remaining candidates are still checked. Row
offsets start at zero. Exit 0 means every candidate passed. Exit 1
means at least one candidate failed, including failure to open it.
Exit 2 indicates an invalid invocation, invalid source or reference
error. A failed source prevents any successful certification.

## Why the comparison is exact

The source is checked for whole records, strict SPO increase including
block boundaries and exact EOF. For each record the comparator permutes
the three IDs using its own literal field map. Permuting coordinates is
a bijection on the source set. Sorting those projected tuples numerically
gives its unique strictly increasing enumeration. SPO can bypass sorting
because the source is already checked in that order. The checker also
requires the resulting reference to increase strictly, including across
blocks. Equality of every candidate tuple to its corresponding reference
therefore proves both order and content, including both endpoints.
Distinct fixed-width little-endian encodings cannot decode to the same
tuple. Premature EOF, a partial final row, or even one trailing byte fails.

## Resource model and tests

Both candidate streams are checked in 16,384-row blocks using the same
buffer. SPO also reads the reference in bounded blocks. The other orders
allocate a **single in-memory reference** of 24 × N bytes, sorted in
place once per order and shared across all candidates. The comparator
creates no temporary sort files. At N = 100,000,000 records that vector
is 2.4 GB, in addition to I/O buffers, allocator overhead and process
memory. The two complete candidate files need 4.8 GB of scratch space
per order. The comparator reads 7.2 GB of logical input per successful
order at that size. These estimates follow from the file format.

Run `PYTHON=python3.12 sh verify.sh` to compile and test with installed
rustc 1.100.0, edition 2024. The test driver uses Python's standard
library. It independently permutes named fields and checks 108 CLI
invocations, including all orders, extreme IDs, mixed file and stdin
inputs, wrong tuples with unchanged endpoints and order, partial and
extra records, empty results, independent sibling failures and the
16,384-record block boundary. Only small local fixtures were exercised.
The Linux workload, actual engine output and optimized binary are outside
this packet's local tests.
