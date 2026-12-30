# Reconstructing two exact RDF orders from one image at 1.25 billion triples

Can a shared incidence image recover both predicate-first orders of a real, numbered RDF graph? On the WDBench `derived-55-v1` snapshot, one conversion of **1,253,567,798 triples** produced **8,004,449,712 bytes**. Reading the result in PSO and POS reproduced both V5 streams byte for byte. The conversion starts from an existing sorted PSO index. It does not measure RDF ingestion.

## What the bytes buy

| Numeric files | Bytes | Bytes per triple | Orders checked here |
|---|---:|---:|---|
| V5 PSO and POS | 10,418,465,663 | 8.311 | PSO, POS |
| Segmented object stars | 8,004,449,712 | 6.385 | PSO, POS |
| V5 four-index reference | 23,365,420,672 | 18.639 | PSO, POS |

The closest comparison saves **2,414,015,951 bytes (23.17%)** against the two predicate-first V5 files. The image also occupies 65.74% fewer bytes than all four V5 indexes combined. Those four files additionally support physical SPO and OSP. This test does not replace those access paths or measure all six permutations. Both comparisons exclude the 3,086,177,252-byte dictionary and 170-byte manifest. They compare file lengths, without filesystem allocation or temporary copies.

Across **8,604 predicates**, the image records one subject membership per triple plus 369,686,747 object memberships, one per distinct predicate and object pair. The subject and object sides occupy 7,718,485,232 and 285,207,296 bytes respectively. Frame headers, the directory and footer add just 757,184 bytes. The largest predicate contributes 252,406,041 rows and a 1,876,134,832-byte frame.

Within those two sides, **3,394,426,056 bytes (42.41%)** store navigation, counting the end positions and inverse order columns with their column headers. That makes navigation a larger target for further compression than the outer framing. These bytes support traversal and cannot simply be removed. See the [storage accounting](expected/storage.csv).

```mermaid
flowchart LR
    P[Existing V5 PSO] --> F[Read, verify and hash physical triples]
    F -->|pipe| W[Adaptive ranks for one predicate]
    W --> I[Segmented incidence file]
    I --> S[PSO or POS traversal]
    S --> E[Byte comparison through EOF]
    V[Fresh V5 traversal in the same order] --> E
    I --> C[Independent directory checks]
    I --> D[Extract P106 and P279]
    D --> M[Compare with two-predicate calibration]
```

## Observation boundaries

| Full operation | Wall seconds | Feed peak GB | Segmented process peak GB |
|---|---:|---:|---:|
| Convert existing PSO and publish | 317.320 | 1.236 | 4.451 |
| Compare PSO in lockstep | 293.620 | 1.236 | 3.761 |
| Compare POS in lockstep | 308.424 | 1.236 | 3.760 |
| Validate and report the directory | 89.430 | — | 3.760 |
| Extract the two selected predicates | 0.402 | — | 0.118 |

The conversion sustained **3.950 million triples/s** including startup, V5 reads, checksumming, a blocking pipe, compression and file sync. The input would occupy 30,085,627,152 bytes as an uncompressed numeric file. It went through the pipe. The conversion used the [original segmented writer](../incidence-segments-01/README.md), which can keep packed columns and a serialized copy of the current predicate simultaneously.

The two comparison times include both processes and the comparator. Neither gives an isolated V5 or segmented scan rate. The directory check also decodes packed columns and validates the inverse. Extract starts without cache control after the directory check. For the other stages the collector requested eviction of the input files and checked that none of their pages were resident before launching children. This does not establish cold CPU, filesystem metadata, device or hypervisor caches.

Peak GB means each Linux child's maximum resident set divided by 10⁹. Process maxima can occur at different instants. Each worker inherited a 12 GiB address-space limit. The conversion recorded 31,026 [samples](expected/measurements.csv) of allocated blocks beneath the dedicated temporary directory. Across the five full-graph stages, all 98,654 samples and five final checks recorded zero bytes there. Sampling approximately every 10 ms can miss short-lived files. The persistent image, its staging pathname beside the eventual target and other directories are outside this counter.

Each row is one observation on one Linux boot. The earlier 11,659,405-row P106/P279 conversion checks the feed and the selected bytes at a different scale. Neither scope had a failed or timed-out stage. The build produced [eight manifest warnings](METHODS.md). This study provides no comparison of isolated scan speeds, query performance, HTTP requests, updates, RDF parsing or cache-warm behavior. It has no statistical intervals.

## Evidence and offline replay

The comparator simultaneously read the producer and the segmented traversal in chunks of up to 1 MiB. It checked each chunk for exact equality, required simultaneous EOF, accumulated the length and hashed the equal bytes. Both child exits were required. The two full comparisons cover **60,171,254,304 candidate bytes**. That number counts returned bytes for two orders. It is not a device I/O estimate.

The [stream commitments](expected/matches.csv) link these comparisons to the physical V5 feed. The unordered counters only diagnose mismatches across orders. A separate storage-level pass supplied the [calibration references](calibration.json) for both physical orders of P106 and P279. The two-predicate extraction from the full image matched the calibration extraction. Both checks use the same stock snapshot. They cannot detect an error shared by all source readers.

Use Python 3.12 or 3.14 with its standard library, a POSIX shell, `diff` and either `sha256sum` or `shasum`. From this directory run

```sh
PYTHON=python3.12 sh verify.sh
```

The [replay](replay.py) regenerates the three CSV tables from [receipts](data/receipts.json) and anonymous per-predicate counts. It checks phase coverage, child status, nonresident starts, comparison lengths, output hashes, projection costs, role cardinality and every extent. The [tests](test.py) include corrupted receipts. No large graph or binary is shipped. Offline replay verifies the recorded evidence. It cannot repeat the original byte comparisons without the graph.

## Reproduction on an isolated Linux machine

[The collection instructions](METHODS.md) describe the source variants, external prerequisites, complete command, negative checks and anonymization boundary. A rerun needs both graph and build resources and touches the specified input files' cache residency. It must be kept separate from historical measurements.
