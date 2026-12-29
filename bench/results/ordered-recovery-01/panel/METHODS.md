# Methods and receipt guide

## What is recoverable

The [index](index.json) binds [registered intent](intent.json), source and executable hashes, request-order fingerprint, inputs, host class and phase digests. The registration SHA-256 was `207abaf61cb23123f5992a3d63793f048b1f62691d02dfb0f8ed7c4efbb281e5`. The original [report index](report.json) has SHA-256 `6d1997cfb5a87e1af0dbe69aed97ca44b9960a97b6816000519b479ad4038748`.

Before release, the registration, source archive, binaries, graph export and all raw phase inventories were rechecked. The candidate's decoded graph matched all 73,976 distinct synthetic triples. All twelve parent ARQ replies and all 68 direct page replies were decoded and checked. The public packet retains the export digest and exit status. It does not include private logs, machine paths, boot identifiers, binaries, the original store, RDF payload or answer bodies. The public replay can reconstruct the graph and answers but cannot independently observe the historical export, machine state, elapsed clocks, store copies or build procedure.

The [recording manifest](RECORD.sha256) pins the normalized receipts. The independent [replay](replay.py) regenerates twelve original TSVs byte for byte. The other two original worker tables omit process IDs and absolute starts. Their filtered hashes are in the index. The [summary](summary.json) retains every field except the boot digest. The original report's empty error ledger is checked by digest. The four additional outputs are `references`, `matrix`, `history` and `sensitivity`. The [release manifest](SHA256SUMS) covers this directory. Its sibling [source kit](../source/README.md) has a separate seal.

## Answers

[oracle.py](oracle.py) authenticates the earlier guarded fixture kit and [parent inventory](provenance.json) before loading the Python graph primitives, evaluators and ASCII serializers.

1. Regenerate the graph and original twelve queries. Enumerate every BGP witness with a positive-length path test, including the hidden order field in the result. Independently derive endpoint groups, their witness multiplicities and the edge relation. The two endpoint sets are disjoint and every path edge goes from one side to the other on this graph. Direct edges therefore suffice for the factored calculation. Each reachable endpoint pair contributes the product of witness multiplicities. Verify all 179,577 complete key occurrences.
2. Project the complete order `(g,a,h,b)` onto `(g,a,b)`. Field `h` can denote the query's `x`. Compare each full ordered answer against both the earlier ARQ wire commitment and the recorded TripleLight-format commitment. Every term is an ASCII IRI. Equal complete keys project identically, so clipping their occurrences at a page boundary has an unambiguous visible result.
3. Reorder by stable term sorts and independently by signed integer ordinals. Uppercase [rule](tables/references.tsv) letters descend. For `cross`, verify stable regrouping by `a` and require byte-for-byte identity of the projected page commitment with `stress`. Check the corpus fingerprint, including every query's trailing newline. The 36 old query and answer identities also match a fixed digest of their earlier reference table. That digest sorts keys and hashes compact canonical JSON plus LF, mapping each page label to its TSV strings for `query_sha256`, `body_sha256`, `rows`, `body_bytes`, `start`, `limit`, `full` and `hidden_sensitive`, in that order.
4. Independently, the [ARQ launcher](../source/jena/RankReplay.java) executed the **exact 68 page texts** outside timing. Regenerate all ordered page bytes in both native SPARQL JSON and ARQ 5.4.0 format. Reconstruct [ARQ status](arq/status.tsv) in sorted request order and validate [completion](arq/complete), row and byte counts, launcher and input commitments against the [historical manifest](arq/historical.sha256). That file describes the original layout. Its source, request and checked files are reconstructed or referenced by digest. Java exited successfully and [reported a missing SLF4J provider](arq/java.err).

## Selecting pages

Each of twelve shapes generates four timed windows. The primary `fresh` order starts with an opposite-side field and uses limits 7–511. Draw offsets from the unsigned big-endian SHA-256 of `rankrecovery339/v1/<shape>/<nonce>`, starting at zero. With m = N−limit+1 accept the first value below ⌊2²⁵⁶/m⌋m and reduce modulo m. This gives uniform complete-window starts under a uniform hash model. The realized sample is fixed. The historical `random` window uses the same rule with seed `rankpages338` and limit 32.

The historical `stress` panel places the first disagreement with visible-only sorting 15 occurrences inside the page when possible, clipping at N−32. Five same-family controls take their late partner's offset. Two unpaired controls take the last full page. `Cross` uses the swapped leading fields and repeats the mismatch rule. Removing the hidden field changes 0 random, 5 stress, 5 cross and 7 fresh answers. In the twelve fresh pages, 7 have empty strict interiors. The other 5 contribute 1,222 strictly interior occurrences among 1,450 output rows.

