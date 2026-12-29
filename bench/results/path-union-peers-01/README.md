# Positive-return paths over HTTP and embedded Rust

On two synthetic graphs the adaptive switch reduced total time in all 96 matched blocks. **Six of 88 per-query comparisons slowed down**, all over HTTP. All **4,224 timed answers** matched the archived Jena ARQ references.

![Time per eleven-query block for Oxigraph, TripleLight stock and the patch with adaptive disabled and enabled, by interface, graph and pass](comparison.svg)

## Read one row at a time

The eleven selected queries ask which vertices can return to themselves by a nonempty walk, as in `?x (:p|:q)+ ?x`. Each row uses 12 matched blocks. We sum the eleven times per configuration in each block, then take geometric means of the totals and paired ratios. See the [chart data](overview.tsv), [six contrasts](peers/contrasts.tsv) and [individual queries](peers/labels.tsv).

* **O/A** divides Oxigraph 0.5.14 time by adaptive TripleLight time. This was the primary comparison. On the expanded Rust repeat, O/A of 150.548 combines O/U of 13.995 with U/A of 10.757. Weighting query labels equally gives O/A of 49.269.
* **U/A** compares the same executable with `TL_PATH_UNION` absent or set to `adaptive`. It ranged from 1.325 to 3.230 over HTTP and 4.332 to 10.757 in Rust. On the small HTTP repeat, `blank_mixed` regressed to 0.944. Stock versus unset (S/U) alone reached 1.104 there.

HTTP includes a fresh loopback POST through drain and close. Rust includes owned result collection and excludes export and destruction. TripleLight disables statistics over HTTP and waits for them in Rust. Oxigraph opens read-only with its own cache policy. Startup and setup are separate. Both passes start with a count check in the same worker.

One serial client on a busy Mac with uncontrolled file caches gives no cold-cache estimate, production ranking or measure of transport overhead. Jena supplied answers only. There are no matched timings for pressure cases or other selectors such as packed, compact and single. The [original series](../path-union-series-01/original/) used IDs in Rust. Those times cannot fill the missing arms.

## Why the load route matters

[Two pilots stopped](peers/METHODS.md). The first failed a listener check. Both HTTP graph exports from the second pilot's Oxigraph file load had 835 triples but six blank nodes instead of five. All 56 calls from that worker were quarantined. Both failures show the same split of blank occurrences as the [direct CLI control](routes/). Each file route preserved three of six graphs. Stdin preserved all six. Four exports shared each store. The 24 failures in 72 exports leave the cause open.

Only registration 03 supplied timings. It piped identical N-Triples bytes to Oxigraph on stdin. All 48 full graph checks passed in smoke and diagnostics. Timed workers used copies of the verified stores. Answer checks respect multiplicity, blank identities up to renaming and required order. The 96 legal alternatives for unordered slices occurred outside timing. Use [coverage](peers/coverage.tsv) for assignments. The [fixture profiles](peers/frozen/inputs/profiles.tsv) inherit `assigned` from a different schedule.

## Verify offline

Check the outer manifest against a trusted copy first. Use CPython 3.12 or 3.14 and its standard library.

```sh
PYTHON=python3.12 bash verify.sh
PYTHON=python3.14 bash verify.sh --history "$FULL_LOCAL_CLONE"
```

The first command checks both sealed packets, runs their tests in a temporary copy, regrades the answers, compares graph exports with the CLI evidence, and regenerates the chart and table byte for byte. Success includes reproducing the failures. The second also checks ten [adapter and support files](peers/frozen/source.sha256) in local Git history. Neither runs an engine.

When available alongside this packet or in the clone, the verifier checks both TripleLight HTTP digests against the [adaptive build ledger](../path-union-source-01/builds.json) and both workloads against the [original strict generator](../path-union-series-01/original/strictkit/suite.py). The embedded helpers differ from the ledger's IDs helpers. The direct control and HTTP study record the same Oxigraph CLI digest. Digests cannot attest how binaries were built. See [peer methods](peers/METHODS.md) and [route evidence](routes/README.md) for replay limits.
