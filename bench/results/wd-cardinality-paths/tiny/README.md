# Typed path diagnostics

The [original fixture](packet/graph.nt) has ten RDF triples, including two
language variants and one typed integer. Its [33 requests](packet/queries.json)
and [full expected bindings](packet/answers.json) are public.
The [manifest](packet/manifest.json) uses the existing unordered typed
JSON fingerprint, including column names, RDF term descriptors and duplicates.
No WDBench text or graph is required.

The independent Python enumerator materializes the tiny path relations and
joins compatible bindings, retaining duplicate mappings. It closes sets of
pairs to a fixed point under repetition. All seven scalar `COUNT(*)` controls
are separate from the 26 full bag questions. Three explicit `UNION` rewrites
test equivalence on overlapping alternatives. Two explicit `VALUES` joins
test the variable-only zero-length condition. The [formal rules and counting
proof](../../../../docs/vldb/cardinality/paths.md) identify the exact
scope of these tests.

## What a disagreement means

The paper must compare cell by cell. A disagreement on language semantics
does not alone imply a performance advantage. A refusal and an incomplete
response remain separate from a wrong accepted answer. This packet was
designed **after** examining the broader synthetic differential, so its
frequency of disagreements cannot estimate their prevalence in independent
workloads.

PyOxigraph 0.5.13 returns fewer bindings on five full-bag cases with
unquantified alternatives. The three explicit `UNION` controls return the
expected bags. Four additional differences concern explicit constants
absent from the active graph. The five accompanying scalar count differences
mirror the corresponding full bags. All ten triples were loaded exactly.
The [observed answers](oxigraph.json) retain the full bodies on disagreement.

| Scalar query | Explicit enumeration | PyOxigraph 0.5.13 |
|---|---:|---:|
| duplicate | 4 | 2 |
| overlap | 3 | 2 |
| nested | 6 | 4 |
| product | 9 | 6 |
| absent-star-start | 1 | 0 |

The original standalone packet serialized some unordered answer arrays
in hash-dependent order. The [preflight receipt](answer-order.json)
preserves every variant by its hash and the superseded manifest identifier.
The corrected generator sorts bindings before serializing the expected body.
All 33 per-query typed digests and every engine result were identical.
`test_volume.py` reconstructs each earlier evidence file and verifies its
SHA-256. No measured cell was removed.

## Independent W3C controls

