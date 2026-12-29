# How many vertices have to be live at once?

A WDBench query asks which vertices can return to themselves along a nonempty path using either of two relations. On the mapped graph of **1,253,567,798 triples**, its candidate set had **179,616 vertices**. The traversal held at most **75 unresolved vertices** simultaneously. Indexing just those active vertices made the 235-row answer feasible at a **1 MiB query allowance**.

**Sparse returned the exact answer on 12 of 12 fresh confirmation launches per interface at 1 MiB.** Dense needed at least 2 MiB among the settings tested. The original comparison was a single diagnostic per setting. The follow-up tested Sparse alone. The ordinary strategy reached the query memory limit even at 1 GiB.

![Which strategies answered at each allowance and why their component peaks differ](budget.svg)

[Complete analysis](RESULTS.md) · [Every call](data/calls.tsv) · [Memory and seeks](accounting.tsv) · [Paired timings](pairs.tsv) · [All regressions](losses.tsv)

## What the memory claim covers

Every strategy used the same patched executable for its interface. Each enabled strategy checks for a positive return by finding vertices in nontrivial strongly connected components and singleton vertices with a self-loop. A membership test suffices for this query, so the engine can avoid enumerating all reachable pairs.

| Strategy | Candidate IDs | Membership during the search |
|---|---|---|
| Off | Ordinary plan | Selector unset on the patched build |
| Raw | Raw IDs | Direct rank state and a bitmap hierarchy |
| Dense | Compressed IDs | Direct rank state and a bitmap hierarchy |
| Sparse | Same compressed IDs as Dense | Two bitmap hierarchies, bucket heads and slots for active vertices |

Compare Sparse with Dense to study active membership and reservation policy together. Dense versus Raw changes ID collection and materialization as well as encoding. No unpatched binary ran in this study.

**Sparse capacity depends on simultaneous occupancy.** An active vertex can outlive its depth-first traversal frame. Maximum depth was 27, compared with 75 unresolved vertices. The longest measured inverse lookup traversed four entries. The reservation at 1 MiB paid for 41,976 slots, leaving 41,901 above observed peak occupancy. At most 65,535 slots are addressable. A search requiring more can decline, and no general bound of 75 follows from this case.

At 1 MiB the measured components peaked at 1,048,334 bytes. That total counts retained IDs plus the charged search workspace at their peak. It excludes unrelated query charges and allocator overhead. At 2 MiB the Sparse component peak **exceeded Dense by 19.50%**. At 1 GiB it **fell below Dense by 65.76%**. Yet at 1 GiB, Sparse workers had higher peak RSS than Dense in all 16 paired blocks on each interface. The [resource observations](resources.tsv) include the complete process and cgroup measurements.

## The latency tradeoff at 1 GiB

The 16 paired blocks per interface use untraced first and repeat requests on each worker. Below, a native-time ratio above one means Sparse took longer than Dense. Each pass has its own denominator. Each timing cell requires 16 exact matches, and ratios require the separate high-budget diagnostic with matching controls.

| Interface and pass | Geometric mean ratio | Sparse slower | Worst paired ratio |
|---|---:|---:|---:|
| Rust first | 1.0137 | 11/16 | 1.1029 |
| Rust repeat | 0.9854 | 6/16 | 1.1593 |
| HTTP first | 0.9915 | 7/16 | 1.0390 |
| HTTP repeat | 0.9780 | 5/16 | 1.0958 |

The largest Sparse regression against Dense on Rust repeats was **15.93%** in block 7, even though the geometric mean favored Sparse. Sparse also had a higher observed maximum on both Rust passes. With only 16 samples, nearest-rank p95 and p99 both equal the maximum. The observed losses warrant reporting. These samples cannot establish a heavy-tailed distribution or a population tail bound. The observations support keeping the strategy experimental.

![Embedded Rust times and paired differences by block](rust.svg)

![Loopback HTTP times and paired differences by block](http.svg)

The Rust clock covers embedded ID execution and excludes typed export. Loopback HTTP includes connection and full response drain. Wall time includes client exchange and excludes startup, checking and archival. The clocks differ between interfaces. [Serial rates](latency.tsv) divide correct requests by elapsed seconds for each complete cell.

All 64 timed Off requests failed the query memory limit. The longest HTTP repeat reached that limit after 4,339.2 ms. These durations appear as [time to failure](time-to-limit.tsv), with no Off answer latency, speedup or throughput estimate.

## Evidence and limitations

