# Reconstruct the WDBench incidence inputs

The Linux and Mac experiments used **different numeric relations**. Choose the row
that matches the study. Every file is headerless. Each record has three
little-endian unsigned 64-bit fields, strictly increasing in numeric tuple
order. There is no dense renumbering step.

| Panel | How rows were chosen | Rows | Bytes |
|---|---|---:|---:|
| `linux100` | Systematic sample of sorted native SPO | 100,000,000 | 2,400,000,000 |
| `s155` | All direct P106 triples, used twice by the query | 8,531,447 | 204,754,728 |
| `s158` | All direct P106 and P279 triples | 11,659,405 | 279,825,720 |

[The pins](pins.json) record the input and output SHA-256 values from earlier
runs, including six Linux physical orders. The new code has been tested on
tiny generated inputs only. It contains no benchmark rows or binaries.
The 24 bytes per record describe an interchange format. Neither a database
size nor an end-to-end query result can be inferred from them.

## Check the kit without any data

Run from the repository root with CPython 3.12 or newer. Use an absolute
path for each environment variable that names a local file or directory.

```sh
KIT="$PWD/bench/results/incidence-raw-kit-01"
sh "$KIT/verify.sh"
```

The script verifies the packaged files and tests the sampling rule against
all positive sample sizes through 18 rows, all six physical orders, repeated
roles, namespace collisions, malformed inputs and refusal to overwrite.
With local JDK 21 and the eight JARs listed in [pins.json](pins.json),
add `--jdk "$JDK" --lib "$LIB"` for a six-triple HDT round trip. The Java
check compares both extracted tables with hand-derived integer pairs.
The default run uses Python alone.

## Source and variant

