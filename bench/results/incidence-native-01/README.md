# Reproducing the V5 controls for incidence joins

These controls use TripleLight's physical V5 readers over an already
numbered RDF graph. They isolate storage order, ingestion of numeric IDs
and two-edge joins. They exclude RDF parsing, dictionary construction,
updates, HTTP and SPARQL planning.

| Arm | Stored orders | Remaining orders |
|---|---|---|
| A | SPO, PSO, POS, OSP | SOP and OPS are derived |
| B | SPO, SOP, PSO, POS, OSP, OPS | All six are physical |

Each input is a strictly increasing sequence of distinct SPO triples,
three little-endian unsigned 64-bit words per row. Predicate and term IDs
must be unchanged. [pins.json](pins.json) fixes input byte counts, SHA-256,
factor certificates, cardinalities and every requested page for both cases.
The large source graphs and V5 images are external inputs.

| Case | Input triples | Incoming predicates | Matched centers | Bindings |
|---|---:|---|---:|---:|
| 155 | 8,531,447 | 106, 106 | 16,096 | 3,798,059,560,441 |
| 158 | 11,659,405 | 106, 279 | 4,500 | 368,869,491 |

Both join patterns share an object. Case 155 uses the same role twice.
Diagonal bindings count and the two leaf positions are ordered.

## Recover the exact sources

Use a separate TripleLight source tree at commit
`a04a73be0149d8581f341f524cc8740c47ddb5f5`. The source may be a plain
export. No Git metadata is needed. Run the following in
`bench/results/incidence-native-01` with `SOURCE` set to that tree and
`WORK` set to an existing writable directory outside both trees. All
destinations below must be new. Use Python 3.12 or 3.14 and a standard
POSIX `patch` command on Linux or macOS.

```sh
set -eu
shasum -a 256 -c SHA256SUMS
python3 -IBS -Werror prepare.py "$SOURCE" "$WORK/recovered"
python3 -IBS -Werror test_kit.py --repository "$SOURCE" -v
python3 -IBS -Werror test_panel.py -v
```

Linux users can also use `sha256sum -c SHA256SUMS`. The default
preparation performs no compilation. It stages only the 577 inputs in
[source.sha256](source.sha256), including the locked production adapter,
the storage modules used through relative imports and the resource helper.
All writes target the fresh output. In a rank mirror, the relative
`crates` link points to the newly staged snapshot.

[history.json](history.json) records the file and consumer digests from
the observed builds, the exact job sequences by digest, and reference
binary hashes. The two unmodified consumers hash the concatenated hex
digests of `cycle.rs` then `pair.rs`. The two ordinal readers hash the
sorted, indented JSON file map including the exact adapter patch.
`prepare.py` restores the blank context marker in the stored diffs before
applying them with zero fuzz, checks each resulting source, and verifies
both aggregate definitions. Apply these deltas through the script.

| Output subdirectory | Source recovered | Reader |
|---|---|---|
| `base` | Paired control used for Mac and Linux builds | Unchanged production adapter |
| `scan` | Linux consumer with an additional ordered dump command | Unchanged production adapter |
| `rank` | Three page methods including clipped and coalesced reads | Relative ordinal slices |
| `adaptive` | Four page methods used in the Williams experiment | Ordinal slices and exact span grouping |

Within each subdirectory, `src` holds the consumer. The last two also
contain a `reader` mirror. They apply different adapter patches directly
to the original benchmark source. No production crate changes are needed.

## Offline compilation

Use the recorded Rust 1.100.0 toolchain, a native linker, a C build
toolchain, and a Cargo cache populated for the adapter's lockfile.
The build checks the Rust compiler commit and Cargo version. A rustup
installation can select an already installed toolchain as shown below.

```sh
export RUSTUP_TOOLCHAIN=1.100.0
python3 -IBS -Werror prepare.py "$SOURCE" "$WORK/readers" --build
R="$WORK/readers"
```

Cargo builds the unmodified library once with `--release --offline
--locked --lib` and one job. The linker follows Cargo JSON records,
including crate-specific output directories. It rejects an unfinished or
ambiguous build. The two patched adapters use the same dependency
artifacts. Each consumer uses Rust 2024, optimization level 3, one code
generation unit and warnings as errors. All four test binaries run
serially under ordinary and packed-requested settings. The driver writes
command lines, diagnostics, library hashes and `built.json` records.

This recovers source identity. A relocated path, a host architecture or
the neutral crate metadata label used for the patched adapters can
change binary hashes. The drivers record and recheck the newly built
binaries. Keep those local receipts with the runs. Do not copy or edit
a measured binary hash to authorize a different binary.

## Small end-to-end check

The following uses a generated 85-row graph, the two V5 controls, six
order verification, an exact independent nested-loop oracle and the
four page methods. Process the commands serially on one boot.

```sh
python3 -IBS -Werror panel.py plan "$WORK/toy" --build "$R/base" --toy --orders
python3 -IBS -Werror panel.py run "$WORK/toy"
python3 -IBS -Werror panel.py report "$WORK/toy"
python3 -IBS -Werror rank_panel.py "$WORK/toy-pages" --build "$R/adaptive" \
  --prior "$WORK/toy" --case toy --design williams
```

The runner also accepts `--fixture hub` and `--fixture needles` in place
of `--prior` and `--case` for deep products and many singleton centers.

## Reproduce the measured designs

