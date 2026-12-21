# Native POS and OSP read choices on 1,253,567,798 triples

**The whole-list optimizer tied the grouped predictor on every
WDBench request.** For a single posting, allowing an optimal mix of
frames from both orders saved 0.0078% against the cheaper whole list
at 64 byte equivalents per call. Both are modeled cold reads. The
results give little reason to pay the extra planning and merging costs
on this workload. No runtime defaults or store formats change.

[Proofs and before/after diagram](../../../docs/pos-native-routing.md)
· [Direct-pair applicability](../wd-pair-scope/README.md)
· [Whole-list receipt](whole.json) · [Single-key receipt](fences.json)

## Source and failures

We use the frozen [WDBench queries and graph mapping](../../vldb/wdbench/README.md)
and the four-order V5 store from [Wave 75](../../../docs/perf-vldb-wave75.md).
The original constructed POS plus OSP pair appears in **zero** of
2,658 queries. This follow-up broadens the question to fixed-predicate
and fixed-object atoms whose subject is a variable. It counts
mandatory direct triples, leaving all paths opaque and OPTIONAL arms
out of the read model.

Of 2,658 queries, 1,264 have no mandatory POS request. Across the
whole corpus, we looked up every IRI in a mandatory `?x P O` request
or `?y ?q T` object probe. The initial strict dictionary reader
stopped with `missing constant`. An explicit forward-only absence
mode resolved 749 of 758 IRIs. It retains directory and selected-block
checksums, ordered fences, and the original fail-closed default and
reverse lookup.

| Disjoint scope | Queries | Wave 75 HTTP and ID bags agreeing with mapped Jena |
|---|---:|---:|
| No mandatory POS | 1,264 | 643 |
| POS present, required IRI missing | 10 | 10 |
| All IRIs present, at least one requested list empty | 44 | 44 |
| All requested lists nonempty | 1,340 | 368 |
| Total | 2,658 | 1,065 |

All 54 negatives in the POS scope and a further missing object in
the first row have identical complete, empty typed bags under Jena,
HTTP and embedded IDs. The pricing denominator is 1,384, including
the 44 empty-list cases. Its historical embedded outcomes include
578 memory refusals, 306 row limits, 25 unsupported blank comparisons
and one timeout. The receipt retains HTTP, ID and mapped Jena outcomes
separately. The alternate read plans have never been timed in these
workers. Historical bag checks establish the source comparison scope.

## 1. Whole lists for a query

Each POS key can read its exact native predicate/object list or filter
the native OSP list of that object. Companion unfiltered object probes
always use OSP. We pay once per selected frame per query and include
profitable overreads, with 256 KiB per positional call. Within the
price tables, one unit equals one compressed payload byte and each
call adds the stated price. The directory is assumed resident.
The uncapped cut matched independent unbounded enumeration in all
8,304 query and price cells across the two boundary assumptions.

| Admission | Call | Direct POS | Grouped | Exact finite | Saved | Strict gains vs POS |
|---|---:|---:|---:|---:|---:|---:|
| Candidate boundaries | 0 | 5,490,850,060 | 5,490,825,247 | 5,490,825,247 | 24,813 | 50 |
| Candidate boundaries | 64 | 5,492,292,108 | 5,492,267,231 | 5,492,267,231 | 24,877 | 50 |
| Candidate boundaries | 256 | 5,496,618,252 | 5,496,593,183 | 5,496,593,183 | 25,069 | 50 |
| Oracle trimmed | 0 | 5,490,778,684 | 5,490,756,677 | 5,490,756,677 | 22,007 | 40 |
| Oracle trimmed | 64 | 5,492,217,916 | 5,492,195,909 | 5,492,195,909 | 22,007 | 40 |
| Oracle trimmed | 256 | 5,496,535,612 | 5,496,513,605 | 5,496,513,605 | 22,007 | 40 |

At 64 per call, charging full boundary frames, always choosing OSP
costs 8,780,522,579 units. It wins 38 cases, ties eight and loses
1,338. The worst loss is 28,683,535 units. Independent predictions
cost 5,492,268,538 after sharing physical reads. A predicted OSP read
can also serve another key with that same physical range. Grouping
all POS keys with identical candidate OSP spans before predicting
and crediting already-required OSP spans improves just one query,
by 1,307 units. This small difference disappears with oracle trimming.

The exact multi-list plan beats the better of the two uniform roles
on 13 queries but ties that grouped rule throughout. There are 914,
374, 71 and 25 priced queries with one, two, three and four distinct
keys respectively. Among 295 queries sharing a subject variable
across distinct objects the total gain over POS is only 4,113 units.
This is a full-list model, so an engine that seeks into an intersection
can perform less physical work.

## 2. Cover one posting from both native orders

