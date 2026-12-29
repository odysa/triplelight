# When do older vertices matter in a cycle search?

A positive path with the same variable at both ends asks which vertices can return to themselves in at least one step. The [earlier Gabow search](../path-union-gabow-01/README.md) **G** skips visited ranks once the current component root reaches slot zero. A nested cycle can leave older vertices active, so the root never reaches zero during most of the search. Can we skip successors while those older vertices still matter?

Two synthetic studies tested that question against separate runs of G. Both found large gains on deliberately nested inputs and regressions on ordinary queries. **The search stays off by default.** The studies did not pair H with E. Differences between their sessions cannot establish which is faster.

## G versus a bounded prefix

**H** inspects the older active slots when the root slot is at most eight. With eight ancestors, 256 children and p first, this reduced physical successor seeks from 66,081 to 1,295. With nine ancestors it saved just 16 of 66,085 seeks. The nine-ancestor subset was slower on both passes of both interfaces.

![G versus H within its own session](GH/overview.svg)

[All G/H results](GH/RESULTS.md) include **13/72** slower nested cases and **29/44** slower ordinary cases. Each case comparison fixes query, interface and pass over eight paired blocks.

## G versus an exact age test

**E** checks active ages at any root slot. With nine ancestors, 256 children and p first, this reduced physical successor seeks from 66,085 to 1,297. That subset ran faster across all four comparisons with its G. Peak bucket probes increased on 32 of the 84 matched nested case/interface pairs.

![G versus E within its own session](GE/overview.svg)

[All G/E results](GE/RESULTS.md) include **3/72** slower nested cases and **24/44** slower ordinary cases. In each study only two of 38 directly matched ordinary case/interface pairs used fewer successor seeks, both on the acyclic query. A selector needs to account for the cost of checking older vertices when little work can be skipped.

## Reading the results

* **Arm assignment.** G and the candidate set `TL_PATH_UNION=sparse` in [different binaries](../path-union-age-source-01/README.md). U uses the G binary with that setting absent. W does the same in the candidate binary. The ordinary and pressure profiles include both disabled controls. The nested profile has no disabled control. The cutoff concerns the root’s active slot, independent of vertex ID and maximum DFS depth.
* **Clocks and caches.** Embedded Rust measures execution through consumption of ID rows, before typed export. HTTP measures a fresh loopback connection through complete body receipt. Wall time covers the client exchange. The first and repeat passes share a fresh worker for each block, arm and interface. No OS cache flush occurred. Startup and earlier requests can warm the snapshot.
* **Pairing.** Within each interface and pass the ratio divides reference time by tested time. A ratio above 1× favors the tested arm. Each of eight balanced blocks sums request nanoseconds before division. The geometric mean gives equal weight to the eight ratios. Time change is 100 × (1 / ratio − 1) percent. Strict losses compare integer products before rounding. Percentiles use nearest ranks. Serial rates divide request count by summed service seconds.
* **Noise.** These exploratory local macOS runs had background contention. Before G/H, the 27 busiest processes used 227.2% CPU in total. Before G/E they used 327%, including 184.5% for `fseventsd`. One core is 100%. Both results pages include before and after readings. These snapshots cannot attribute variance to an individual request.
* **Completeness.** Each session attempted 2,984 requests in 116 workers. All 2,560 timed answers matched. The 424 separate diagnostics include 16 memory refusals on four chains at 1 MiB with the selector unset. Both [G/H failures](GH/failures.tsv) and [G/E failures](GE/failures.tsv) stay visible. Refusals receive no speed ratio. Snapshot bytes sum the six stored files. Component peak charges exclude unrelated query allocations and differ from worker RSS.
* **Prediction error.** Each campaign preserves eight misses among 168 nested diagnoses. On the shortcut fixture the original model confused exhaustion with an exact hit, undercounting one endpoint seek in each predicate order, arm and interface. The [post hoc check](../path-union-age-trial-01/endpoint/README.md) explains those residuals separately. No answer changed. Matching counters alone cannot identify which algorithm ran.

## Offline replay

Keep the [trial kit](../path-union-age-trial-01/README.md) and [source identity](../path-union-age-source-01/identity.json) as siblings. From this directory run the following with standard-library CPython 3.12 or 3.14.

```sh
PYTHON=python3.12 bash verify.sh
```

Optional `--trial DIR` and `--source DIR` select those packets elsewhere. Add `--emit DIR` to export each exact original report under `DIR/GH/report.json` and `DIR/GE/report.json` alongside expanded readings and derived tables. Use fresh output subdirectories.

Each fresh interpreter restores and checks one registered driver. Replay reconstructs graph hashes, reference answers, assignment order and worker records. It grades typed unary bags, blank-node identity, requested order and ID counts against 40 distinct synthetic success bodies per study. It rechecks one HTTP error body, 264 diagnostic markers and all paired clocks per study. The archived reports have exact byte commitments. Recomputed geometric means alone tolerate relative differences up to 4 × 10⁻¹⁵ for platform logarithms. Independent tables use three square roots on the product of eight ratios.

The [G/H record](GH/record.json) and [G/E record](GE/record.json) bind the registrations, acquisitions, binaries and reports. The compressed readings retain relative clocks and response bytes. Host paths and unrelated logs stay private. Replay cannot independently attest the host or how a binary was compiled. A custodian can repeat the original acquisition checks and redaction with `python3.12 -IBS -Werror extract.py H --work "$WORK" --before "$BEFORE" --after "$AFTER"` using that session’s two operator samples. Substitute E and its own files for the second study.