Twenty extra diagnostic requests cover endpoints, empty and partial pages, clipped duplicate runs, 4,096 and 4,097 limits, offset-only, zero limit and a ninth BGP atom. The added atom binds a fresh variable through an existing functional height relation, preserving witnesses while exceeding the producer's atom limit.

## Process and clock checks

[evidence.py](evidence.py) reconstructs registration and worker metadata. Eight diagnostic processes each executed 68 cases twice. [Marker evidence](markers.tsv) retains all 1,548 ordered lines. Rank and recovery markers report full bag size, inner occurrences, clipped start, output length, histogram count and strict interior. For a nonempty page, count distinct prefixes at depths zero through three among the two complete boundary keys. This predicts four to seven histograms. Empty pages need zero. The strict interior excludes both complete-key runs.

| Traced route | Calls | Evidence |
|---|---:|---|
| Ordinary | 272 | A and absence of tracked markers |
| Rank | 360 | Bridge followed by narrow page marker |
| Recover | 272 | Bridge followed by recovery marker |
| Fallback | 148 | 136 R wide refusals after the bridge, 12 ninth-atom refusals without a bridge |
| Inactive | 36 | Unsupported limit and absence of tracked markers |

Repeated identical markers are checked in worker order. They lack unique call IDs. Timed workers emitted zero tracked markers. The `route` reference field predicts the C/S behavior. The arm-specific `predicted_action` accounts for R refusing wide orders and A staying ordinary. Only diagnostics populate `observed_action`.

Twelve blocks launched four fresh processes per API. Every worker ran 48 requests twice in identical order. Each adjacent pair reversed the within-API launch sequence and the query order. The API lead alternated by pair. Across both APIs all 24 permutations occurred once. Within each API, each arm occupied each launch position three times and each ordered adjacency occurred three times. Every page occupied each modulo-twelve request position once and each quarter three times. This balances selected margins while leaving carryover possible.

* The host was an Apple M1 Max with 10 logical CPUs, 64 GiB RAM, arm64 macOS 27.0 and Python 3.12.12. Worker environments requested one Rayon thread, retained the default HTTP pool size and inherited no engine timeout or memory limit. Each worker received a private snapshot copy.
* [Sessions](sessions.jsonl) retain startup readiness, exit status, CPU seconds, Darwin `wait4` peak resident bytes and wall nanoseconds. Process wall time covers launch through reap, including statistics, export or client interaction and shutdown. It excludes store preparation and final replay. CPU and RSS refer to the child. The HTTP client was separate. IDs exited 0. The server's expected exit −15 followed intentional SIGTERM after the last response.
* Dispatch and startup clocks use the first diagnostic dispatch as monotonic zero. UTC allowances are relative to registration and the common deadline. Workers ran serially. Guard limits were 550 seconds shared, 90 seconds per process and 20 seconds for HTTP readiness and socket operations. The free-space indicator records the 1.5 GB admission test. There is no measured peak temporary-disk result.
* [Calls](calls.jsonl.gz) concatenate canonical worker records in dispatch order. Split by `samples` from the sessions. The verifier reconstructs metadata, stdout and stream hashes. Every receipt must match ordinal, key, positive timer, ordered length and SHA-256, plus native counts or HTTP 200 and normalized SPARQL JSON media type. Exported IDs and HTTP bodies totaled 97,305,408 bytes. Native destruction has its own `drop_ns`. HTTP stores zero in this field. The [matrix](tables/matrix.tsv) joins all four arms on each of 2,576 matched positions.

## Reductions and sensitivity

[contrasts.py](contrasts.py) forms exact rational elapsed ratios. A slower call has numerator greater than denominator. Products determine block and mirror losses before rounding. Integer midpoint comparisons certify six-place GM rounding, ties to even. The directional rule applies to the rounded summaries. Quantiles use ascending rank ⌈pn⌉. Pooled tails combine 144 calls per arm. Block p95 and p99 both select the largest of twelve. `block_total` averages log ratios of within-block sums. `pooled_total` divides the two complete sums.

[explore.py](explore.py) adds two **post hoc** checks outside the directional rule. [Sensitivity](tables/sensitivity.tsv) removes each page shape in turn for GM and each adjacent block pair in turn for pooled p99. [History](tables/history.tsv) compares the same narrow text within each mirror pair when one immediately preceding page is wide and one narrow under R. Exclude sweep starts. Give each of the 62 matched pairs equal weight. Thirty had the wide predecessor in the earlier block. Within an arm the ratio compares narrow elapsed time after wide to narrow elapsed time after narrow. Relative C/R divides these two ratios before averaging. Both directions and the S/C control remain visible. These checks do not isolate CPU state, allocator retention, OS caching or differences in surrounding requests.