For each of the 723 resolvable POS keys, use the two directories to
identify every intersecting subject interval. Require at least one
purchased endpoint of every overlap. Charge complete frames, include
possible run-bridging overreads and use the same 256 KiB cap. Price
these requests independently. The results in this section cannot be
added to the whole-list gains.

| Call | Cheaper single role | Uncapped floor | Fixed stripes | Better repacked mask | Exact capped | Saved vs single | Wins / ties |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | 145,245,255 | 145,227,013 | 145,227,013 | 145,227,013 | 145,227,013 | 18,242 | 97 / 626 |
| 64 | 145,321,223 | 145,281,382 | 145,310,689 | 145,310,246 | 145,309,864 | 11,359 | 54 / 669 |
| 256 | 145,549,127 | 145,428,408 | 145,546,505 | 145,545,912 | 145,544,678 | 4,449 | 13 / 710 |

The two four-state plans bracket the optimum. The exact planner
tracks active call occupancy and prunes dominated histories. At
64 per call it saves just 382 units over repacking the better
of the two masks. One key contributes 4,257 of 11,359 units saved
against the better full role. Weighting each key by occurrence in
the 1,384 queries, once per distinct key per query, gives 1,975 uses.
They cost 5,486,360,771 versus 5,486,473,263 units at 64 per call,
a saving of 112,492 units or 0.0021%. This sensitivity omits companion
object lists and does not merge work between keys.

**Planner cost matters.** Across the 723 requests the two input
streams contain 374,135 POS and 615,697 OSP frame candidates, including
repeated object spans. They yield 988,046 possible overlaps. At
64 per call only 63 masks buy frames on both sides. They and the
other masks jointly require 345,426 POS and 28,710 OSP frames and
1,269 calls. The exact planner retains 3,892,746 state records across
all steps. The largest live frontier has 12 states at 64, four at
zero and 41 at 256. Even just the 16-bit parent records at 64
consume 7,785,492 bytes cumulatively across these independent plans.
This is planner bookkeeping, excluded from the read price. It makes
the already small payload gain a poor reason to deploy this strategy.

## 3. Verification and replay

The [sparse reader](../../vldb/wdbench/paired_geometry.py) verifies
both header and directory hashes against the manifest, validates
the physical lengths and the ordering of all 4,896,750 last keys
per file, then checks the boundary payloads. POS has 1,252 boundary
reads across 1,224 distinct frames. OSP has 1,200 reads across 1,191.
The conservative and trimmed ranges differ for 48 of 723 POS keys
and 14 of 655 OSP keys. The second directory pass checks the same
identities before collecting interval inputs and payload witnesses.

The [independent witness check](../../vldb/wdbench/paired_witness.py)
covers every resolvable POS key with at most eight candidate frames
across both roles. These 272 keys request 437 POS and 568 OSP frames.
Physical deduplication leaves 434 and 551 distinct frames, respectively.
For each price, both native orders agree on all 41,033 matching
subject IDs. Enumeration of 9,364 purchase masks across those keys
agrees with every exact frontier result. This test checks posting
vectors. Larger lists have a structural proof and a complete cover
check, with no independent interior payload comparison.

| Call | Mixed sample plans | Strict gains | Matching rows read from both orders | Extra output copies after ownership |
|---:|---:|---:|---:|---:|
| 0 | 15 | 11 | 810 | 0 |
| 64 | 5 | 4 | 307 | 0 |
| 256 | 0 | 0 | 0 | 0 |

The historical receipts, source manifest, physical directory and
dictionary identities, exact prefix-rank records, paired subject
vectors, choices and price records are bound by digests. Only aggregate
statistics and digests are exported. See [SHA256SUMS](SHA256SUMS) for
the code and public receipts used in this replay.

From the repository root, run with Python 3.14. Set `WDBENCH` to the
pinned private checkout, `WDSTORE` to the immutable derived four-order
V5 store and `OUT` to an unused directory path. The synthetic and
receipt tests require neither private input.

```sh
w=bench/vldb/wdbench
e=bench/results/wd-native-routing
shasum -a 256 -c "$e/SHA256SUMS"
python3 -B -m unittest discover -s "$w" -p 'test_paired*.py'
python3 -B -m unittest discover -s "$w" -p 'test_packed_oracle.py'
python3 -B "$w/paired_fences.py" "$WDBENCH" bench/results/vldb-wave75 "$WDSTORE" "$OUT"
cmp "$OUT/whole.json" "$e/whole.json"
cmp "$OUT/fences.json" "$e/fences.json"
```

One shared-host diagnostic on Darwin arm64 with Python 3.14.5,
`nice -n 10` and one process took 88.23 seconds including extraction,
enumeration and proof checks. `/usr/bin/time -l` recorded 403,243,008
bytes maximum resident set size including file-backed mappings. These
numbers size a replay. They provide no evidence about production
query latency or peak query memory.