Start from the 13,455,782,866-byte `wdbench.hdt` in
[Zenodo 13741626](https://doi.org/10.5281/zenodo.13741626).
The common graph label is **derived-55-v1**, with 1,253,567,798 triples.
The [ledger](../../vldb/wdbench/variant.json) changes one language tag
and 54 invalid IRIs while retaining their dictionary positions. This
distinction matters for lexical queries. The table path below preserves
positions and never emits lexical terms.

For the Linux recipe use a clean local TripleLight checkout `SRC` at
`e7110ab72614d89283e0318f4a3519232be670b6`. It contains the importer, the
feed program and the frozen [stream digests](../../vldb/unified/population/population.py).
The [earlier scale study](../unified-scale-01/README.md) used the feed
at `a44025e88490064349b08208b640163865b54dde`. The replay below checks
byte identity, without claiming the original build or timing conditions.
Set `HDT` to the immutable graph and `WORK` to a **new** private directory.
Keep any failed output and logs separate. Accept only successful exits
and matching pins. Use fresh names on retries.

```bash
set -euo pipefail
umask 077
mkdir "$WORK"
test "$(git -C "$SRC" rev-parse HEAD)" = e7110ab72614d89283e0318f4a3519232be670b6
python3 -IBS -Werror "$KIT/raw.py" source "$HDT" "$SRC"
```

## Linux sample from native IDs

The [importer](../../vldb/hdt/README.md) applies the explicit variant and
builds a dictionary over the entire graph. The sample keeps the original
tagged TripleLight IDs in **all three** columns, including sparse ordinals.
Read the physical SPO sequence of this full store. For one-based source
rank `i`, retain a row exactly when

```text
floor((i * k + floor(n/2)) / n)
```

increases from rank `i-1`, with `n = 1253567798` and `k = 100000000`.
The cumulative count starts at zero, ends at k, and changes by at most
one per row. Subsampling after a different sort gives different triples.
This sample can split stars and break paths. It is neither a uniform
random draw nor a full WDBench workload.

Use a 64-bit Linux host with Rust 1.100.0, the locked dependencies already
cached and enough space for the full store, scratch and builds. The
[build protocol](../../vldb/hdt/README.md) covers the full HDT reader.
This procedure runs a real graph import and verification. Skip those steps
when starting from the same verified store. Unset experimental engine
options before running.

```bash
export CARGO_TARGET_DIR="$WORK/target" RAYON_NUM_THREADS=4
(
  cd "$SRC"
  cargo +1.100.0 build --offline --release --locked --manifest-path bench/vldb/hdt/Cargo.toml
  cargo +1.100.0 build --offline --release --locked --features server --bin triplelight
  cargo +1.100.0 build --offline --release --locked \
    --manifest-path bench/vldb/unified/production/Cargo.toml --bin production-feed
)
BIN="$CARGO_TARGET_DIR/release"
STORE="$WORK/store"
"$BIN/triplelight-import-hdt" "$HDT" "$STORE" 1 1253567798 --wdbench-13741626 \
  > "$WORK/import.log" 2>&1
mkdir "$WORK/scratch"
"$BIN/triplelight" verify "$STORE" --scratch="$WORK/scratch" --cache-mb=128 \
  > "$WORK/verify.log" 2>&1
"$BIN/production-feed" spo "$STORE" 100000000 "$WORK/sample100.spo" \
  > /dev/null 2> "$WORK/feed.json"
python3 -IBS -Werror "$KIT/raw.py" check linux100 "$WORK/sample100.spo" --feed "$WORK/feed.json"
```

The feed emits the entire 30,085,627,152-byte native stream on stdout.
Discarding it avoids a second large file. The feed receipt must match
the full stream and sample digests. A separate pass checks every raw
tuple and the sample digest. Without `--feed`, `check` validates the file
alone. The sample SHA-256 is
`722baf6b505e0d254ddd8a7bb37527e0cc46cc83adea6928734679b9511b381c`.

To check the rank selection independently, pipe another **unsampled**
SPO feed to the Python implementation. It checks the full stream digest
and selects source position `ceil((j*n - floor(n/2))/k)` for sample rank
`j` from 1 through k. It uses bounded chunks and a fresh 2.4 GB output.

```bash
set -o pipefail
"$BIN/production-feed" spo "$STORE" 2> "$WORK/full-feed.json" | \
  python3 -IBS -Werror "$KIT/raw.py" sample "$WORK/independent.spo"
cmp "$WORK/sample100.spo" "$WORK/independent.spo"
```

For an engine scan of the **same sample**, specify the physical field
order, for example `raw.py check linux100 "$SCAN" --order OPS` for
`(object,predicate,subject)`. The other choices are SPO, SOP, PSO, POS
and OSP. The order pins describe streams. Two historical native SOP and
OPS scans initially failed a stderr gate despite matching bytes.
Later independent tuple comparisons succeeded. A digest match alone
does not repair a failed run or validate its timing.

## Mac panels from HDT role IDs

The query references are rows 155 and 158 of
[WDBench multiple_bgps.txt](https://github.com/MillenniumDB/WDBench/tree/6767ee2612ad0cde510c3e2791f4ad7acf7794ab/Queries).
The query hashes cover UTF-8 `SELECT * WHERE { ` followed by the text
after the first comma, then ` }` without a trailing newline. Both
queries join incoming edges at the object. P106 occurs twice in 155.
The raw file stores each physical triple once. The two query roles
remain distinct, including diagonal bindings.

* Subjects keep their one-based HDT ID. Let S = 92,498,623 subjects,
  H = 33,580,954 shared terms and O = 305,877,616 objects.
* Object ID o maps to o if o ≤ H, otherwise S + o. Only the ranges
  [1, H] and (S + H, S + O] are legal object codes. Equal nonshared
  input numbers from the two HDT roles therefore remain different.
* Predicate IDs in the exported rows are direct Wikidata property
  numbers 106 and 279. They occupy a separate namespace. Their numeric
  values must never be compared to endpoint IDs or native IDs.

The historical Mac inputs came from complete, already mapped SO tables.
Each table is strictly sorted on the integer `(subject << 32) | mapped_object`,
stored as one little-endian u64. [Independent projection records](../wdbench-hdt-tail/projection.json)
pin both arrays. If the verified files `P106.so` and `P279.so` are already
available, set `TABLES` to their directory and skip the Java step.

Otherwise supply JDK 21 and local JARs for hdt-java 3.0.10 with the exact
names and hashes in [pins.json](pins.json). The extractor checks the
HDT and ledger, maps the original HDT without an auxiliary index, scans
all triples once and verifies each table. It requires 93,275,240 bytes
of SO files plus classes and scratch. The 1 GiB Java heap cap excludes
native allocations and mapped pages. The scripts fetch no dependencies.

```bash
TABLES="$WORK/tables"
python3 -IBS -Werror "$KIT/relations.py" "$TABLES" --jdk "$JDK" --lib "$LIB" \
  --hdt "$HDT" --variant "$SRC/bench/vldb/wdbench/variant.json"
```

A numeric merge of the distinct tables produces each SPO file. The
checker recovers the SO commitments from the output in a second pass.

```bash
for panel in s155 s158
do
  mkdir "$WORK/$panel"
  python3 -IBS -Werror "$KIT/raw.py" panel "$panel" "$TABLES" "$WORK/$panel/rows.bin"
  python3 -IBS -Werror "$KIT/raw.py" check "$panel" "$WORK/$panel/rows.bin"
done
```

These checks establish input identity under the recorded hashes. They
do not validate a query result, a layout, or any engine's performance.
Hashing, checks and file comparisons can warm caches. Keep them outside
controlled measurement windows.
