# Replaying both routing studies

## Check the released data

Compare the SHA-256 of `SHA256SUMS` with a trusted copy. Run from the result directory. The script checks that manifest, runs 22 collector tests, 20 independent tests and 15 receipt and mutation tests, then rebuilds all graph witnesses, checks all workers and answer bytes and recomputes every TSV. It launches no database or network service. A fresh output directory is optional.

```sh
sh verify.sh python3.14
python3.14 -IBS -Werror verify.py --show mechanism
python3.14 -IBS -Werror verify.py --full --output "$NEW_DIRECTORY"
```

`verify.py` always verifies the two registrations, commitment chains, generated schedule, exposure to each arm, setup and snapshot receipts, invocation options, response commitments, sample order, trace segments and worker validity. It checks independent answer receipts and recomputes all reported deltas and clocks. `--full` also derives graph and probe witnesses from scratch and reruns the typed answer and ARQ comparisons. It compares both independent results byte for byte with the [main](evidence/truth01.json) and [adversary](evidence/truth02.json) archives.

The [sealed controller](evidence/synthetic/README.md) describes fresh acquisition with separately built executables. [Cumulative patch](evidence/synthetic/PATCH.sha256), [changed source](evidence/synthetic/SOURCE.sha256), [build](evidence/release01/SHA256SUMS) and [QA](evidence/qa01/SHA256SUMS) digests identify the inputs. The base was `c70db09a0247c7dffbc7c144d10b157cda04bc6e`. These digests alone cannot attest how an executable was built. Use fresh registrations for new builds.

## Coverage and clock boundaries

| Registration | Profiles | Workers | Diagnostic calls | Timed calls | Matches | Refusals |
|---|---:|---:|---:|---:|---:|---:|
| [Main](evidence/synthetic/profiles.tsv) | 10 | 408 | 2,424 | 6,336 | 8,688 | 72 |
| [Adversary](evidence/synthetic/adversary.tsv) | 1 | 156 | 96 | 2,304 | 2,400 | 0 |

Each profile used a stock-built and verified external four-order snapshot. Each fresh process had a 32 MiB cache setting, one Rayon thread and a 10-second query timeout. HTTP used the default server worker count with statistics disabled. One serial client issued the queries. Caps were 100,000 rows and 32 MiB. The stock and unselected controls received no mode setting. I, T, R and V selected `bits`, `span`, `route` and `survey` respectively in the same patched binary.

All profiles have one diagnostic block with one fresh worker per arm and API. Only the 835- and 6,547-triple ordinary graphs and the 1,291-triple adversary have timed blocks. The 12 blocks balance the six arm positions and all 30 directed neighboring pairs twice within each API. Block boundaries are unbalanced. HTTP mirrors the embedded order and API precedence alternates. Workers within a block see the same query permutation. A paired block reverses it. Each worker runs first and repeat in the same order. Only diagnostic processes enable markers. Mechanism claims concern those calls. Timed routing is inferred from the matching configuration.

Startup, snapshot verification, count checks, archival and scoring are outside query clocks. Rust `ids_ns` ends after ID execution and consumption, before typed export. HTTP `http_ns` covers a fresh POST through response drain. Observer `wall_ns` includes exchange and export. Readiness probes and earlier workers may warm source pages. Neither pass measures a cold OS cache.

The Mac observations [before](evidence/before-run01) and [after](evidence/after-run01) the main run show `fseventsd` at 100.4% and 100.0% in per-core terms. The adversary [started](evidence/before-run02) at 100.0% and [ended](evidence/after-run02) at 102.1%. These snapshots cannot measure interference at any particular request. The two passes, repeated query shapes and APIs are related observations. No statistical independence or significance is assumed.

## Read the tables

