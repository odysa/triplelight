# Can a cycle search pay for just the pages it uses?

**A paged Gabow search cut the measured component peak from 1,048,334 to 491,508 bytes at a 1 MiB query allowance.** Both it and the lowlink search returned the same 235 answers in all 12 confirmation launches per interface. The benefit here is lower workspace. Both searches already finished at the smallest allowance tested.

This selected WDBench query asks which vertices can return to themselves along a nonempty path using either of two relations. On the mapped graph of **1,253,567,798 triples**, the engine found 179,616 candidates and held at most 75 unresolved vertices simultaneously. The earlier [sparse study](../path-union-wd-sparse-01/README.md) found that the lowlink implementation prepaid 41,976 slots at 1 MiB. The new search allocated one 512-entry page. Its traversal made the same 1,287,964 logical seeks in every traced comparison.

![The measured component peaks and their three concurrent charges](budget.svg)

[Detailed results](RESULTS.md) · [All requests](data/calls.tsv) · [Phase exits](data/phases.tsv) · [Paired timings](pairs.tsv) · [Every slower block](losses.tsv) · [Memory differences](service-pairs.tsv)

## What changed

A vertex can return to itself exactly when it belongs to a strongly connected component with at least two vertices or has a self-loop. Both experimental builds intersect endpoint domains, keep a compressed candidate column and search the induced graph without enumerating all reachable pairs. Both use `TL_PATH_UNION=sparse`, set before launch. The selector defaults to off.

| Arm | Executable | Membership and traversal |
|---|---|---|
| Lowlink | Earlier source, rebuilt | Tarjan frames, 16-bit bucket links and a prepaid active stack |
| Gabow | Revised source | 32-bit bucket links, paged active entries and two bitmap stacks for depth-first calls and root candidates |
| Lowlink off | Same binary as Lowlink | Ordinary plan, selector unset |
| Gabow off | Same binary as Gabow | Ordinary plan, selector unset |

An active entry can outlive its depth-first call. The two stacks in the Gabow implementation track increasing subsequences of entries. A child rank also identifies where its parent should resume a seek. The [source bridge](../path-union-gabow-source-01/README.md) gives the invariant and three-file change. The comparison changes traversal, representation, reservation policy and binary together. It cannot separate their individual effects.

Both controls failed the target at every allowance, including 1 GiB. They provide **no correct-answer timing** to estimate ordinary execution drift between builds. Neither executable is a clean stock control. The same Linux boot and frozen graph were used in the [budget](../path-union-wd-budget-01/README.md) and sparse studies, but the rebuilt lowlink executables have different digests from their predecessors. Earlier runs contribute no timed pairs or confirmation requests.

## What the bytes mean

Each activation trace reports the same sparse mode name for both searches. Replay checks the separate build and arm records, then subtracts stack bytes from the search charge. The residual identifies the paid layout. Its value is 51,246 bytes for Lowlink and 56,860 for Gabow. The [trace ledger](data/traces.tsv) keeps the emitted mode. The [accounting table](accounting.tsv) joins it to the requested arm.

For a domain of `n` ranks, one bitmap hierarchy costs `H(n)` bytes. Round the rank count up to 64-bit words, repeat on the resulting word count until one word remains, and multiply the sum by eight. Both layouts pay for two hierarchies and one bucket head per 64 ranks. The heads are two or four bytes each. Lowlink prepays 14 bytes per slot, capped at 65,535 slots.

Gabow pays for two more hierarchies indexed by slot, every potential page header and the pages reached. With slot capacity `c` and positive active peak `a`, the stack costs

```text
2 H(c) + 24 ceil(c / 512) + 8 min(c, 512 ceil(a / 512)).
```

The event omits capacity. The [capacity table](capacity.tsv) inverts that rounded charge for `a ≤ c ≤ n` and checks that even the fully populated stack would fit beside the retained IDs and fixed state. At 1 MiB, every capacity from **70,081 through 70,144** is compatible. At 2 MiB and above the interval is **179,585 through 179,616**. Those are bounds under the allocation model. Neither the exact capacity nor other concurrent charges were observed. The 75-entry peak exercised no second-page allocation or exhaustion path. Deep or wide searches can require more pages and may still decline.

