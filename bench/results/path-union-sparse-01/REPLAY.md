# Methods, evidence and limits

## Offline verification

`sh verify.sh python3.14` checks the root manifest, runs the three test suites and recomputes all tables. Use `python3.14 -IBS -Werror verify.py --output "$NEW_DIRECTORY"` to write those tables to a fresh directory. No binary, network service or third-party library is required. The [frozen acquisition controller](evidence/producer/README.md) documents fresh measurements. Its template text describes an unbound kit. The supplied copy already has the measured [source](evidence/producer/SOURCE.sha256) and [patch](evidence/producer/PATCH.sha256) bindings.

The study used stock revision `c70db09a0247c7dffbc7c144d10b157cda04bc6e` and the sparse cumulative patch `4f31daf7f354229c852ee4994a7923cf1d2b93248f67baf3a9171c47c3d8a935`. The digest of the 20-file changed-source list is `56aed4f22553ad77f81120b6d0099081433c3abaaa80aa86405f8151cc0dfbe3`. Executable digests agree across registrations. A digest does not prove which source produced a binary.

[PRE01](evidence/PRE01) and [PRE02](evidence/PRE02) identify the original registrations. [VERIFIED01](evidence/VERIFIED01) and [VERIFIED02](evidence/VERIFIED02) bind the final summaries, raw answer archives and original replay digests. Their entries for withheld records are commitments only. The public [main index](evidence/matrix01/registration.json) and [stress index](evidence/matrix02/registration.json) retain plan and executable hashes with symbolic binary paths.

The [private-input extractor](extract.py) checked both original manifest chains, recomputed the original producer reports and regenerated the released answer packets. The public verifier checks the 420 worker assignments, graph and query commitments, status, traces, response bytes and typed answers. It reconstructs both historical answer reports and matches their original SHA-256 digests. Raw launches, stderr, timestamps, host records, private build materials and unnecessary timings are excluded. The release cannot independently attest execution on a particular host, same-boot custody or private launch contents.

[Measurements](evidence/measurements.json.gz) are canonical gzip JSON keyed by profile. In schedule order each worker contributes its peak resident bytes and a list of native and wall duration pairs in nanoseconds. Diagnostic lists are empty. [The verifier](verify.py) joins durations to the exact call order in the sealed answer packets. The public duration projection has a separate release digest. Reconstructed producer reports matched byte for byte during packaging. On other platforms the verifier permits library rounding of geometric means only, checks those means at eight decimal places and reports any difference from exact hashes. Every integer and block ratio remains bound.

### Initial replay failure

The first archive-only Python 3.12 invocation for each study passed `--bound-kit` without `--registration`. The dependency check raised `bound kit requires registration` before it could score a profile. Both attempts have empty stdout and nonempty error commitments in the respective final manifests. The corrected replays used either both arguments or neither. Both modes on Python 3.12 and 3.14 returned the same digest as each original report. No worker was rerun to repair that invocation. The [mutation tests](test_replay.py) exercise this dependency.

## What is measured

The [main registration](evidence/producer/profiles.tsv) has 408 workers, 2,424 diagnostic calls and 6,336 timed calls. Only the small and expanded ordinary graphs, with 835 and 6,547 triples, are timed. The [stress registration](evidence/producer/adversary.tsv) has 12 workers and 60 diagnostic calls on one 184,852-triple graph. Each stress shape has one call per arm and API. The 179,616-candidate count was chosen to test a capacity question. These consecutive synthetic IDs, chain depths and output sizes do not establish the behavior of another dataset.

The stock loader built and verified one four-order external snapshot per profile. The study used a serial client, one Rayon thread, a 32 MiB cache target, 10-second query timeout, 100,000 rows and 32 MiB maximum responses. Each arm and API ran in a fresh process per block. HTTP used default server workers with statistics disabled. Diagnostic workers enabled markers. Timed calls prohibited markers, so activation is inferred from separate matching diagnostics. An absent marker carries no claim of admission or refusal.

Twelve translated and mirrored blocks balance all positions and distinct adjacent arm pairs twice within each API. Across-block transitions are unbalanced. HTTP mirrors the embedded arm order. API precedence alternates. Matched workers use one query order per block and reverse it in the paired block. A first and repeat pass use the same worker and order. Readiness and earlier workers can warm pages. No source-page eviction was verified.

