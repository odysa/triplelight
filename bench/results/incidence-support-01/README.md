# Can subject and object access share a predicate map?

**Sharing the key directory saved space. Combining the two predicate lists cost more overall.** On 1,253,567,798 triples, two independent adaptive support maps were priced at 1,567,167,835 bytes. The joint differential model added 59,262,719 bytes. Even though 33,580,954 keys appeared in both roles, only 1.174% of all role incidences could disappear by merging identical key–predicate pairs.

This is an ordered support census on immutable numeric images. The six full decoder runs are measured. The large support-map sizes are calculated from the observed lists. No full support file was produced, and no query or ingestion speed follows from these figures.

## What the two readers agree on

A reader given a subject or object must discover which predicate frames could contain a match. Call the key and predicate together an **incidence**. Its degree is the number of triples at that key with that predicate and role. A support list names the predicates, which can restrict where a query looks. It does not reveal the other endpoint of a triple. Matching these projections leaves reconstruction of neighbors and arbitrary three-column orderings untested.

The [source companion](../incidence-support-source-01/README.md) supplies independent readers. SEG uses a heap to merge per-predicate streams. Coarse merges ordered compressed axes, accumulating subject runs and differencing object posting ends. Both use the same numeric identifiers and emit increasing unsigned key, then predicate, in little-endian records. One-role records have two 64-bit identifiers. Dual records add two 32-bit degrees, with zero indicating absence in that role.

| Mode | Records per reader | Bytes per reader | Matched 96 MiB prefixes | Final partial bytes |
|---|---:|---:|---:|---:|
| Subject | 825,288,511 | 13,204,616,176 | 131 | 17,724,400 |
| Object | 369,686,747 | 5,914,987,952 | 58 | 76,516,784 |
| Dual | 1,180,945,810 | 28,342,699,440 | 281 | 56,313,264 |

Each pair agreed on length, **all 470 cumulative prefix comparisons** across modes, and the final SHA-256 including the tail. [Stream receipts](streams.tsv) charge both readers, totaling 94,924,607,136 bytes of discarded full output. The larger dual wire carries degrees. Its length is unsuitable as a stored index estimate.

Before the large trial, the same binaries matched an independent miniature with 77 predicates and 5,804 triples. All six small streams matched their registered bytes by length and SHA-256. Four malformed inputs for each reader produced the expected error, exit one and zero output. [Worker charges](workers.tsv) include these eight refusals. The [historical reference](evidence/reference.json) supplies independent marginal counts from a previously validated six-order census.

## Where sharing is possible

| Population | Subject | Object |
|---|---:|---:|
| Distinct keys | 92,498,623 | 305,877,616 |
| Keys carrying multiple labels | 86,282,256 | 27,189,902 |
| Triples on those keys | 1,247,334,109 | 540,114,549 |
| Incidences of degree one | 750,933,077 | 330,650,617 |
| Maximum labels per key | 381 | 716 |
| Consecutive identical predicate lists | 13,806,629 | 242,500,670 |

The [population](population.tsv) and [fanout](fanout.tsv) tables show two different opportunities. Reuse along the object axis is frequent. About 79.28% of consecutive object lists are equal. This includes one-label runs and says nothing about the number of distinct lists. The bounded codebook admits selected lists of length two through sixteen and records only 2,360,541 exact repeat hits on that side.

Sharing across roles at the same key is much rarer. Of 364,795,285 distinct endpoints, 33,580,954 appear on both sides. Their overlap contains 14,029,448 common incidences. Only 3,494 keys have identical nonempty lists in both roles. At least 19,551,506 shared keys have disjoint lists. Equal lists can account for at most 525,126 common incidences. See the [arithmetic and proofs](BOUNDS.md) and [complete bounds](sharing.tsv).

The two views also answer different questions for joins. A fanout of one says a key has one predicate. Its single posting can still carry millions of triples. [Degree bounds](join_bounds.tsv) use the observed unit counts and historical maxima to bound bag multiplicity. For a two-edge path repeating one predicate the range is 14,029,448 to 7,018,890,724,245 bindings. Support overlap alone is too weak to predict this work.

## Storage choices and negative results

The existing numeric Coarse image is 4,814,939,928 bytes. It remains necessary for the underlying graph. Every [modeled support file](charges.tsv) adds its own header, predicate roster, page directory, key gaps, segment directory and byte-padded list data. Pages hold 64 keys at most. The [combined prices](layouts.tsv) exclude dictionary storage, original input, filesystem allocation, temporary workspace, external seals and caches. They are numeric bytes per input triple.

| Model | Added bytes | Coarse plus model, B/triple | Capability |
|---|---:|---:|---|
| Fixed | 2,382,665,260 | 5.742 | Ordinals with length codes |
| Gap | 2,983,289,959 | 6.221 | Positive ordinal gaps |
| Adaptive | 1,567,167,835 | 5.091 | Per-list choice of representation |
| Book | 1,547,043,621 | 5.075 | Adaptive with a 4,096-slot codebook |
| Degree | 1,727,794,746 | 5.219 | Counts for each incidence |
| Locator | 5,063,060,338 | 7.880 | Direct per-incidence offsets |
| Tile | 2,021,422,715 | 5.454 | First offsets within each page |
| Drop8 | 1,145,852,763 | 4.755 | Additional membership probes required |
| Joint separate | 1,631,893,621 | 5.143 | Shared keys with explicit role lists |
| Joint edit | 1,626,430,554 | 5.138 | Differential lists when cheaper |

