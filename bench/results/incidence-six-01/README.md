# Six sorted RDF streams from one segmented image

One 8,004,449,712-byte image emitted all six numeric orders of the **1,253,567,798-triple** `derived-55-v1` graph. Four streams matched their references byte for byte through simultaneous EOF. PSO and POS matched the lengths and SHA-256 digests of earlier verified V5 streams. All six checks completed and all twelve workers exited successfully. The [stream table](data/streams.csv) records the commitments and comparison methods.

The [previous conversion](../incidence-billion-01/README.md) stored one object-centered frame for each of 8,604 predicates. The image takes **6.385 bytes per triple**, 65.74% less space than the four [original V5 tuple indexes](../incidence-billion-01/expected/storage.csv) combined. Both sizes exclude the dictionary. The new result establishes six-order full-scan coverage from those same bytes. We did not measure a six-index baseline.

## How the orders were checked

Each row contains three little-endian unsigned 64-bit IDs from the [same dictionary](../incidence-billion-01/feed/graph.json). Each worker checked strict numeric lexicographic order before serialization. Each completed stream contained 30,085,627,152 bytes.

| Output | Reference | Check in this run |
|---|---|---|
| SPO | Direct V5 SPO | Bytewise |
| OSP | Direct V5 OSP | Bytewise |
| SOP | V5 SPO with swapped tails sorted within each subject | Bytewise |
| OPS | V5 OSP with swapped tails sorted within each object | Bytewise |
| PSO | [Earlier verified V5 PSO](../incidence-billion-01/expected/matches.csv) | Length and SHA-256 |
| POS | [Earlier verified V5 POS](../incidence-billion-01/expected/matches.csv) | Length and SHA-256 |

The four live comparisons covered 120,342,508,608 candidate bytes. The two digest checks covered another 60,171,254,304. The earlier study compared PSO and POS bytewise against the V5 reader using a decoder that retained one predicate at a time.

```mermaid
flowchart LR
  I[One segmented image] --> V[Validate and retain packed columns]
  V --> D[One predicate cursor for PSO and POS]
  V --> Q[Radix merge across predicates]
  Q --> C[Lockstep byte comparison]
  S[V5 SPO and OSP] --> C
  S --> T[Swap and sort tails within each key]
  T --> C
  D --> H[Length and SHA-256 check]
  P[Published V5 PSO and POS digests] --> H
```

## Costs and regressions

**The general reader uses more memory for predicate-first scans.** It loads all packed predicates even when it needs only one cursor. The largest [reader peak RSS](data/reader.csv) was 8,011,943,936 bytes, about 7.46 GiB. Cold opening and validation took 85.60–88.83 seconds across the six launches, before emitting a row. These results favor retaining the specialized decoder for sequential PSO and POS scans under memory pressure.

| Order | Earlier one-predicate reader peak RSS | Whole-image reader peak RSS | Ratio |
|---|---:|---:|---:|
| PSO | 3,760,504,832 B | 8,011,722,752 B | 2.13× |
| POS | 3,760,422,912 B | 8,011,653,120 B | 2.13× |

The [earlier reader](../incidence-billion-01/expected/measurements.csv) ran alongside a live V5 feed. These are observed process peaks from different comparison pipelines. One launch per order cannot establish an isolated latency comparison or speedup.

**Shared keys still create merge work.** For SOP, 1,247,334,109 rows (99.50%) passed through the secondary merge because their subjects appeared in multiple predicates. For OSP the corresponding count was 540,114,549 (43.09%). These counts come from [queue counters and the predicate census](METHODS.md#reference-argument-and-consistency-checks). Reducing stored copies leaves this execution cost in place.

**Directory sampling missed a real spill.** The independent OPS reference sorter wrote 596,487,456 bytes of unlinked temporary payload for one 37,280,466-row object group. The SOP sorter wrote none. All 234,736 directory samples across the run reported zero visible scratch bytes. The [per-worker table](data/resources.csv) records spill counters separately from peak RSS.

## Replay and scope

Use Python 3.12 or 3.14, `shasum` and the sibling [incidence-billion-01](../incidence-billion-01/README.md) package. Offline replay requires no database, Rust compiler or network.

```sh
PYTHON=python3.12 sh verify.sh
PYTHON=python3.14 sh verify.sh
```

Replay checks the [recorded evidence](data/receipts.json), regenerates the tables and reconstructs the manifest for all 86 archive members. The [protocol](METHODS.md) explains archive verification, source restoration and independent replication on Linux. Reading the original graph is required to recompute all streams.

The result depends on the V5 reader, its ID assignment and the recorded comparison. It covers full numeric scans on a single immutable snapshot. It leaves random seeks, SPARQL execution, term decoding, updates, ingestion and comparisons with other engines untested.
