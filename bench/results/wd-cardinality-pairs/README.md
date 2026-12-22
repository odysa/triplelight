# Four direct count controls

This is a supplemental, **post-selected** correctness study.
It leaves the [original strict failure](../wd-cardinality-hdt/PRIMARY.md),
[extended-limit failure](../wd-cardinality-hdt/DIAGNOSTIC.md) and
[order-only diagnostic](../wd-cardinality-hdt/RESULTS.md) unchanged.
The [method, architecture and arithmetic](../../../docs/vldb/cardinality/pair-method.md)
give the exact formulas. These are sizes of complete solution bags
under the stated assumptions. They do not verify individual bindings.

## Frozen assignment

Use the original four mandatory SELECTs identified by the
[registration](registration.json). Bind the input source to the
[direct census](../wd-cardinality-hdt/registration.json), including
the source commit, manifest, role-specific dictionary mapping, 32
dependency digests and normalized query digests. No expected answer
is passed to the graph evaluator.

| Group | Multiple BGP number | Selection evidence before this calculation | New check |
|---|---:|---|---|
| Main | 139 | 12 memory refusals, earlier independent subject count zero | Separate three guards from a loop and companion |
| Main | 604 | Six ID row refusals reporting 25,276,453, six HTTP byte refusals | Second moment of joint feature frequencies |
| Later | 25 | 12 memory refusals and an independent row threshold | One class product and incoming edges |
| Later | 460 | 12 memory refusals and an independent row threshold | Two-guard product and incoming edges |

These historical observations use the [first twelve WD2 runs](../wd-cardinality/README.md)
only. The member count and output limits selected these shapes and
informed table sizing. The earlier ID number is a worker observation
beyond the row limit. The first main question already has a direct
independent count. The two later targets were chosen after separate
work on guarded product mirrors identified missing exact sizes.
They remain distinct from the first two cases. Both already have
independent evidence of more than 100,000 rows. No representative
sampling or new aggregate coverage is claimed here.

## Protocol

The graph is the same `derived-55-v1` view of 1,253,567,798 HDT
triples. Check SHA-256, MD5, FOQ index identity, all mapped aliases,
reverse hits and source dictionary round trips as in the original
trial. Use one JVM with `-Xmx768m`, serial GC, one active processor
and one immutable mapping. The timed guard for this JVM is 2,100
seconds, including startup and any supplemental partition passes.
Compilation, full input hashing and plan verification are additional
steps. Run only in a private scratch directory and retain all errors.

The first full pass computes the two main questions and records
support for the later questions. The second full pass computes the
incoming-edge factors of only those later questions. All four remain
assigned. The single subject feature vectors hold up to 1,048,576
object IDs each. A subject that would contribute with an oversized
list forces a refusal. The factor work cap is $2^{28}$ joint member
occurrences, and each table execution permits $2^{31}$ aggregate
probes. The primary 57-bit key and seven-bit direct count occupy
one slot of an array of $2^{25}$ words. The secondary arrays hold
$2^{18}$ promotion slots and exact counts. Both refuse insertion
when the new load would exceed seven eighths.

For this pinned domain the calculated array payload is 372,182,200
bytes. That includes the table, all support and verification bitmaps,
and both vectors. A preallocation check rejects more than 512 MiB of
these payloads. JVM state, headers, mapped input and reader buffers
are separate, so this is insufficient to estimate RSS. Do not create
an intermediate list of ordered pairs or persist any raw group data.

If and only if the primary table refuses on slots, promotions or probe
count, run **two** additional full passes, one per fixed hash half.
Each part gets a reset table and the same work limits. Sum only
after both parts complete and together account for the complete
factor population. Do not add an accepted prefix of the first
attempt. The diagnostic can still fail. A width or work refusal on
the primary has no remedy under this protocol.

[The wire verifier](../../../docs/vldb/cardinality/pair_wire.py)
requires the exact graph census, order, complete passes, explicit
refusal status with no rows, valid table counts, degree bounds and
integer checks on all emitted products. Every disagreement with
earlier evidence remains visible. A missing outcome cannot serve as
a verified zero. A known disagreement blocks the downstream
`pair_report.counts` interface. That interface excludes a partition-only
answer and both later queries unless callers explicitly opt in to
each. The direct native status fields remain untouched.