The measured component peak is the maximum simultaneous charge across ID construction, search and output. The [workers](data/workers.tsv) separately record process RSS and cgroup peaks. Gabow had lower RSS in all eight timed blocks per interface. Median paired decreases were 6,064 KiB in Rust and 6,048 KiB in HTTP. These exceed the 853,724-byte component decrease at 1 GiB. Allocator, binary and other process effects remain unresolved. The Rust pilot's cgroup peak **increased** by 8,962,048 bytes.

## Timing tradeoffs at 1 GiB

Native-time ratios divide Gabow by Lowlink within the same interface, block and pass. A ratio above one means Gabow took longer. The last column drops each of eight paired blocks in turn.

| Interface and pass | Geometric mean ratio | Slower blocks | Worst ratio | Omit one range |
|---|---:|---:|---:|---:|
| Rust first | 0.9781 | 2/8 | 1.0337 | 0.9704–0.9835 |
| Rust repeat | 0.9651 | 3/8 | 1.0321 | 0.9559–0.9814 |
| HTTP first | 1.0036 | 5/8 | 1.0669 | 0.9948–1.0109 |
| HTTP repeat | 0.9942 | 3/8 | 1.1136 | 0.9783–1.0074 |

**HTTP repeat block 5 regressed by 11.36%.** Both HTTP passes changed direction under single-block omission. In a post-hoc split by within-row order, HTTP repeats had a geometric mean ratio of 0.9546 when Gabow ran earlier than Lowlink and 1.0355 when it ran later. Four blocks per subset cannot establish whether order caused the difference. Every interface and pass contains losses.

![Embedded Rust native request times and paired block changes](rust.svg)

![Loopback HTTP native request times and paired block changes](http.svg)

The Rust clock covers embedded ID execution and excludes typed export. HTTP includes the loopback connection and full response drain. The wall clock covers the client exchange and excludes startup, grading and archival. The [latency table](latency.tsv) reports both clocks, empirical nearest-rank p50, p95 and p99, plus correct requests divided by summed elapsed seconds for complete cells. At eight observations p95 and p99 both equal the maximum. Refusals have their own [time-to-limit table](time-to-limit.tsv). There is no concurrent throughput or cross-interface ranking.

## Protocol and correctness

* **236 requests across 172 fresh workers.** The four pilot, 56 diagnostic, 128 timed and 48 confirmation calls yielded 156 matches, 80 query memory limits, zero mismatches and zero timeouts. The 40 HTTP limits returned 503. All limits, worker terminations and adverse diagnostic and timing audit exits remain in the ledgers.
* **Independent answers.** A separate HDT reader built forward and reverse projections and used a two-pass component search. Its four typed answer bags contain 235, 30, 46 and 204 distinct IRIs. The saved reader transcript, inputs and bodies were checked offline. A second decoder compared strict UTF-8 terms, projection and multiplicity on all 156 successful responses. HDT validates the returned terms. The 179,616 candidates come from engine diagnostics.
* **Separate gates.** The diagnostic used 1, 2, 4 and 1,024 MiB for the target, plus three single-relation controls at 1,024 MiB. The controls matched on every arm and interface. Direct credit requires an accepted marker and a typed match. A direct 1 MiB diagnosis, correct controls and consistent applicable counters qualified each enabled arm and interface separately for 12 fresh traced confirmations. The pilot supplied no confirmation credit. Timing required its own matching high-budget diagnosis with controls and eight correct timed requests for each eligible arm and pass. Timed calls were untraced.
* **Balanced timing.** In the arm order listed above, Rust used the row 1, 2, 4, 3 and its three cyclic translations of the arm labels. Each row was followed by its reverse. HTTP mirrored Rust and interface precedence alternated. Each position and each ordered adjacency occurred twice per interface within rows. Carryover across blocks was uncontrolled. A worker handled first and repeat consecutively, so the passes are dependent. The 12 Rust confirmation rows used the pattern Lowlink first, Gabow first, Gabow first, Lowlink first, repeated three times. HTTP mirrored those rows too.
* **Cache and resource boundaries.** Linux x86-64 workers used eight logical CPUs, four Rayon threads, a 6,144 MiB cache target, a 12 GiB cgroup cap and zero swap. The request deadline was 60 seconds plus two seconds of client grace. The stock graph was the only image queried. The second image was an idle guard. Two zero-residency checks preceded each worker launch. Opening and readiness could warm source pages before the first request. Device cache state was uncontrolled. A repeat reuses the same process. [Resource summaries](resources.tsv) count each worker once.