* [Coverage](coverage.tsv) records absence of markers separately from private declines and API failures. There were 1,232 accepted diagnostic markers, zero declines and 1,288 calls with no marker. The [pressure rows](pressure.tsv) cover 32,768 and 40,960 candidate chains, their loop variants, ranks 65,535 and 65,536 at depths 2, 256 and 8,194 and the ample-budget controls. All 72 refusals occurred on S or U at 1 or 2 MiB. A refusal earns zero answer credit. Each HTTP refusal required a 503 and matching memory-error bytes. Embedded refusals had an explicit memory status and no row count.
* [Probes](probes.tsv) uses accepted and answer-verified diagnostics. Totals add logical count, fill, survey, edge and order seeks. They do not count disk reads. T, R and V agree on reported component peak, candidate storage, stack charge and ordering probes. `I_bytes` is raw capacity in bytes. `T_bytes`, `T_peak` and `T_component` mean retained compressed IDs, peak ID construction bytes and peak simultaneous component charge. They exclude caches, other operators and allocator overhead. A dash means no applicable field.
* [Adoption](adoption.tsv) sums candidates across query invocations, with a separate two-predicate denominator. The singleton count describes known subjects before retaining compact decisions. A subject may drive zero or many directed calls. Unsaved calls are directed calls minus observed adjacency savings against T. [Signed costs](deltas.tsv) are compared arm minus baseline, so positive means extra work. The independent report uses the opposite savings sign. The verifier checks both. [Panel sums](mechanism.tsv) use one diagnostic per timed label without multiplying by the 12 timing blocks.
* [Clocks](clocks.tsv) gives nearest-rank p50, p95 and p99 and serial QPS from counts divided by summed query seconds. RSS covers an entire worker including both passes. [Block sums](blocks.tsv) support every paired contrast. [Contrasts](contrasts.tsv) and [label ratios](labels.tsv) use the geometric mean of baseline time over treatment time per matched block. Above one favors treatment. [Regressions](regressions.tsv) lists every per-label ratio below one for both clocks. [Strata](strata.tsv) separates the nine ordinary binary cases with candidates, one binary case without candidates and one other-arity case. The adversary has only nonempty binary cases. [Overview](overview.tsv) retains the primary whole-panel comparison.

## Independent evidence and limitations

The [independent solver](evidence/independent/README.md) evaluates strongly connected components, positive self-loops, explicit path witnesses, term multiplicities, blank-node renaming and order contracts. It regenerates the registered inputs and reconstructs two-arm cursor and adjacency behavior. The original checker permitted an optional trace on the filtered `selective` control without a dedicated physical prediction. This replay additionally requires that trace to equal the modeled `base` path before the downstream filter. The API must still return the filtered answer.

Seventy-two historical strict Jena ARQ 5.4.0 executions cover four matching profiles. There were 7,308 direct agreements and 96 legal unordered slices with different bags. A slice without ORDER BY permits multiple answers. All slices also met the stricter registered native sequence. The other profiles and separate adversary rely on independent graph checks. None is counted as an ARQ comparison.

[Main](evidence/PRE01) and [adversary](evidence/PRE02) commitments precede acquisition. The final manifests are [VERIFIED01](evidence/VERIFIED01) and [VERIFIED02](evidence/VERIFIED02). [The exporter](packet.py) replaces the original machine root with a fixed-width placeholder to preserve stderr offsets, drops process IDs and keeps only UTC from host records. Public matrix indexes retain all original plan pins. The manifests commit to the private originals. The public replay cannot independently attest the host, boot or background load between observations.

Each `evidence/<profile>.json.gz` contains canonical JSON. Its `files` map preserves plan data, query definitions, setup, launches, trace logs, sample lines, receipts and the full producer report. `original` commits to changed and omitted records. Deduplicated response and error bytes are base64 values in `evidence/truth01/` and `evidence/truth02/`. [Auxiliary logs](evidence/logs.json) preserve the acquisition exit statuses and test logs. Identical replay and preflight records share one stored copy. Graphs regenerate from the frozen sources. Native stores, executables and unredacted host records stay outside the release.