## Pre-acquisition validation

Two preparation runs reproduced these digests.

| Artifact | SHA-256 |
|---|---|
| Registration | `a2be1bfaadebe7ea42e6d3d5fb7b30bfb1b6527bc20f76e801d76c8c43c37f66` |
| Synthetic controls | `b20a2b6349029c363ade8b747f4659c4687cdac18dcfeb0465962285e0950583` |

[Eleven generated HDTs](fixtures.json) have 1 to 32,787 facts. An
independent Python enumerator fixes both class member roles first and
intersects their feature sets. It explicitly counts compatible edge
choices for the other questions. Separate ARQ-over-HDT aggregate
mirrors cover all forms with up to 200,000 expected occurrences,
giving 43/43 exact typed integers. The sole skipped mirror is the
268,468,225-row work control, which has a direct product check.
The synthetic tables use $2^{10}$ slots and force both hash parts on
every graph, including when the first table succeeded.

| Synthetic condition | Exact joint size | First table | Separate partitions |
|---|---:|---|---|
| Empty | 0 | Exact | Exact |
| Disjoint role aliases | 0 | Exact | Exact |
| Integer lexical and language distinctions | 10 | Exact | Exact |
| Irrelevant wide list with empty second side | 0 | Exact | Exact |
| Contributing list beyond width | 9 | Width | Refused |
| 129 members on one joint key | 16,641 | Exact | Exact |
| Exactly seven-eighths full | 896 | Exact | Exact |
| Too many distinct keys | 1,024 | Slots | Exact |
| Both parts still too large | 2,304 | Slots | Refused |
| Too many promoted keys | 147,456 | Promotions | Exact |
| Cartesian work limit | 268,468,225 | Work | Refused |

The role-alias graph has four equal numeric codes for different
subject and object terms. The true loop count is zero. The typed graph
has distinct integer spellings with the same numeric value. It also
has language tags that must remain distinct. The
[table stress check](../../../bench/vldb/crj/reference/pairs/PairTableCheck.java)
compares every update with a plain map for seven keys at the maximal
57-bit dictionary bound, covering 14,336 exact updates, high-bit
transitions, the escape marker and full capacity refusals.

The [initial empty-graph control output](initial-malformed.out) was
rejected before any graph measurement because the trial formatter
omitted a final integer. The initial table source had SHA-256
`3f16a3338d1cedf38a48e5e5a471bc4cab7e00d38ad699d1e96f9b699c849b4c`.
The final formatter emits the missing column. The parser still
rejects the original short row and every truncated pass.

## Reproduce

Set `WDBENCH` to the pinned private text checkout and `TOOL` to the
[pinned Java dependencies](../wdbench-hdt-tail/registration.json)
with jars under `lib/`. Start with a fresh `OUT`. This first block
accesses the text and tiny generated graphs only.

```bash
set -euo pipefail
umask 077
mkdir "$OUT"
r=bench/results/wd-cardinality-pairs
shasum -a 256 -c "$r/SHA256SUMS"
python3 -B -m unittest docs.vldb.cardinality.test_pairs
nice -n 10 python3 -B -m docs.vldb.cardinality.pair_plan "$WDBENCH" "$TOOL" "$OUT/plan" \
  --match "$r/registration.json" | cmp - "$r/registration.json"
nice -n 10 python3 -B -m docs.vldb.cardinality.pair_fixture "$TOOL" "$OUT/fixtures" \
  | cmp - "$r/fixtures.json"
```

For an authorized full replay, set `HDT` and `INDEX` to the pinned
graph and reverse-index directory. Preserve all private logs on any
failure. The result comparison uses the original public records.

```bash
nice -n 10 python3 -B -m docs.vldb.cardinality.pair_trial \
  "$WDBENCH" "$TOOL" "$HDT" "$INDEX" "$OUT/live"
python3 -B -m docs.vldb.cardinality.pair_report "$OUT/live" > "$OUT/summary.json"
```
