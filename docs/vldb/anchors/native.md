# Compare complete anchored projections and terminal counts

The [frozen scope](product.md) assigns 68 requests. The caller supplies
a local release and graph. The source checkout provides the original
questions. The replay reads those questions and private transcripts.
No live graph or process is needed during replay.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    A[Original SELECT] --> B[Recorded resource status]
    C[Independent traversal] --> D[Output length]
  end
  subgraph After
    E[Original SELECT and derived count] --> F[Fresh ordinary worker]
    E --> G[Fresh opt-in worker]
    F --> H[Raw reply, budget and plan]
    G --> H
    H --> I[Validate every assignment]
    D --> I
    J[Independent typed controls] --> I
    I --> K[Separate comparisons by consumer]
  end
```

## Controls

The [hand enumeration](controls.py) uses a twelve-triple graph.
Sixteen admitted SELECTs and six rejected shapes test parallel hidden
witnesses, positive cycles, zero-step identity, reverse prefixes,
reverse closures, an empty last arm, a literal endpoint, repeated
guards, local Cartesian leaf products, shared leaves, subexpressions
and repeated roots. The [ARQ calibration](calibrate.py) generated its
own HDT. It [agreed](../../../bench/results/wd-anchors/controls-arq.json)
with all 22 enumerated SELECTs and the 16 independent scalar
expectations. Four SELECTs needed a bijection between blank labels.
The calibration ran twice with different Python hash seeds. These
are generated answers, separate from the original path-family answers.

On the native worker issue both settings for each of those 38 requests.
Rebuild a private temporary store with the pinned loader before each
full pass. Keep every wrong value, missing activation or unexpected
activation on a negative control. A clean budget row alone cannot
establish the selected operator. The [generated evidence](charged.md)
checks both activation and the earlier predictions of logical work.

## Evidence and cutoffs

Before opening the full graph, compare the [assignment](scope.py)
against its frozen digest. Pin the release by source revision and
validate its binary checksum. The controller checks the graph manifest
at both ends. Each attempt saves the raw reply, the single worker's
ledger, plan trace and any resident-memory samples. The closing
receipt binds their hashes in schedule order, including explicit
unstarted assignments. A stop consumes the rest of the schedule.

Only a clean worker exit with a complete body earns a typed comparison.
A reported oversized result can confirm its row count only. A
provisional result from a failed shutdown remains unverified.
The [evaluator](comparison.py) requires both projected names and
bound values, compares unordered bags including duplicate rows and
rejects malformed terms. A `COUNT(*)` mirror requires one exact,
canonical nonnegative integer with the prescribed datatype.
That comparison says nothing about the identity of the original
SELECT bindings. The initial native evaluation uses historical
typed controls and numerical lengths. A separate pass can add the
[checked HDT evidence](bindings.md) only if its entire control gate
passes. This second pass rechecks the same immutable receipts and
records a digest of the first report.

A successful opt-in route requires the correct terminal consumer,
number of passes, product bit length and assigned output cells in
its plan trace. Keep every declined or incomplete route separate.
Report the work of declined attempts when available. The maximum
recorded reservation is the query ledger's peak. RSS and footprint
are maxima of available Darwin process samples for the immediate
worker, taken before and after the request and about every 10 ms
during it. They can miss short peaks and include unrelated process
state. A worker restart preserves the host file cache. The protocol
makes no elapsed-time comparison.

## Pinned worker and order

The [schedule](../../../bench/results/wd-anchors/schedule.json) assigns
both settings of the same worker revision
`cfb075bd660f59c2de7db42e15506e0f99872125`. The schedule has SHA-256 digest
`47962810b8e372d8e614fde37c7ab83fffffb50bd6f46e21fb49cacb1acf5ce7`.
The two registration runs used different Python hash seeds and
produced byte-identical assignments.

## Reproduction

Supply a clean private output folder, the verified Jena tool folder
containing `lib/`, and a loader directory and worker directory each
containing the executable, `revision` and `checksums`. Set `CHECKOUT`
to the pinned question source, `REVISION` to the full worker commit,
`STORE` to the existing native graph and `STOP` to a UTC cutoff in
`YYYY-MM-DDTHH:MM:SS` form. Capture uses the committed worker schedule.
The optional final comparison takes the private typed reference
directory from the separate HDT verifier.

```sh
P=bench/results/wd-anchors
python3 -B -m unittest docs.vldb.anchors.test_{bindings,scope,native}
python3 -B -m docs.vldb.anchors.calibrate "$TOOL" "$OUT/arq" "$OUT/arq.json"
cmp "$OUT/arq.json" "$P/controls-arq.json"
python3 -B -m docs.vldb.anchors.controls "$OUT/generated" "$OUT/generated.json" "$WORKER" "$LOADER" "$REVISION"
python3 -B -m docs.vldb.anchors.trials lock "$CHECKOUT" "$REVISION" --output "$OUT/schedule.json"
cmp "$OUT/schedule.json" "$P/schedule.json"
python3 -B -m docs.vldb.anchors.trials capture "$CHECKOUT" "$REVISION" --private "$OUT/native" \
  --worker "$WORKER" --store "$STORE" --stop "$STOP"
python3 -B -m docs.vldb.anchors.native "$CHECKOUT" "$OUT/native" "$OUT/report.json"
python3 -B -m docs.vldb.anchors.native "$CHECKOUT" "$OUT/native" "$OUT/typed.json" --reference "$TYPED"
```
