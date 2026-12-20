# Wave 49 · Reconciling the two WDBench archives

The two releases describe **the same set of 1,253,567,798 triples**
under the original HDT field encoding. There are 3,602,161 additional
occurrences in 1,257,169,959 source rows. Every decoded Figshare row
matched an HDT edge and every HDT edge was visited. This check precedes
any term replacement.

[Field comparison](../bench/results/vldb-wave49/lexical.json) ·
[Build, checksums and resources](../bench/results/vldb-wave49/release-check.json) ·
[Comparison code](../bench/vldb/hdt/src/compare.rs)

```mermaid
flowchart TD
  subgraph Before
    A[Figshare rows] --> B[Count physical lines]
    C[Zenodo HDT] --> D[Count stored triples]
    B --> E[Unexplained count difference]
    D --> E
  end
  subgraph After
    F[Original HDT] --> G[Exact field dictionary and ordered edges]
    H[Stream original rows] --> I[Decode escapes and look up all fields]
    G --> I
    I --> J[Find exact edge and mark its position]
    J --> K[Check missing edges, repeats and full coverage]
    K --> L[Separate audit of the 55 substitutions]
  end
```

## Scope

The [ISWC 2022 paper by Angles et al.](https://iswc2022.semanticweb.org/wp-content/uploads/2022/11/978-3-031-19433-7_41.pdf#page=5)
reports the count for direct properties in the June 2021 Wikidata
truthy dump. The [upstream WDBench repository](https://github.com/MillenniumDB/WDBench/tree/6767ee2612ad0cde510c3e2791f4ad7acf7794ab)
links to the [Figshare archive](https://figshare.com/s/50b7544ad6b1f51de060)
of Wikidata truthy direct properties, distributed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). GDD published
[WDBench in HDT v1](https://zenodo.org/records/13741626) in 2024.
The run reads both inputs unchanged. The recorded aggregates contain
no source triples.

The comparison decodes escapes and removes the framing of bracketed
IRIs. Literal lexical bytes, datatype, language case, blank labels and
role all matter. The [source reader](../bench/vldb/hdt/src/source.rs)
checks framing for this release, including ambiguous delimiters. It
deliberately accepts some terms rejected by a strict RDF parser.
It makes no general claim of RDF validity or isomorphism modulo blank
node renaming. Repetitions count extra occurrences after the first
match, regardless of textual escape spelling.

TripleLight's [measured import](perf-vldb-wave48.md) changes 55 invalid
object terms affecting 56 triples. Keep that base labelled
`derived-55-v1`. The [independent incidence and query analysis](perf-vldb-wave64.md)
rules out effects from that mapping for 2,573 of the 2,658 fixed patterns
under its assumptions. This includes all 30 gate patterns. The remaining
85 have no such guarantee. Neither analysis certifies execution,
budget compliance or the full [A3 protocol](eval-plan/PLAN.md).

## Why both directions hold

1. Check the pinned HDT digest and the four dictionary section sizes.
   Read 364,803,889 dictionary entries. A predicate has its own
   namespace even if the same IRI is a node. Reject duplicate entries
   within each namespace. Hashes choose candidates. Equality checks
   compare full bytes, using one prefix slice and one suffix slice.
2. Check strict SPO order, complete subjects and the edge count. Store
   the start of each subject, then a 16-bit predicate rank and a 32-bit
   object code per edge. The 825,288,511 subject-predicate groups do
   not require a separate allocation each.
3. For each decompressed row, resolve the three fields and binary
   search the subject's range. Reject any missing term or edge. A
   one-bit marker at the edge position distinguishes a first occurrence
   from a repeat. There is no probabilistic set-membership decision.
4. Count set bits independently of the running counters. Require the
   registered source count, zero misses, full edge coverage and the
   identity `first occurrences + repeats = source rows`. Check the
   decoded source digest against the recorded receipt to pin byte order
   and multiplicities as well as set equality.

The [resource record](../bench/results/vldb-wave49/release-check.json)
covers the two-thread decompressor and checker pipeline on one GCP
`n2-highmem-4` with four vCPUs, 31 GiB RAM and a 150 GB SSD. The job
had a 27 GiB cgroup limit with swap disabled. It read 156,232,256,541
decompressed bytes without a second copy on disk and took 39 min
53.49 s. GNU time reported 22,699,752 KiB maximum RSS, the largest
process high-water mark in the pipeline. Dictionary lookup
storage reserved 10,935,611,612 bytes. Archive checksum preflight ran
outside the timer. The checker also hashes the opened HDT internally.
This is a one-time provenance cost.

## Reproduce

Obtain `truthy_direct_properties.nt.bz2` and `wdbench.hdt` from the
links above. Set `src` and `hdt` to their paths. Run on a 64-bit host
with enough free RAM and Rust 1.100.0. Use the trusted releases only.
The measured tool revision was `9a783d56`. The integrated tool adds the
comparison syntax to its usage message.

```bash
set -eo pipefail
printf '%s  %s\n' 0239d18eda11a7de05ee525918c1ecc49d92a6a55db0a8d51a87eff37526475e "$src" | sha256sum -c -
printf '%s  %s\n' d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f "$hdt" | sha256sum -c -
m=bench/vldb/hdt/Cargo.toml
cargo test --locked --release --manifest-path "$m"
cargo build --locked --release --manifest-path "$m"
tool=bench/vldb/hdt/target/release/triplelight-import-hdt
lbzip2 -n 2 -dc "$src" | "$tool" --compare-wdbench "$hdt" > lexical.json
cmp lexical.json bench/results/vldb-wave49/lexical.json
```
