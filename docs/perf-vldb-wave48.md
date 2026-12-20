# Wave 48 · A dictionary-coded path to a billion-triple snapshot

One external build imported 1,253,567,798 triples from the
[Zenodo WDBench HDT](https://doi.org/10.5281/zenodo.13741626) into a
four-order TripleLight base. The measured graph is `derived-55-v1`.
The [ledger](../bench/vldb/wdbench/variant.json) records 55 changed
terms. These results describe capacity, space and one verification
run. No engine speed ratio or equivalence to the registered A3 input
follows from them.

## Translate source codes once

```mermaid
flowchart TD
  subgraph Before
    A[Graph with source term codes] --> B[Expand triples to text]
    B --> C[Parse and assign local references]
    C --> D[Sort terms and resolve references]
  end
  subgraph After
    E[Read encoded dictionary blocks] --> F[Canonical terms and source translation]
    G[Read bitmaps and packed IDs] --> H[Translate three codes per edge]
    F --> H
    D --> I[External permutation builder]
    H --> I
    I --> J[Verified immutable snapshot]
  end
```

The general storage interface accepts term and edge iterators. It
checks code use, RDF roles and range, even when equal terms have
different source codes. The benchmark adapter alone understands HDT.
It retains the active dictionary section's offsets and a decoded block,
then reuses the reader for adjacency bitmaps and predicates. Object IDs
arrive in batches of at most 16,384. Translation uses eight bytes
and one usage bit per source code. Other buffers and edge sorting need
additional memory. The method avoids constructing an HDT reverse index
or an expanded N-Triples file on the way to the base.

The source contains 33,580,954 shared terms, 58,917,669 subject-only
terms, 8,604 predicate terms and 272,296,662 object-only terms.
These total 364,803,889 role codes. Different roles can still identify
the same RDF term. There are 825,288,511 subject-predicate groups.

## Measured costs

Ubuntu Linux x86-64, n2-highmem-4, SSD, Rust 1.100.0 release, four
Rayon threads, one index worker. The machine held the 13,455,782,866
byte source locally. The import timer includes the explicit variant
hash check. Download and subsequent deep verification are separate.

| Operation | Wall | User CPU seconds | System CPU seconds | Peak RSS KiB |
|---|---:|---:|---:|---:|
| HDT import, `093305c9` | 36m 09.78s | 1,835.73 | 229.50 | 7,501,892 |
| Deep check with scratch, `aa240c8a` | 10m 44.36s | 835.41 | 58.25 | 1,196,252 |

The CLI used a 128 MiB decoded cache target for verification. The
[receipt](../bench/results/vldb-wave48/import.json) gives all six
file lengths and the source, mapping, executable and manifest digests.
The store occupies 26,451,598,094 bytes, or 21.10 bytes per triple,
including the dictionary, SPO, OSP, PSO, POS and manifest. A separate
two-worker build on arm64 produced the same manifest digest and file
lengths. This cross-check does not compare timings between machines.

## Reproduce and scope the claim

Follow the [adapter instructions](../bench/vldb/hdt/README.md). The
strict adapter rejects the source. The pinned flag explicitly remaps
one language tag and 54 object IRIs. Every substitution uses a reserved
identity checked against the source dictionary. The input SHA-256 and
dictionary dimensions must match. A normal external build has no such
exception. Keep both the mapping and graph identity in the query
receipts. See [query sensitivity](../bench/vldb/wdbench/sensitivity.md)
for how these edits can affect evaluation.

The published integration also contains the subsequent private
staging range changes from [Wave 47](perf-vldb-wave47.md). Reproduce
the measured import and verification with the exact revisions in the
receipt. The adapter remains a separate binary for trusted benchmark
input. Its lockfile pins the HDT dependency.