Set `SPO155` and `SPO158` to the two raw input files. Set `RECT` to
the compatible baseline incidence executable. Its path and digest enter
the plan. The caller must establish its source revision separately.
The archived five-arm design used the two V5 controls plus dual-stars
plain, dual-stars auto and forward auto. It ran five Latin rotations
per case, 50 builds in total.

```sh
python3 -IBS -Werror panel.py plan "$WORK/baseline" --build "$R/base" \
  --source-155 "$SPO155" --source-158 "$SPO158" --rect "$RECT" --design latin
python3 -IBS -Werror panel.py run "$WORK/baseline"
python3 -IBS -Werror panel.py report "$WORK/baseline"
python3 -IBS -Werror rank_panel.py "$WORK/pages" --build "$R/adaptive" \
  --prior "$WORK/baseline" --design williams
```

Omitting `--rect` selects the two-arm control experiment, eight builds
with the Latin design. Use `--design single` for one build per case and
arm. `--orders` adds separate order validation to the baseline panel.
Those changes describe separate experiments.

The baseline driver warms the input through a complete digest before
each build and checks every source identity. The native builder includes
file sync in its total. Each query method receives a separate process.
For count and view it reports the first call and three repeats.
Identical stars share the one-role count path. The other cases can merge
groups sequentially, jump to matching centers or probe the opposite index
once per distinct center on the smaller input. A view retains a 24-byte
entry per nonempty product. The count paths need no such directory.

The Williams driver reads the first accepted image and certificate
receipt for each case and arm. Its input hashes must match the four
observed V5 images. To use exact copies directly, replace `--prior`
with `--images DIR`. Use filenames `155-A.image`, `155-B.image`,
`158-A.image` and `158-B.image`. This option always regenerates and
checks the certificates. The four methods run in the same adaptive binary.

- `pages` reads prefixes of each touched leaf list.
- `pages-rank` clips leaves by quotient and residue within each product.
- `pages-coalesced` unions intervals when both roles use the same list.
- `pages-adaptive` also groups three or more fully covered adjacent
  centers when their physical span equals the sum of required degrees.
  Intervening unmatched centers cause a fallback for that role.

Across four rounds, every method occupies every position once and each
directed within-round predecessor pair occurs once for each case and arm.
The 64 processes request 448 pages, forming 112 matched quartets. Each
process builds one complete view before serving seven 127-row pages.
Offsets include zero, one, 1,023, half the answer, 68 rows from the end,
the exact answer length and the largest unsigned 64-bit value. The final
two pages are empty.

## Direct control commands

For a single experiment use a fresh image and fresh output files.
The prefix arguments to the ordered scan follow the named permutation.
A dash checks strict output ordering without writing tuples. The
`verify` command separately checks every tuple against the source
and verifies the size and strict order of all six permutations.

```sh
"$R/base/cycle" A build "$SPO155" "$WORK/image"
"$R/base/cycle" A verify "$WORK/image" "$SPO155"
"$R/scan/cycle" A scan "$WORK/image" POS -
"$R/base/cycle" A pair "$WORK/image" in_star 106 106 scan 4
mkdir "$WORK/slice"
"$R/adaptive/cycle" A pair "$WORK/image" in_star 106 106 pages-adaptive \
  "$WORK/slice" 127 0 1 1023 1899029780220 3798059560373 3798059560441 18446744073709551615
```

The pair reader also accepts `out_star` and `path`. It limits each role
to at most 2³²−1 triples. Products use checked-width inputs and unsigned
64-bit totals. The page limit is 65,536 rows. The certificate consists
of four unsigned little-endian words per center, giving its ID, two
degrees and zero, followed by the two leaf lists. The page rows contain
left leaf, center and right leaf in that order. Numeric center order
is an explicit benchmark convention.

## Reading the evidence

The baseline report creates a new `extract-*` directory containing raw
calls, runs, pages, processes, paired contrasts and summaries. Inspect
`qa.json` before interpreting any summary. The Williams report retains
`processes.csv`, `pages.csv`, `matched.csv`, `qa.json` and per-process
logs. Only successful matched groups enter contrasts. Failed or partial
slots remain on disk. The baseline runner can continue pending work on
the same boot. It preserves failed slots and only removes proven
duplicates of retained successful outputs.

RSS is a child high-water mark. Temporary bytes are allocated scratch
blocks sampled at roughly 10 ms intervals, which can miss short peaks.
The internal block cache budget is 128 MiB. These runs warm inputs.
Page timings exclude opening, building the view and writing output.
Report the combined clocks to include the first two costs.
`batch_rows` measures exposed rows. It does not count physical block
decodes. Use `--trace` in a separate diagnostic run for cache deltas.

The portable Python entry points accept supplied paths and fresh build
receipts. The original scheduling, execution, validation and comparison
sections have independent byte digests. The tests compare both complete
real job sequences against their recorded hashes. The kit checks use
generated fixtures and mock subprocesses. Rebuilding the Rust controls
and rerunning the real experiments are separate operations.

[Verification](verification.json) records the two Python test suites,
source and patch replay, Rust formatting and a check of the archived
Cargo output layouts. The Cargo log check reconstructed names and
search directories with placeholder files. It did not link libraries.

The distributed copies of `receipt.py` and `extract.py` each omit one final blank line. Appending one LF to either file recovers the original byte stream. This change does not affect Python execution.
