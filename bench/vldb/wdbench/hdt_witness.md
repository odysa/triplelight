# Original SELECT witnesses on the mapped HDT

This post hoc correctness check targets the 14 object-anchored C2RPQs
that timed out in the [primary blank-node study](blank_reference.md)
and have independent [HDT lengths](../../results/wd-cardinality-paths/README.md).
The lengths sum to 328,318 projected occurrences. Seven counts required a
retry. The [registration](../../results/wd-hdt-witness/registration.json)
fixes these cases, ten controls, the original query digests, the graph,
the Java sources, the Python admission checks and the budgets.

The [path-first diagnostic](blank_sensitivity.md) supplies a frozen roster
and the original query identities only. The new worker receives the original
SELECT bytes. It uses no diagnostic answer, TripleLight plan, store, binding,
count or digest. Historical failures selected the cohort, so it provides no
independent performance estimate. Its separate isolated-only export leaves
the ordinary, primary and V3 references unchanged.

## Witness semantics

The narrow syntax check accepts a single SELECT-star group with one to
three ordinary triples and a final two-link path from the root to a fixed
IRI. The first link is direct or starred, the second starred or positive.
The double-star case has no positive suffix. Every ordinary subject is
the root or a fixed IRI. Each nonconstant object introduces a fresh projected
variable. The Java worker checks the ARQ syntax tree independently of the
Python shape check. Both reject a changed projection.

For a fixed endpoint, traverse incoming suffix links. Visit each reachable
intermediate once. For a positive suffix, include the seed only when a real
edge returns to it. For each intermediate, enumerate incoming direct edges
or start a fresh reverse closure for a starred prefix. Its zero-length pair
requires an active node because both prefix endpoints are variables. The
two searches have separate visited sets. This counts each pair of root and
intermediate once, irrespective of route count within either closure.

For each such pair, enumerate every compatible ordinary assignment. A
constant-subject branch contributes its full Cartesian factor. A complete
subject bitmap for a lone projected predicate can reject absent roots.
Every surviving row still requires a direct edge lookup. Hiding the
intermediate keeps one occurrence for every successful assignment, including
identical projected rows reached through distinct intermediates.

The worker shares the checked HDT view, numeric edge reader, work limits and
term decoding with earlier studies. It implements its own traversal and
assignment enumeration. A common input, dictionary or decoder error can
survive these checks. The [scalar traversal](../../../docs/vldb/cardinality/paths.md)
is a length check, insufficient to establish term identity.

## Gates and exclusions

* The first three controls have ordinary Jena answers. Six
  [HDT tail controls](../../results/wdbench-hdt-tail/README.md) exercise
  projected branches, the disconnected product and the double star.
  The tenth reuses one [earlier HDT pair](hdt_pairs.py) containing four
  isolated blank nodes. All ten must match before any target runs.
* Each successful frame has every projected column and the reported number
  of rows. The existing isolated-v1 checker validates typed fields and
  groups incident rows consistently across the whole bag. Repeated positions
  of the same blank are legal. A row linking distinct blank nodes rejects
  the entire result. Targets also require at least one blank and the
  registered length.
* Cases 317 and 316 differ only by a positive versus reflexive suffix.
  Every positive match is a reflexive match. Their independently established
  lengths are both 21, so the complete projected bags must coincide.
  A disagreement withholds both answers. If only one succeeds, it is
  reported as unpaired and withheld.
* The limits are 100,000 rows, 32 MiB each for wire and JSON, 60 seconds
  per Java evaluation and two seconds of client grace. The two-processor
  JVM has a 4 GiB heap. Mapped pages and Python memory are additional.
  Preserve refusals, timeouts and failures in the 14-case denominator.

## Local reproduction

Use the [same pinned inputs](blank_reference.md#collect-on-a-local-posix-host)
and shell variables. The Java command compiles from registered sources
and checks all 32 runtime jars. The optional fixture uses a separate
test adapter and a 24-triple in-memory graph. The public tests need only
Python. Run from the repository root.

```sh
set -eu
umask 077
module=bench.vldb.wdbench.hdt_witness
python3 -B -m unittest bench.vldb.wdbench.test_hdt_witness
python3 -B -m "$module" register "$CHECKOUT" |
  cmp - bench/results/wd-hdt-witness/registration.json
WDBENCH="$CHECKOUT" WDBENCH_WITNESS_TOOL="$tool" \
  python3 -B -m unittest bench.vldb.wdbench.test_hdt_witness
python3 -B -m "$module" syntax "$CHECKOUT" --tool "$tool"

# Optional replay when the original sealed positive-blank control is available
if [ -n "${PAIR_CAPTURE:-}" ]; then
  python3 -B -m "$module" control "$CHECKOUT" "$PAIR_CAPTURE"
fi

OUT="$WORK/original-witness"
status=0
python3 -B -m "$module" collect "$CHECKOUT" "$OUT" \
  --store "$HDT" --index "$FOQ" --tool "$tool" || status=$?
test "$status" -eq 0 || test "$status" -eq 2
python3 -B -m "$module" verify "$CHECKOUT" "$OUT"
```

Choose a fresh private output directory. Acquisition checks the full HDT and
reverse index digests and verifies the 55-term mapping in both directions
at worker startup. A reconstructed index receipt needs the pinned graph and
index hashes. It cannot recover the original build time. The collector
records the receipt digest and seals the run metadata only after checking
input file identities again.

A completed capture contains `runtime.json`, `samples.jsonl`, `report.json`
and `isolated.json`. Its runner reference contains only accepted target
digests for `run.py --isolated-bnodes`. Keep it separate when interpreting
prior runs. A valid capture with any unaccepted targets exits with status 2.
Verify such a capture separately even when collection returned 2. The
verifier rebuilds eligibility and digests of the evidence files, checks the
export byte for byte and invokes the same-graph runner reader. It cannot
reconstruct RDF rows from hashes or authenticate a wholly fabricated
transcript. Reproducing the bags requires fresh collection. Keep the query
checkout, graph, index and all raw observations private.