- **Sharing has a cost.** The [component ledger](components.tsv) shows 26,243,336 bytes saved in headers, tables, directories and key storage by the explicit joint design. Two role bits on every union key increased padded payload by 90,969,122 bytes. Encoding one list and its symmetric difference when advantageous saved another 5,463,067 bytes versus the explicit joint design. It left the differential file 3.78% larger than independent adaptive files. These results apply to the tested layout rules. No later physical implementation is included.
- **Location is expensive.** A direct location for every incidence pushes Coarse plus locator to 9,878,000,266 bytes, above the 8,004,449,712-byte SEG input. Tile stores the first location per predicate in a page. Subsequent object ranks advance by one and subject offsets advance by whole run lengths. This trades storage for decoding earlier rows of the page.
- **Omission changes the work.** [Drop8](drop8.tsv) removes 322,805,887 subject and 185,947,814 object incidences from explicit maps. Each lookup must consider up to eight additional predicate frames in its role, even when the residual key is absent. Subject rank uses triple count. Object rank uses distinct object count. The two lists need not coincide. Even if a common eight labels attained both role ceilings, [at least 389,760,952 role incidences](label_caps.tsv) would remain. No latency comparison was run.
- **A small fixture can reverse a conclusion.** The miniature's joint edit model costs 6,262 bytes versus 8,402 for separate adaptive files. Its codebook overhead also makes the book model larger than adaptive. The full census reverses both orderings. Gap alone loses to fixed on the full data.

## Measured costs

The reader order was SEG then Coarse for each of S, O and dual. Timing spans launch, generation, pipe backpressure, hashing and wait. Coarse also accumulates the layout profiles. Its raw wall times were higher in all three modes. The two workers have different jobs, and there is only one run per mode and reader.

| Reader | Subject seconds | Object seconds | Dual seconds | Total seconds | Maximum child RSS, bytes |
|---|---:|---:|---:|---:|---:|
| SEG | 52.814 | 16.474 | 76.752 | 146.040 | 68,812,800 |
| Coarse | 55.211 | 25.830 | 100.988 | 182.029 | 1,655,373,824 |

[Resource totals](resources.tsv) distinguish child costs from supervisor costs. RSS includes mapped pages. The supervisor figure is a lifetime high-water mark to date. Neither is interchangeable with the SEG reader's explicit heap model. The supervisor also charged hashing and I/O. The preflight and final image checks read 25,638,779,280 additional bytes outside the worker clocks and affect cache state. The study used a 3 MiB streaming buffer plus Python buffering. It establishes no cold-cache result or temporary-disk peak.

## Independent public replay

The [miniature](evidence/mini.sha256) and [full](evidence/real.sha256) acquisition inventories have SHA-256 digests `2d4ceb66b03826b8ef2bc23dde5953bf8416cdcdec238ea511dc04424892783c` and `71da3c0ab521da0d318665a8badd223bdf7320e14e1f691bb82e28565e414707`. These original inventories identify unavailable items as well as released material. The outer SHA256SUMS file covers this public release.

Run from this directory with Python 3.12 or 3.14 and only the standard library.

~~~sh
shasum -a 256 -c SHA256SUMS
PYTHON=python3.12 ./verify.sh
python3.14 -IBS -Werror verify.py
~~~

Add `--rebuild FRESH_DIRECTORY` to write recomputed tables outside this package. The checks do not access graphs, query sources or native binaries.

1. The public projection stores a single stream receipt per mode and stage. The [independent verifier](receipts.py) combines it with each worker's own charges and reconstructs both original receipt digests. The checks cover every prefix, byte count and final digest for all twelve successful workers. The same process covers the eight rejected fixtures. All six SEG aggregate reports are rebuilt verbatim.
2. The [arithmetic audit](prices.py) checks the two role populations against the historical projection, fanout histograms, header and page charges, fixed ordinal bit lengths, table costs, locator bounds, dual flags and total file lengths. [Tests](tests.py) also exercise invalid receipts and impossible model charges.
3. The private ordered streams are absent. Public replay validates recorded commitments and aggregate consistency. It cannot regenerate the bytes, reconstruct individual endpoint lists or independently reprice every adaptive row.

The [optional projection checker](project.py) accepts the two original sealed stage folders. It verifies the six unredacted Coarse reports, including tag extrema, against their recorded digests before suppressing those extrema. It checks both original stage summaries, then compares the compact projection byte for byte. The checker reads only metadata. Fresh runs have different resource measurements and seals. Use the [source package](../incidence-support-source-01/README.md) for a new acquisition.

~~~sh
python3.12 -IBS -Werror project.py "$MINI_STAGE" "$REAL_STAGE" evidence/reference.json
~~~
