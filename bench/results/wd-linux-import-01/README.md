# Linux WDBench import and verification

This run built the mapped graph used by the HTTP and Rust workers.
It used revision `e7110ab72614d89283e0318f4a3519232be670b6` on
x86-64 Linux, eight available CPUs, four Rayon threads, one index
worker and separate 12 GiB cgroup v2 scopes with no swap. The input
is the [WDBench HDT](https://doi.org/10.5281/zenodo.13741626) under
the repository's [55-object mapping](../../vldb/wdbench/variant.json).
The six stored files contain **1,253,567,798 triples**. The mapping
affects 56 triples. The graph identity, revisions and file digests
are in the [receipt](baseline.json.gz).

## Recompute the measurements

Run from the repository root with Python 3.11 or newer.

```sh
python3 -B bench/vldb/wdbench/linux_stage_pack.py \
  bench/results/wd-linux-import-01/baseline.json.gz --check \
  --sha256 ee223f88e1d9c1b535daf06c45cc22025bf3ee67af19439cad1c14112218ff1c
```

The [collection guide](../../vldb/wdbench/linux_stage.md) lists the
private inputs needed for an independent rerun. This receipt contains
7,109 build and 1,200 verification observations. Replay checks the file
inventory, timelines and graph commitments and computes the statistics
without a database process. It cannot substitute for reproducing the
operations on the original HDT.

| Measurement | Build | Deep verification |
| --- | ---: | ---: |
| Wall seconds | 1,787.278381 | 299.847621 |
| Child CPU seconds | 1,849.856158 | 421.918485 |
| Child maximum RSS in bytes | 2,976,681,984 | 1,271,861,248 |
| Cgroup peak in bytes | 12,884,901,888 | 12,884,901,888 |
| Cgroup OOM kills | 0 | 0 |
| Sampled peak bytes in named working files | 56,353,070,458 | 0 |
| Sampled named temporary bytes at peak | 38,439,225,724 | 0 |
| Cumulative output bytes from resource usage | 219,132,383,232 | 7,716,474,880 |

Ingestion averaged **701,384 triples/s**. The final store occupied
**26,451,598,094 logical bytes**, or **21.1011 bytes/triple**. This
includes the dictionary, manifest and four indexes. It excludes input,
scratch and separate benchmark logs. The store does not have persisted
statistics or the experimental value-ID directory. The two scopes both
reached the cgroup limit including file cache. Process RSS alone understates
that pressure. Cgroup I/O counters were unavailable.

File measurements sample the namespace every 250 ms. Short-lived or
unlinked storage may be missing. The verifier unlinks scratch while it is
open. Its two named-file zeroes leave **peak scratch unknown**. The
cumulative output count cannot determine simultaneous disk occupancy.
The collector now has optional open-file sampling for subsequent runs.
This archive provides one baseline build without error bars or a treatment
comparison.

The deterministic ordered projection contains 100,000,000 fixed-size
SPO rows, with SHA-256
`722baf6b505e0d254ddd8a7bb37527e0cc46cc83adea6928734679b9511b381c`.
It is the input to separate relation tests. Those tests bypass RDF parsing,
the term dictionary and SPARQL planning.
