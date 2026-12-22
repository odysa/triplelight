# Keeping the term in SELECT expressions and BIND

On two triples with the same subject and predicate, the original engine
returned the integer spelling `"1"` twice when projecting `(?x AS ?v)`.
The distinct spelling `"01"` disappeared. This changed DISTINCT, grouping,
sameTerm filters and joins. An expression error can also leave a variable
unbound, so matching the number of rows alone cannot verify a projection.

```nt
<urn:s> <urn:p> "01"^^<http://www.w3.org/2001/XMLSchema#integer> .
<urn:s> <urn:p> "1"^^<http://www.w3.org/2001/XMLSchema#integer> .
```

```sparql
SELECT (?x AS ?v) WHERE { <urn:s> <urn:p> ?x }
```

[SPARQL 1.1 Extend](https://www.w3.org/TR/sparql11-query/#defn_extend)
uses the expression's result term. For a variable that is its binding.
A literal denotes itself. [RDF 1.1 literal identity](https://www.w3.org/TR/rdf11-concepts/#section-Graph-Literal)
depends on lexical form, datatype IRI and any language tag. The two
terms above are numerically equal, yet [sameTerm](https://www.w3.org/TR/sparql11-query/#func-sameTerm)
distinguishes them. A projection can therefore lose information if an
optimizer parses a number and serializes a new literal.

```mermaid
flowchart LR
 subgraph Before
   A["Variable, literal or arithmetic"] --> B["Numeric expression"]
   B --> C["Intern number"]
   C --> D["Check target"]
 end
 subgraph After
   E["Variable"] --> F["Copy source ID"]
   G["Constant"] --> H["Intern original RDF term once"]
   I["Computed expression"] --> J["Numeric operations or scalar fallback"]
   K["Named blank scope"] --> L["Evaluate per solution"]
   F --> M["Check shared target by ID"]
   H --> M
   J --> M
   L --> M
 end
```

The diagram shows successful numeric inputs on the old shortcut.
The scalar path always handled other terms. The fix puts extension
decisions in the existing expression module. Bare variables reuse IDs,
including scratch IDs. Nonempty inputs intern a constant once. Derived
numbers still use the arithmetic and float-cast cache. For all extension
paths a computed binding must agree with any incoming target ID.
Unbound variables and expression errors leave the mapping alone.
Regular extensions now check interruption every 4,096 rows like the
scoped path. Extension trace timing includes expression compilation.
These choices do not establish an elapsed-time improvement.

## Measurements

A pair of ARM64 debug builds compares
`2176211f385d6502e418da059dff46ef29a305c8` with
`a3403f6b4903e1339634ddc3fd6027254005ea1d`.
The 51 discovery cases follow an earlier independent synthetic alias
failure. Each engine then repeated these cases with eight extra controls.
The first answer digests all reproduced, including every mismatch.
The 59 include the 51. Inputs are tiny and intentionally adversarial.
The fractions below describe these controls only.

| Worker | First 51 correct | Expanded 59 correct | Expanded mismatches |
| --- | ---: | ---: | ---: |
| Original, each of HTTP, embedded IDs, owned Rust | 21 | 28 | 31 |
| Corrected, each of the same three | 51 | 59 | 0 |
| ARQ 4.3.2 in memory | 51 | 57 | 2 |
| ARQ 4.3.2 over HDT | 51 | 59 | 0 |

Arithmetic, casts, duplicate rows, expression errors, named blank
nodes, conditionals, an ill-typed integer and unbound
results are retained. The original native errors include 18 derived
datatype or spelling changes in three projections per numeric literal.
The final eight include a previously missed constant compatibility case.
Joining the typed literal `"01"` against a preexisting `"1"` as the same
variable should yield no rows. The old native run returned one.

With direct `FILTER(sameTerm(?x, 1))` on the two triples, the pinned
ARQ memory configuration returned two `"1"` terms. Replacing the
filter constant with the typed `"01"` returned two `"01"` terms.
Each expected exactly one matching term. Inserting `BIND(?x AS ?v)`
and testing `?v` instead agreed with the hand-derived results in ARQ.
The HDT backend agreed in all four cases. No general claim about
other ARQ releases, data models or WDBench follows from this pair.

The read-only query workers used 128 MiB memory and an 8 MiB cache,
5 seconds plus a 3-second grace period, 100,000 rows and an 8 MiB
response cap. Native builds used a single Rayon worker and the disk
builder's 256 MiB setting. Java used one active processor, serial GC,
768 MiB heap and a five-second query timeout. No query timed out and
none was refused. The independent Java comparison first failed to
create its output because a compiler log used the same name. No
reference query started on that attempt. The complete retry used
separate filenames and a fresh directory. Two local Rust checks initially
lacked sparse-checkout test fixtures. Both were repeated with the required
tracked files. On the original source with new tests, four of five focused
tests failed, including target compatibility. Arithmetic passed. The first structure gate flagged a sixteenth child of
`tests/query`. We grouped the existing arithmetic and scoped blank-node
checks with the new lexical tests under `tests/query/exec/term_extensions.rs`
and added differential leaf checks against the scalar path. This test-only
follow-up preserves the executable sources of `a3403f6b`.

## Replay

The compressed [receipt](../../../bench/results/extend-identity/panel.json.gz)
has SHA-256 `fe11906410a466b88081454be733afa575d74e3ec4a0a626eb95f919a50a5f8d`.
It retains the first 51 typed outcomes and every nonmatching body, then
all 59 response bodies per arm. The offline check reconstructs each typed,
unordered bag including duplicates and unbound columns, checks headers,
and compares the two assignments. It cannot verify that a labeled worker
really executed. The live capture below checks local binaries and pinned
Java dependencies independently.

```sh
python3 -B -m docs.vldb.cardinality.term_check
python3 -B -m unittest docs.vldb.cardinality.test_term_check
cargo +1.100.0 test --locked --test query term_extensions
```

Build each revision in its own checkout with its own fresh target,
using `DEST` for a new worker directory. The `revision` file records
the source commit. Rebuilt hashes may vary with toolchain or checkout.

```sh
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
export CARGO_TARGET_DIR="$PWD/target"
mkdir "$DEST"
git rev-parse HEAD > "$DEST/revision"
cargo +1.100.0 build --locked --features server --bin triplelight
cargo +1.100.0 build --locked --manifest-path bench/vldb/wdbench/Cargo.toml \
  --features owned --bin wdbench-ids --bin wdbench-owned
for p in triplelight wdbench-ids wdbench-owned; do cp "target/debug/$p" "$DEST/"; done
(cd "$DEST" && shasum -a 256 revision triplelight wdbench-ids wdbench-owned > checksums)
```

Set `BEFORE` and `AFTER` to the two absolute directories, `TOOL`
to a directory containing the [32 pinned jars](../../../bench/results/wdbench-hdt-tail/registration.json)
in `lib/`, and `OUT` to an empty directory. From this driver checkout
run the two captures. `02` identifies the successful first ARQ retry.
The public receipt remains unchanged.

```sh
set -e
capture_terms() {
  role="$1"; initial="$2"; shift 2
  python3 -B -m docs.vldb.cardinality.term_packet "$OUT/first-$role" "$@" --initial \
    > "$OUT/trial-$role$initial.json"
  python3 -B -m docs.vldb.cardinality.term_packet "$OUT/repeat-$role" "$@" \
    > "$OUT/trial-$role-raw01.json"
}
capture_terms before 01 --native "$BEFORE"
capture_terms after 01 --native "$AFTER"
capture_terms arq 02 --tool "$TOOL"
python3 -B -m docs.vldb.cardinality.term_check --pack "$OUT" --archive "$OUT/panel.json.gz"
```
