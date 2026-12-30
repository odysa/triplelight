# Independent bag-count oracle on the original SEG

This kit answers a fixed SPARQL basic graph pattern for every predicate in an immutable, previously verified TLSEG001 graph. It has no dependency on the engine query code, Coarse, the benchmarked selector, or a shared decoder.

~~~sparql
SELECT (COUNT(*) AS ?count)
WHERE { ?x :P ?a . ?x :P ?y . ?b :P ?y . }
~~~

Substitute each observed predicate separately. The three aliases may refer to the same triple. An absent predicate would return zero but has no line in the receipt. All counts concern a single default graph after duplicate triples have been eliminated. There is no DISTINCT, independent-scope variable renaming, predicate enumeration inside the query, graph provenance or entailment.

## Computation

A middle edge (x,y) fixes exactly out(x) choices of ?a and in(y) choices of ?b. Thus

~~~text
C = sum_x out(x) sum_{y adjacent to x} in(y).
~~~

The Rust implementation never visits the expanded bag. It reads the original subject-major S and F streams. F is the integer position of the object in the strictly ordered O axis. Partition those positions into successive disjoint stripes. For each stripe, count F occurrences in a bounded vector, then consume S and F in lockstep. At each subject change, multiply the complete run length by the sum of the in-stripe degrees seen on that run. Sum across stripes, which partitions each inner sum exactly. Every full run contributes to the subject statistics just once.

The E axis is checked against the derived degrees, including the ends that cross stripe boundaries. Inverse V is checked for shape, sorted in-range slots per object and consistency of its presence with F monotonicity. Neither E nor V supplies a degree to the calculation. The oracle does not re-establish that V and F are inverses in every slot. It requires a trusted immutable input, independently verified before this step. A shared mistake in the source graph or term dictionary remains possible. Use the independent corpus receipts and the file pin below.

The input identity checks detect many ordinary concurrent replacements or changes. They provide neither authentication nor snapshot isolation. Use a static local file with no live writers. Do not use a symlink as the input. No Coarse file, dictionary lookups, network service, special runtime or temporary graph is needed.

## Receipt contract

* stdout is an ASCII TSV with the exact header `predicate\tn\tg\tanswer` followed by one LF-terminated unsigned decimal row per predicate in strictly increasing numeric order. n counts edges, g counts distinct objects, and answer is the exact bag count.
* On success stderr is the diagnostic TSV. It supplies the same predicate ID, distinct subjects, degree-one objects and subjects, maximum incoming and outgoing degree, sums of squares of incoming and outgoing degrees and the number of stripes. Distinct endpoints are counted separately within each predicate.
* Reject both outputs on any nonzero exit or failed validation. Output is deferred until after the final source check. An I/O failure while writing can still leave a partial file. Always retain failure logs. The postflight checker rejects metadata or marginal inconsistencies but is not a substitute for a successful oracle run.
* Match all four columns, pairing by numeric predicate. If a consumer supports only one frame type, the subset must be fixed from a separate frozen layout ledger, with every unmatched or failed frame retained. Do not intersect successful subsets after observing outcomes.

## Bounds

The default stripe holds at most 24 × 2^20 u32 counters, or 96 MiB of counter payload. A smaller optional CLI argument exercises splits. With w groups per stripe and g object groups, k = ceil(g/w) passes read F twice and S once per pass. Other axes are read once. CPU is O(k n + g) per predicate with word operations on a 64-bit host. Each active column cursor uses at most two 32 KiB input buffers. The remaining variable allocation is a vector of receipts for at most 100,000 predicates. This is an algorithmic workspace bound, not measured RSS or file-cache use.

The parser accepts at most 10,000,000,000 file bytes, 1.3 billion edges, 300 million edges per predicate, 3 GiB per frame and 100,000 predicates. It validates exact directory coverage, packed extents, minimal deltas, padding, singleton alignment, ordered distinct objects and strict PSO. Counts and degree-square products accumulate in checked u128. A per-run incoming weight never exceeds n since distinct incident labels partition a subset of n edges. The final bound C ≤ n² is attained exactly on complete bipartite support. At each edge one or both endpoints can be a singleton. Expanding their degree product gives

