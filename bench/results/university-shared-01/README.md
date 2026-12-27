# Shared subject partitions on a synthetic university graph

One complete graph, **9,720,000 distinct triples**, eight predicates and 3,697,111 term identities. The repository calls its custom generator `gen_lubm`. It fixes populations, links and lexical patterns by arithmetic rules. This is a repository-generated graph. It was created without the LUBM UBA generator. The experiment evaluates a standalone immutable rank index. It makes no LUBM query-compliance, inference, throughput or update claim.

**How much does the final step save?** Independent compressed pages occupy 11,368,813 bytes. With separate role groups the index occupies 1,182,147 bytes. Sharing the subject support across these groups removes another **21,313 bytes** (1.80% of the grouped index). The full reduction versus pages is 89.79% for the index and 39.33% when charging the same term dictionary and rank map to both sides. The regularity of this discovery graph is central to the result.

![Five layouts with an identical dictionary and rank map. The exact byte counts follow.](comparison.svg)

| Layout | Serialized index | Retained index | Serialized index + dictionary + lift |
|---|---:|---:|---:|
| Independent pages | 11,368,813 | 11,402,425 | 25,954,315 |
| Unit mappings and compatible pairs | 7,803,311 | 8,066,963 | 22,388,813 |
| Standalone per predicate | 3,702,215 | 5,266,547 | 18,287,717 |
| Separate groups and pairs | 1,182,147 | 1,695,967 | 15,767,649 |
| Shared support | **1,160,834** | **1,654,266** | **15,746,336** |

All figures are bytes. The independent pages use separate predicate–subject–object (PSO) and predicate–object–subject (POS) projections with indexed 256-key zstd blocks. Every layout supplies six logical orders by ordered merge. No layout pays for additional global permutations. Retained index size counts reader data structures and their allocated capacities. Construction memory has a wider scope.

## Does sharing also speed up the reader?

The [paired reader experiment](timing/README.md) timed four layouts over the same
4,542 requests. The median shared-to-grouped batch ratio was 0.9664. All eight
blocks favored shared support, but the reduction fell short of the required 5%.
Independent pages lost on total batch time and won on warm short scan totals in
each of the six orders. The [15 missed checks](timing/README.md#which-requests-missed-the-limits)
against pages and the missed margin against groups keep both decisions on hold.

## Replay the arithmetic

Check the digest of `SHA256SUMS` against the independently published release digest before trusting files or running code. The revision in `lineage.json` identifies the historical importer. B133 is the internal name of the index prototype. Run the following commands from the package directory with Python 3.10 or newer. Linux users can use `sha256sum` in place of `shasum -a 256`.

```sh
shasum -a 256 SHA256SUMS
shasum -a 256 -c SHA256SUMS
python3 -IB account.py
python3 -IB test_replay.py
python3 -IB figure.py --check
```

The arithmetic replay reads the sealed price records, checks both byte limits, solves a disjoint cover independently for every layout and reconciles all components, planner vectors and the instrumented process report. It includes a separate counterfactual with 64 reordered ranks. These checks require only the Python standard library. They establish internal consistency. The native check regenerates the ranks, compressed inputs and physical index files.

## Rebuild the physical images

Use an unprivileged account on a trusted 64-bit little-endian machine. The reference system used Apple Silicon, Python 3.14.3 with `compression.zstd` 1.5.7, rustc 1.100.0 and a local static libzstd 1.5.7. Review the sources and use preinstalled trusted tools. The runner invokes rustc directly with edition 2024, one code generation unit, integer overflow checks, optimization level 3 and warnings denied. It runs one child at a time, with one thread for the tests. The package requires no network, Cargo, project checkout or running engine.

Set `ZSTD_LIB` to a trusted directory containing `libzstd.a`. The reference archive digest is in `lineage.json`. If a trusted local build has a different digest, pass `--zstd-sha256` with an independently authenticated SHA-256 for that build. The runner checks the library version, emitted bytes and full trace. Toolchain, platform or allocation differences may cause a trace mismatch even when the index bytes agree.

Set `WORK` to an existing private writable parent outside the package. Set both variables before running the commands. Use a fresh child name per invocation. Keep outputs private. The runner saves logs, exit codes and generated IDs. It stops on a mismatch or an unexpected diagnostic and refuses to reuse a target. Allow space for the compiler, temporary files and images. Check the process peaks below before selecting a host.

```sh
python3 -IB native.py --out "${WORK:?set WORK}/small" --zstd-lib "${ZSTD_LIB:?set ZSTD_LIB}"
python3 -IB native.py --out "${WORK:?set WORK}/main" --zstd-lib "${ZSTD_LIB:?set ZSTD_LIB}" --full
python3 -IB images.py "${WORK:?set WORK}/main"
```

The small case exercises 85,000 triples. The full run reconstructs the original dense and native integer projections, the rank lift, all 16 compressed streams and six layouts. The last two images select the same bytes through different candidate catalogues. The primary shared index SHA-256 is `a96265260256d41f27ae838122d31e19ed779c8a1969f7156b0a8810ab40f3c7`.

The optional sensitivity test rotates 64 labels after regenerating the primary input. It reprices the affected pages and charges an additional 528-byte inverse map.

```sh
python3 -IB native.py --out "${WORK:?set WORK}/rotation" --zstd-lib "${ZSTD_LIB:?set ZSTD_LIB}" --full --rotate
python3 -IB images.py "${WORK:?set WORK}/rotation"
```

`images.py` parses the physical directories, checks component offsets, matches every retained page stream to its digest, measures the shared hierarchy and nested pair, verifies the lift against the original ordered rank-map digest and compares the planner transcript with the arithmetic inputs. It accepts only full profiles. Its scope is physical byte accounting and identity. The Rust reader supplies semantic checks.

## Validation and memory boundary

The original one-worker validation reproduced the primary graph and checked
the existing rotated images. A second validation rebuilt both the
[primary](validation/main.json) and [rotated](validation/rotation.json)
cases from the published source. Each passed seven native tests. All twelve
serialized images and both planner transcripts matched their historical digests.
The independent byte audit checked the component sizes, page streams and rank maps.
The two intermediate prices that isolate repair from sharing on the rotated
input are [catalogue calculations](METHOD.md#what-does-sharing-alone-remove).

The original validation’s generator child reached **346,636,288 bytes** of peak resident set size. The separate Rust process reached **409,124,864 bytes** while building, writing, reopening and checking all layouts and both planners. These per-process high-water marks come from `wait4` on macOS. They exclude compilation and the original text import. The phases ran sequentially, so adding their peaks would misstate memory demand. The Rust figure includes verification and cannot isolate any one layout. RSS varies by host.

The rank generator constructs identities directly. It recreates the integer graph exactly. The unchanged 14,585,454-byte dictionary is a measured historical input whose digest and provenance are included. The package omits the dictionary and original text. It verifies the arithmetic of the common charge and reproduces the 48-byte lift. Independent certification of the original lexical import requires the corresponding source material.

[Method and evidence](METHOD.md) covers the detector, representation, access operations, counterexamples, source lineage and memory accounting.
