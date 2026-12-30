# One reversible object sequence for two predicate-first orders

On the WDBench `derived-55-v1` graph, replacing two navigation columns with a reversible sequence reduced one segmented numeric image from **8,004,449,712 to 5,710,156,120 bytes**. That saves **2,294,293,592 bytes (28.66%)** over 1,253,567,798 triples. Reopening the new file recovered all rows in both PSO and POS. The two lengths and SHA-256 digests match the [previously verified V5 streams](../incidence-billion-01/expected/matches.csv).

The comparison starts with [the same segmented image](../incidence-billion-01/pins.json) used in the [six-order study](../incidence-six-01/README.md). Only the two predicate-first orders were decoded from the new format here. The result concerns numeric file size and ordered reconstruction. It does not validate RDF parsing, dictionary reconstruction, SPARQL answers, HTTP service, direct joins, or production query performance. No engine defaults change.

## What was stored

| Physical component, bytes | Existing `TLSEG001` | Experimental `TLHELD01` |
|---|---:|---:|
| Subject IDs, object IDs, object run ends | 1,611,725,496 | 1,611,725,496 |
| Frame and singleton headers, directory and footer | 1,376,672 | 1,376,672 |
| Object ordinals, including all fallback frames | 3,127,053,400 | 7,254,944 |
| Inverse positions, including all fallback frames | 3,264,294,144 | 8,773,768 |
| Packet headers | 0 | 132,336 |
| Root bit planes | 0 | 309,301,424 |
| Cold bit planes | 0 | 2,959,563,392 |
| Rank directories | 0 | 809,557,192 |
| Subject-boundary events | 0 | 2,470,896 |
| **Complete numeric file** | **8,004,449,712** | **5,710,156,120** |
| **Bytes per triple** | **6.3853** | **4.5551** |

These are logical file lengths including all internal padding. They exclude the term dictionary, external manifest, filesystem allocation and audit logs. Run ends remain in both files. The earlier [storage breakdown](../incidence-billion-01/expected/storage.csv) grouped those ends with inverse positions. Here the two columns under replacement are the forward object ordinal and inverse position.

Every one of the 8,604 predicates was evaluated. A strict byte gate adopted 8,271 packets covering 1,236,917,886 triples. It copied 258 ties (3,385 triples) and 75 losses (16,646,527 triples) unchanged. The losses would have cost 10,203,208 bytes in total, up to 2,686,352 bytes on one predicate. No frame hit a row or workspace limit. Eight frames with at least 2²⁵ rows provided 1,400,349,328 bytes of the savings. The [breakdown by size](evidence/storage.json) also gives the counterfactual file size under a strict limit of fewer than 2²⁵ rows per candidate.

## Verify locally

Use a 64-bit Linux or macOS host, preinstalled Rust 1.100.0, Python 3.12 or 3.14, and `sha256sum` or `shasum`. The code uses only standard libraries. Run from this directory. A fresh build and synthetic tests require no dataset.

```sh
work=$(mktemp -d)
PYTHON=python3.12 ./verify.sh "$work/build"
```

[verify.sh](verify.sh) checks the package hashes, recomputes the published accounting, builds the standalone Rust tools and exercises [generated fixtures](test.py). The fixture oracle sorts numeric tuples independently in Python. It compares both raw streams for adaptive, all-copy, mixed and workspace-limited policies. The seven-predicate case also checks six hashes captured from the original executable on those same generated inputs. Tests cover full-width identifiers, implicit inverses, ties, losses, narrow and wide rank counters, short streams, altered cuts and events, wrong input and overwrite refusal. Two early fixture errors are retained in [fixtures](evidence/fixtures). The generator initially used nonminimal column widths. An initial allocation estimate omitted fixed descriptors on a small frame. Both are corrected.

For a data-free recheck of the recorded evidence alone, run `python3.12 -IBS -Werror audit.py`. This recomputes the full [frame ledger](evidence/frames.tsv) accounting and reconstructs both historical digest lists from [digests.tsv](evidence/digests.tsv). It checks the historical [commitment](evidence/commitment.sha256) against the pinned SHA-256 `c21ca1747a3edb581e654480ace844223ff9d34a0fc93ad1fe6f2d1fe28cc988`. A ledger check cannot reconstruct a whole-stream SHA-256 from individual hashes. Rechecking the actual file and stream contents requires the next step.

## Replay the full conversion

Supply the immutable 8,004,449,712-byte `TLSEG001` input as `STOCK_SEG`. The [V5 conversion](../incidence-billion-01/README.md) and [direct builder](../incidence-direct-01/README.md) describe two ways to obtain that image. Keep the input separate and reserve 10 GiB of free working disk and at least 8 GiB for the replay processes. Use the build above and a fresh results directory.

```sh
python3.12 -IBS -Werror replay.py "$work/build" "$STOCK_SEG" "$work/full"
```

The [replay driver](replay.py) verifies the source before starting the conversion, compares retained spans bytewise and hashes both archives. A fresh child reopens the closed output and emits two framed streams through a bounded pipe. The driver hashes each predicate and each complete order excluding framing. No raw order file is needed. The driver checks six historical outputs exactly, including all 8,604 frame decisions. Success requires normal exit and `verified.json`. Failed attempts retain intermediate files. A retry needs a fresh destination.

| Checked object | Bytes | SHA-256 |
|---|---:|---|
| Source | 8,004,449,712 | `4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8` |
| Alternate | 5,710,156,120 | `0f14be5e3e7e94631001e8e9541b30a5f78f50f0ad4ca1bac47c50e98ecc3d0e` |
| PSO | 30,085,627,152 | `fec93e51161b4925197b1fc9fb0fdc962d551c2173d9a5f443f31b0303f6d74c` |
| POS | 30,085,627,152 | `53032d0a5983df9afad60b3a86b8bd2de8a0ba64379a280f4c32418b226ce29e` |

See [the method and proof obligations](METHODS.md) for the inversion argument, exact packet formula, resource policy, provenance chain and limitations.