* **338 requests on 210 workers.** There were 260 matches, 78 memory refusals, zero mismatches and zero timeouts. Both the 2-call pilot and 56-call diagnostic are excluded from the 256 timed calls and 24 confirmation calls. The three single-relation controls each ran once on every strategy and interface at 1 GiB. All 24 returned their 30-, 46- or 204-row reference without a union marker. See the [phase ledger](data/phases.tsv).
* **Activation is observed separately.** Among traced, enabled target calls, 44 accepted and matched. Six declined and ended in memory refusal. Direct credit requires both an accepted event and a correct response. A marker alone cannot establish correctness. The timed comparison identifies the requested strategy. Timed workers did not emit activation traces.
* **Conditional confirmation.** A direct Sparse match at 1 MiB, three correct Sparse controls and consistent accepted counters qualified each interface independently. Only diagnostics contributed to the confirmation decision. All qualifying calls remain in the denominator.
* **Balanced order.** Each interface ran two rounds of the four cyclic translations of Off, Raw, Sparse, Dense over the strategy table above. Each translation was followed by its reverse. Every strategy occupied each position four times and each ordered adjacency occurred four times within blocks. HTTP used the reverse order of Rust and interface precedence alternated. This couples which API ran first to the row orientation. Carryover across blocks was uncontrolled. First and repeat calls on a worker are dependent.
* **One frozen Linux boot.** Workers used CPUs 0–7, four Rayon threads, a 6,144 MiB cache target, a 12 GiB cgroup cap and zero swap. Only the stock graph was queried. The second image was an idle guard. Two zero-residency checks preceded each worker launch. Opening the image and checking readiness could warm pages before the first request. Device caches were uncontrolled. The query deadline was 60 seconds with two seconds of client grace. Embedded workers exited with code 0. HTTP servers were stopped with the termination signal after their calls, recorded as −15 in the worker ledger.
* **Independent reference.** A held-out HDT scan supplied exact typed answer bags. Restricted replay checked the raw service receipts. A separate decoder compared projection, exact IRI forms and multiplicity on all successful bodies. The 39 HTTP 503 replies and 39 embedded refusals received no answer credit. Public replay verifies the redacted accounting. Recomputing RDF answers needs the restricted inputs.
* **One selected target.** The original diagnosis motivated selection. This study establishes a feasibility result for this traversal. It does not estimate corpus coverage, concurrent throughput, ingestion, storage or performance against other engines. A smaller initial reservation with bounded growth is a possible follow-up. It would need tests on deep search paths and large unresolved components before any policy change.

## Offline replay

Install at `bench/results/path-union-wd-sparse-01`. Compare `SHA256SUMS` with the trusted release before running the scripts. CPython 3.12 and 3.14 require only the standard library. Choose a new output directory.

```sh
sh verify.sh python3.12
sh verify.sh python3.14
python3.12 -IBS -Werror verify.py --summary > ../sparse-summary.json
python3.12 -IBS -Werror verify.py --out ../sparse-replay
```

The verifier checks the inventory and input digests, reconstructs the counterbalanced schedule, validates charges and grades, and regenerates the Markdown analysis, seven tables and three SVG figures. The [worker ledger](data/workers.tsv), [call ledger](data/calls.tsv) and [trace ledger](data/traces.tsv) join on phase and unit. A repeated unit identifies one worker within that phase.

Optional `verify.py` arguments check related inputs. `--source ../path-union-wd-01/source` checks the earlier answer cardinalities and joint typed commitment. `--producer DIRECTORY` checks the synthetic study’s source and patch commitments. `--archive FILE` checks the base source tar archive. The restricted verifier also reconstructed the 20-file overlay in memory, matched all 642 patched inputs against the staged source and checked both executable receipts. A matching digest cannot prove compilation provenance. No measurements from the synthetic or earlier budget studies are pooled here.

| Reference | Commitment |
|---|---|
| Base revision | `c70db09a0247c7dffbc7c144d10b157cda04bc6e` |
| Base source tar, 632 files | `db1f74d5d73c3858252e398d8d404e1611b00d1a1164512554a654a526599d1f` |
| Cumulative patch | `4f31daf7f354229c852ee4994a7923cf1d2b93248f67baf3a9171c47c3d8a935` |
| Changed-file inventory | `56aed4f22553ad77f81120b6d0099081433c3abaaa80aa86405f8151cc0dfbe3` |
| HDT receipt | `f9b1aadae8e020b7ed4e84a719fa07c108f95fac8abf6c0837c1f9d3827eb6a5` |
| Joint typed answers | `c95a96c24b6ee223150a4f3d470f8831ec687da88d2ac85973ae7aa29eae36e3` |