The nine cases come from the
[W3C repository at the CI pin](https://github.com/w3c/rdf-tests/tree/56076c0efec4c353efcae2971be8f6005294ac64/sparql/sparql11/property-path).
The [suite index](https://w3c.github.io/rdf-tests/sparql/sparql11/property-path/index.html)
includes diamonds, cycles, constant endpoints and an empty graph. Use the
[pinned checksums](../w3c.SHA256SUMS) for exact replay. The manifest
explicitly marks pp11, pp12, pp16 and pp28a approved. It gives no approval
marker for `values_and_path` and the four `zero_or_*` constant tests.
Expected typed rows come from the published SRX files, honoring `ORDER BY`
on pp16. No upstream query, data or result files are vendored.

The first four exercise duplicate fixed witnesses, endpoint deduplication
inside repetition, a cycle with a literal node and an optional sequence.
The five remaining tests distinguish an absent term supplied via `VALUES`
from an explicit constant endpoint. The latter still contributes one
identity. The [SPARQL 1.1 path semantics](https://www.w3.org/TR/sparql11-query/#propertyPathPatterns)
and [algebra](https://www.w3.org/TR/sparql11-query/#sparqlAlgebra) also
require additive multiplicities across an ordinary path alternative.
The published diamond tests address sequence and repetition. They do not
directly test overlapping plain alternatives.

## Broader generated inputs

Each of 512 possible directed three-vertex graphs over the first predicate
is a disjoint component. A second predicate is a deterministic transform
of those edges. A third gives every node a self-loop. We enumerate 23
patterns per component and 13 connected free patterns over the combined
graph. The total is 11,789 queries on 6,144 triples. This covers all edge
masks of the first predicate only. The two additional 302-query suites
use a 21-triple graph including one blank node, language literals and
typed integers. The lexical graph has integer spellings `01` and `1`.
The companion changes the former to `2`.

Each graph response and every result must contain at most one distinct
blank identity before canonical renaming. This is specific to these
fixtures. General blank-node isomorphism is outside scope. The receipts
commit the ordered stream of query, expected fingerprint and observed
fingerprint and give every divergent record individually. Counts alone
cannot pass. The lexical source produced only 20 loaded triples under
PyOxigraph. Its 44 differences are retained as a separate ingestion
confound. The lossless companion has 16 differences and the mask panel has
907. On the latter these are all plain alternatives or alternatives of
sequences. Quantified alternatives remain separate controls.

The TripleLight revision was `6970eab1b94a4c56be38da709698a2d6f0930c3f`.
The [three-interface probe](native.json) verifies 33 of 33 typed answers on
each interface. The original [ID](../precursor/ids.json), [owned](../precursor/owned.json)
and [HTTP](../precursor/http.json) sweeps verified 12,393 of 12,393 each
plus all three full graphs. Each sweep
built its own temporary disk stores. Workers ran serially, one low-priority
local process with one Rayon worker, no experimental controls, 8 MiB cache
and 128 MiB query memory. These are local correctness results only.
The [additional W3C replay](w3c-native.json) uses the in-memory CLI.
The [PyOxigraph W3C replay](w3c-oxigraph.json) fails only the four empty
constant cases. Keep these non-equivalent cases visible in comparisons.

### Two-state extension

The [extended comparison](fixtures.json) adds 36 repeated-pair probes for
each of the 512 three-vertex masks and each of three anchors on the
canonical typed fixture. Eight connected free or diagonal probes complete
this panel. It has 18,548 requests over one disjoint 6,165-triple graph.
The two counters agree with every explicit size and ARQ-HDT matches every
typed result in the added panel. PyOxigraph loaded the full graph but
returned zero bindings on 16 additional tests where the explicit missing
endpoint contributes one zero-length match. The [peer receipt](oxigraph-full.json.gz)
includes all 16 disagreements. Its first three suites are unchanged
relative to the [original](../precursor/oxigraph-full.json.gz).

Replaying all four suites through [ID](ids.json), [owned](owned.json) and
[HTTP](http.json) gives 30,941 of 30,941 matching typed bags per interface,
plus four full graph checks each. Each published interface receipt covers
both the original and added suites. Prefixing the original total a second
time would double count the first three suites. The Java negative panel now
has eleven cases, including three deliberate nested-expression refusals.

## Replay the public cases

Use the repository root, CPython 3.14.5, `uv` 0.11.19, the pinned
[Java dependencies](../../wdbench-hdt-tail/registration.json) in
`$tool/lib` and isolated scratch `$out`. `$release` should contain
`triplelight` with the server feature and `wdbench-ids` and
`wdbench-owned` with the owned feature. Use the release profile and
locked manifests at the stated revision. Generate `revision` with the full
commit and a newline and `checksums` with `shasum -a 256 revision
triplelight wdbench-ids wdbench-owned`. The public receipts retain actual
local binary hashes. New builds can differ. Compare statuses and typed
fingerprints in that case.

```bash
set -euo pipefail
mkdir -p "$out/w3c"
export RAYON_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
module=docs.vldb.cardinality
evidence=bench/results/wd-cardinality-paths
pin=56076c0efec4c353efcae2971be8f6005294ac64
base=https://raw.githubusercontent.com/w3c/rdf-tests/$pin/sparql/sparql11/property-path
while read -r hash file; do
    curl -fsSL "$base/$file" -o "$out/w3c/$file"
done < "$evidence/w3c.SHA256SUMS"
python3 -B -m "$module.volume_packet" "$out/packet"
diff -r "$evidence/tiny/packet" "$out/packet"
python3 -B -m "$module.volume_probe" "$release" "$out/native" > "$out/native.json"
for mode in ids owned http; do
    python3 -B -m "$module.volume_native" "$release" "$out/$mode" --mode "$mode" > "$out/$mode.json"
done
python3 -B -m "$module.volume_w3c" "$out/w3c" native "$release/triplelight" > "$out/w3c-native.json"
python3 -B -m "$module.volume_arq" "$tool" "$out/arq" > "$out/arq.json"
python3 -B -m "$module.volume_w3c" "$out/w3c" arq "$tool" "$out/arq-w3c" > "$out/w3c-arq.json"
python3 -B -m "$module.volume_fixtures" "$tool" "$out/fixtures" > "$out/fixtures.json"
peer=(uv run --no-project --isolated --with pyoxigraph==0.5.13 python -B -m)
"${peer[@]}" "$module.volume_probe" > "$out/oxigraph.json"
"${peer[@]}" "$module.volume_w3c" "$out/w3c" oxigraph > "$out/w3c-oxigraph.json"
"${peer[@]}" "$module.volume_peer" > "$out/oxigraph-full.json"
gzip -dc "$evidence/tiny/oxigraph-full.json.gz" | cmp - "$out/oxigraph-full.json"
python3 -B -m unittest docs.vldb.cardinality.test_volume
```

## ARQ controls

Both [ARQ 4.3.2 on its own in-memory model and on the HDT adapter](arq.json)
return 28/33 matching typed answers. For the sequence of two stars ending
at a missing IRI, and for a repeated-variable star after a missing IRI is
bound, each returns one row where the independent result is empty. The
two `VALUES` controls have the same discrepancy. The scalar companion of
the repeated-variable case returns one instead of zero. ARQ reproduces the
ordinary alternative multiplicities. On the [nine W3C cases](w3c-arq.json)
only `values_and_path` diverges. These are observations on this pinned
version and configuration.

Over the original suite the [mapped ARQ results](../precursor/fixtures.json) match every
full input graph and 12,389 of 12,393 answer bags. Indices 105 and 106
in each 302-query suite reproduce the absent endpoint sequence and join
differences. All 11,789 three-vertex cases match. The two numeric
counters, with and without subtree memoization, pass all explicit solution
sizes and the separate refusal controls. The controls include an overflow
of $4^{32}$, which must fail rather than yield a wrapped count.