This experiment tests one intentionally selected case. It supports a smaller component charge with the same answer and logical seek counts on this trace. It does not establish lower memory on every graph, population tail latency, a smaller minimum feasible allowance or a reason to enable the experiment by default.

## Offline replay

Install the packet at `bench/results/path-union-wd-bits-01`. Start from a trusted release and check its `SHA256SUMS`. The default verifier uses only the standard library and the four de-identified observation tables. Both CPython 3.12 and 3.14 are supported. The output directory must be new.

```sh
sh verify.sh python3.12
sh verify.sh python3.14
python3.12 -IBS -Werror verify.py --summary > ../bits-summary.json
python3.12 -IBS -Werror verify.py --out ../bits-replay
```

The verifier reconstructs the schedule and grades, checks budget and scope arithmetic, and regenerates this packet's numerical report, eight tables and three charts. Join the call, worker and trace inputs by phase and unit. In the service table, signed deltas are Gabow minus Lowlink and apply to the entire process. CPU fields use microseconds, readiness uses nanoseconds, and input and output are the operating system’s block counters. A dash denotes an unavailable or inapplicable field. The public tables preserve grades and durations without raw queries, answer terms, host identifiers or timestamps. Rechecking RDF answers requires the restricted inputs.

With the companion packets installed, this additional command checks answer commitments, reconstructs both cumulative patches and compares the common counters against the two earlier studies.

```sh
python3.12 -IBS -Werror verify.py \
  --source ../path-union-wd-01/source \
  --producer ../path-union-gabow-source-01 \
  --prior ../path-union-wd-budget-01 ../path-union-wd-sparse-01
```

Source recovery loads SHA-256-pinned code and inputs from the frozen packets. The bridge verifies 20 changed file bodies and all 642 manifest entries per variant. With `--archive FILE` and `--producer` together it also reapplies and reverses each patch on the exact 632-file base tar. The source bridge records revision `56228c321436fb82d59cb467b9b6cee4ba511db8` with the same selected base files. The restricted checks matched all bodies to staged trees and verified test and executable receipts. The stored test counts were 798 and 801 passes respectively, with 15 ignored per build. Digests alone cannot certify compilation or the timing environment.

| Input | Commitment |
|---|---|
| Linux base revision | `c70db09a0247c7dffbc7c144d10b157cda04bc6e` |
| Base tar | `db1f74d5d73c3858252e398d8d404e1611b00d1a1164512554a654a526599d1f` |
| Lowlink cumulative patch | `4f31daf7f354229c852ee4994a7923cf1d2b93248f67baf3a9171c47c3d8a935` |
| Gabow cumulative patch | `b83a972320baef770f550afc66a49647ddc8f3b0c6a1736bed497874cd3ebd60` |
| Three-file incremental diff | `81d53d0f66d6150afbc58912d5b2ba0977724d1050af5ea337f842912e84bb20` |
| [Complete source identities](../path-union-gabow-source-01/identity.json) | `cc86cbb2f8411b82dc390e4449e85351106ec343fb05e4bbd574f35e1f029836` |
| HDT receipt | `f9b1aadae8e020b7ed4e84a719fa07c108f95fac8abf6c0837c1f9d3827eb6a5` |
| Joint typed reference digest | `c95a96c24b6ee223150a4f3d470f8831ec687da88d2ac85973ae7aa29eae36e3` |
