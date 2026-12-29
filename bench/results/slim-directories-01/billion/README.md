# Slim frame directories on 1,253,567,798 WDBench triples

**The compact image saved 385,256,902 logical bytes (1.4565%).** All six reconstructed V5 file digests matched the historical reference. The new image retained the dictionary and all four index orders. It occupied **26,066,341,192 bytes, or 20.7937 bytes per triple**. Native verification passed.

This package records one revision 5 import with the offsets layout. Its observed rate was **637,374 triples/s**, below the historical Linux observation of 701,384 triples/s. The runs used different revisions and sampling protocols, with no paired control. The evidence establishes a storage result. Ingestion effects, query benefits and default enablement remain open.

## Check the packet

Run in this directory using CPython 3.12 with its standard library. The detached replay requires no engine, HDT, network or compilation.

```sh
python3.12 -IBS -Werror replay.py
python3.12 -IBS -Werror tests.py -v
```

When installed at `bench/results/slim-directories-01/billion/`, add `--installed` to the first command to check the [source packet](../source/README.md), [historical Linux receipt](../../wd-linux-import-01/README.md) and [mapping ledger](../../../vldb/wdbench/variant.json). Use `--json` for the [full recalculated report](summary.json). See [reproduction and normalization](REPRODUCE.md) for independent reruns.

## What changed on disk

The [registered prediction](receipts/protocol.md) was 26,066,341,192 logical bytes. It matched the measured six-file total exactly. The denominator is the distinct triple count of **derived-55-v1**, a mapped variant of the [WDBench HDT](https://doi.org/10.5281/zenodo.13741626). One language-tag replacement and 54 IRI substitutions affect 56 triples. No triples were dropped. Results pertain to the mapped graph.

| Member | Historical V5 bytes | Compact bytes | Saved bytes |
| --- | ---: | ---: | ---: |
| Manifest | 170 | 170 | 0 |
| Unified dictionary | 3,086,177,252 | 3,086,177,252 | 0 |
| SPO | 7,716,328,826 | 7,623,290,578 | 93,038,248 |
| PSO | 5,695,211,725 | 5,602,173,477 | 93,038,248 |
| POS | 4,723,253,938 | 4,617,111,780 | 106,142,158 |
| OSP | 5,230,626,183 | 5,137,587,935 | 93,038,248 |
| **Total** | **26,451,598,094** | **26,066,341,192** | **385,256,902** |

Historical V5 used 21.1011 logical bytes per triple. File allocation for the compact image was 26,066,374,656 bytes. Neither measure includes input data, scratch, benchmark logs or directory blocks. [The inventory](files.tsv) gives allocated sizes and all candidate, reconstructed and reference SHA-256 digests.

Each order has 4,896,750 frames of up to 256 triples. The last has 54 triples. The 24-byte header, payload length and 32-byte footer leave the directory as the only source of the size difference.

1. The old directory uses 36 bytes per frame. A literal entry needs 17 bytes for three packed terms, a checksum and a width byte. Two additional bytes record the last frame length. This saves `4 × (19 × 4,896,750 − 2) = 372,152,992` bytes across the four orders.
2. The POS directory omits eight bytes on each of 1,673,330 repeated predicate–object fences, saving 13,386,640 more bytes.
3. Two one-byte boundary counters per maximal run cost `2 × 141,365 = 282,730` bytes. The net gain beyond literal packing is 13,103,910 bytes.

The four directories fell from 705,132,000 to 319,875,098 bytes, a **54.64%** reduction. Literal packing accounts for **96.60%** of the complete image savings. This decomposition uses the physical encoding. There were no separate timed literal-only or repeat-only imports in the protocol.

## Correctness and scope

After native verification, an independent Python reader streamed the candidate payloads, expanded each compact directory into the V5 representation, recomputed its original footer and rebuilt the V5 manifest. All six full-file hashes matched, including the unchanged dictionary. The reader checked 282,730 POS boundary transitions. The resulting intervals cover 459,855,942 triples (36.68% of rows). The smallest and largest such postings contain 257 and 37,280,216 rows.

Coverage counts describe the image. They give no query hit rate. The offline packet reconstructs both 170-byte manifests and checks recorded digests and lengths. Rehashing the full files requires a physical rerun. No SPARQL or HTTP requests were part of this import study. The neighboring [historical](../historical/README.md) and [revision 5](../revision5/README.md) query pilots used a different, synthetic graph.

## Time, memory and scratch

| Observation | Build | Deep verification |
| --- | ---: | ---: |
| Wall seconds | 1,966.770744 | 317.365314 |
| Child CPU seconds | 2,026.570049 | 453.935817 |
| Cgroup CPU seconds | 2,069.238684 | 457.162828 |
| Child maximum RSS, `wait4` bytes | 2,974,126,080 | 1,160,097,792 |
| Largest sampled `VmRSS`, bytes | 2,974,928,896 | 1,160,376,320 |
| Cgroup memory peak, bytes | 12,884,901,888 | 12,884,901,888 |
| Cgroup `memory.events max` increments | 113,359 | 4,950 |
| OOM kills | 0 | 0 |
| Sampled scratch peak, logical bytes | 38,439,225,724 | 2,019,248,328 |
| Sampled scratch peak, allocated bytes | 38,439,276,544 | 2,019,254,272 |
| Sampled working total peak, logical bytes | 56,063,728,386 | 2,019,248,328 |
| Sampled working total peak, allocated bytes | 56,063,795,200 | 2,019,254,272 |
| Cumulative child output, block-accounted bytes | 218,747,179,008 | 7,716,474,880 |
| Disk samples at nominal 100 ms | 19,625 | 3,167 |
| Largest sampling gap, ms | 100.603 | 100.383 |

The Linux worker had eight visible CPUs, one index worker and four Rayon threads. Each native stage ran in a separate 12 GiB cgroup with swap disabled. Both reached that memory limit including file cache. The two independent RSS counters differ slightly, so both are retained. Cgroup I/O statistics were unavailable. The importer hashes and rewinds the input inside its measured interval. The controller requested no global cache flush or additional prehash. Initial cache residency is unknown. The import rate divides graph rows by build wall time alone.

**Scratch and total peaks occurred at different instants.** At build sample 3,382 all 38,439,276,544 allocated bytes were scratch. At sample 19,580, output accounted for 25,978,134,528 bytes and concurrent scratch for 30,085,660,672 bytes. Verification sampled the separate verifier work area. Its input image remained on disk outside that sum. All observed verifier scratch was unlinked, visible through the process descriptors in 2,334 samples. A named-file-only measurement would report zero.

Four files or descriptors disappeared during build scans. Descriptor access was available throughout. Scans are non-atomic, can miss short-lived files and exclude other processes and off-device storage. The sampled totals cannot establish a hard disk bound. The separate recovery wrapper recorded a cgroup peak of 11,673,305,088 bytes. Its child CPU, RSS and elapsed time were outside the acquisition measurements.

## Outcomes and earlier failures

Build, native verification and reconstruction each returned zero on the recorded attempt. No timeout, retry or digest mismatch was recorded. The [earlier mirror attempt](../../hdt-mirror-v1/attempt-01/failure.json) remains a failed receipt despite import exit zero because final process I/O was missing. Its [failure record](collector/archive.json) is separate from the successful historical Linux reference and this campaign. The reference sampled named files every 250 ms and lacked open-unlinked accounting. Its verifier scratch peak remains unknown.