~~~text
C = sum(in²) + sum(out²) − n + sum_edges (out−1)(in−1).
~~~

The correction lies between max(0, n−single_in−single_out) and the lesser of (max_in−1)(sum(out²)−n) and (max_out−1)(sum(in²)−n). [verify.py](verify.py) independently checks these bounds, parity and convex square bounds after removing all singletons and one maximum. It also authenticates the external predicate roster by raw SHA-256. The bounds are necessary but do not determine a general answer. [An explicit switch family](SWITCHES.md) preserves every marginal while changing the answer.

## Reproduction

On 64-bit macOS or Linux, use Rust 1.100.0 with edition 2024 plus CPython 3.12 or 3.14. Set OUT to a fresh private absolute path, GRAPH to the validated original graph.seg and FRAMES to the standalone census publication’s evidence/frames.tsv. Run from the kit directory. Authenticate SHA256SUMS using a trusted out-of-band digest before the local file checks.

~~~sh
set -euo pipefail
umask 077
mkdir "$OUT"
shasum -a 256 -c SHA256SUMS
rustfmt +1.100.0 --edition 2024 --check oracle.rs
rustc +1.100.0 --edition=2024 -Dwarnings -Copt-level=3 -Coverflow-checks=yes \
    oracle.rs -o "$OUT/oracle"
python3.12 -IBS -Werror fixtures.py native "$OUT/oracle" "$OUT/tiny" \
    > "$OUT/tiny.log" 2> "$OUT/tiny.err"
for py in python3.12 python3.14
do
    "$py" -IBS -Werror fixtures.py offline | cmp - fixtures.json
    "$py" -IBS -Werror verify.py offline | cmp - checks.json
    "$py" -IBS -Werror switches.py | cmp - switches.tsv
done

graph_hash=4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8
frame_hash=52cf29fabaceb4ab5ab8af5aa69041796a2d10f90f96cbc09a497e96814e11ef
echo "$graph_hash  $GRAPH" | shasum -a 256 -c -
echo "$frame_hash  $FRAMES" | shasum -a 256 -c -
"$OUT/oracle" "$GRAPH" > "$OUT/answers.tsv" 2> "$OUT/audit.tsv"
echo "$graph_hash  $GRAPH" | shasum -a 256 -c -
for py in python3.12 python3.14
do
    "$py" -IBS -Werror verify.py "$OUT/answers.tsv" "$OUT/audit.tsv" "$FRAMES" \
        > "$OUT/$py.json" 2> "$OUT/$py.err"
done
cmp "$OUT/python3.12.json" "$OUT/python3.14.json"
(cd "$OUT" && shasum -a 256 oracle answers.tsv audit.tsv python3.*.json)
~~~

These two input digests apply to the 1,253,567,798-edge graph across 8,604 predicates. The source file is 8,004,449,712 bytes. Four predicates require a second stripe. The source image, external ledger, engine binaries and native execution outputs are not redistributed here. Hashing the source reads the full file. Keep this correctness operation separate from cold-cache and timing trials.

[fixtures.py](fixtures.py) constructs a distinct tiny graph and enumerates literal compatible bindings, checking its enumeration against the full cubic product on relations of up to nine edges. It covers all 511 nonempty 3-by-3 binary relations, an empty graph, aliases, repeated constants across predicates, duplicate input statements, nonuniform skew, subject runs crossing power-of-two boundaries, all five page shifts, identity and stored inverses, 64-bit IDs, and ragged tails. Four stripe sizes must agree with the bag and all degree statistics. The native gate also requires clean rejection of 23 malformed files, two invalid stripe limits and a symlink. The offline commands exercise Python expectations only.