Embedded time covers ID execution and consumption before typed export. HTTP covers one fresh POST through full response drain. Observer wall time includes exchange and export. Setup, readiness, verification and archival are excluded. The Mac had substantial concurrent activity. Aggregate load among the busiest sampled processes reached roughly 2.6 cores at the run boundaries. The snapshots cannot quantify interference during individual calls. Interpret signs and losses descriptively. The repeated cases, APIs and passes are related observations.

## Which boundary was crossed

For candidate count n, one hierarchical bitmap costs F bytes. Starting with n, repeatedly divide by 64 with ceiling until one word remains, adding eight bytes per word. For n zero, F is zero. Sparse state reserves two bitmaps, a two-byte head per 64 ranks, and 14 bytes per slot. With ID bytes I, simultaneous outside charges E and budget L, the K capacity is

```text
B = 2F + 2 ceil(n / 64)
c = max(0, min(n, 65535, floor((L − I − B − E) / 14)))
```

A 16-bit sentinel caps occupancy at 65,535. In the wide challenges I was 81,920 bytes and B was 51,246. The 1 MiB allowance admits at most 65,386 slots before outside charges. Observing 65,361 implies an inclusive E interval of 343–356 bytes. The trace cannot identify an exact E. Search bytes include retained IDs plus the charged search arrays. The K component peak is the maximum of ID construction, search, and retained IDs plus one bitmap and staged output. Caller, allocator and cache costs fall outside this figure.

For each chain pair the candidate domain, selected triple count and single self-loop answer remain fixed. On `wide40960` direct membership requires at least 1,478,560 bytes, even before growth overlap and outside charges. The corresponding bound is 824,224 on `wide64`. The measured direct component charge there was 824,480. Both T and V refused both cap cases. I stopped on the wide pair at a partial count of 87,379. Only a completed domain provides a census. Only K records active occupancy, frame depth, maximum bucket comparisons and a stack-full flag. No total bucket comparison or CPU-cost counter was measured.

The [independent solver and proof](evidence/independent/README.md) bound unresolved occupancy by depth plus at most the number of cyclic vertices minus one, with a zero floor on the second term. It checks positive cycles, self-loops, typed bags, blank-node multiplicities, legal slices, registered order, path witnesses and the challenge generator. Historical strict Jena 5.4.0 answers cover exactly four matching profiles. There were 7,308 direct agreements and 96 legal slices with different bags. Other cases use the graph oracles. The filtered control's observed trace must equal the base path before the downstream filter.

## Table guide

* [Coverage](coverage.tsv) includes each phase, API, arm and worker RSS maximum. [Decisions](decisions.tsv) distinguishes accepted answers, unmarked calls, private declines and API refusals. There were 1,186 accepted markers, 22 declines and 1,276 unmarked diagnostics. All 22 declines ended in memory refusals. A 503 needed the actual memory-error body. Embedded refusals required the memory status and no row count.
* [Pressure](pressure.tsv) retains 336 main budget calls including ample-budget controls and all 60 separate challenge calls. Each of I, T, V and K answered 56 of 56 main budget calls. S and U each refused 36 of 56. In the separate registration S, U and I each answered 2 of 10, T and V each 4 of 10, K 8 of 10.
* [Inverse](inverse.tsv) separates observed peaks, allocated slots and independent requirements. [Challenge](challenge.tsv) compares direct floors and sparse occupancy. [Tradeoffs](tradeoffs.tsv) counts accepted-and-matched cases for T and K. [Paired costs](paired.tsv) gives arm minus reference logical seeks and separate bytes only when both calls qualify. A dash indicates an unavailable or inapplicable field.
* [Clock distributions](clocks.tsv) use nearest-rank p50, p95 and p99. Serial QPS divides calls by summed seconds. Worker RSS spans both passes. [Block totals](blocks.tsv) support [all 15 paired contrasts](contrasts.tsv) and [per-label estimates](labels.tsv). Ratios divide the first arm by the second, with a geometric mean over 12 blocks. [Losses](regressions.tsv) records each ratio below one for both clocks. [Strata](strata.tsv) splits nine nonempty binary labels, one empty binary label and one other-arity label on each ordinary graph. [Overview](overview.tsv) retains the registered whole-panel native comparison.
