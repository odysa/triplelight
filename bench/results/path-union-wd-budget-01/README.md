# Which path searches still answer when memory shrinks?

On a mapped WDBench graph with **1,253,567,798 triples**, a query asks which vertices can return to themselves by a nonempty path using either of two relations. The answer has 235 rows. Membership in a nontrivial strongly connected component (SCC), or a self-loop on a singleton, supplies the required positive return. This permits testing membership without producing every reachable pair.

**Span answered at 2 MiB in both interfaces.** At 1 MiB it built the candidate column but failed to admit the search. Three other strategies first answered at 4 MiB and three at 8 MiB. Stock and the patched build with its selector unset exhausted every tested allowance. These are single diagnostic observations at five discrete settings.

![Observed feasibility on embedded Rust and HTTP for nine strategies and five query allowances](budget.svg)

[Complete results and signed block comparisons](RESULTS.md) · [Latency and rates](latency.tsv) · [All paired ratios](pairs.tsv) · [Physical charges and probes](accounting.tsv)

## What changed

| Arm | Diagnostic strategy | Comparison |
|---|---|---|
| S | Stock executable | Ordinary execution |
| U | Patched executable, selector unset | Checks ordinary behavior in the same build as P through T |
| P | Packed SCC state | Two passes over candidates |
| C | Compact SCC state | Reduces the state request at the cost of some extra edge probes |
| B | Single-pass rank collection | Omits the candidate counting pass |
| A | Adaptive rank stack | Can reduce reserved active slots under pressure |
| L | Plain membership | Tracks membership with a raw identifier column |
| I | Bits | Adds a hierarchy of fresh candidates |
| T | Span | Retains a compressed identifier column with the hierarchy |

The cleanest memory comparison is **T against I**. Both high-budget diagnostic searches saw 179,616 candidates and charged 3,615,136 bytes for SCC state. Their 1,287,964 total index seeks were identical. Span retained 409,424 bytes of identifiers against 1,436,928 bytes for Bits, a **71.51% reduction**. That removed 1,027,504 bytes, or **20.34%** of the measured search subtotal. At 2 MiB Span also used a smaller stack. The peak charge of the measured components was 1,153,264 bytes. The 1 MiB refusal and the rise to 4,024,560 bytes at larger allowances remain visible.

**Timing does not isolate a general speed benefit from compression.** At 1 GiB, T and I were close. On Rust repeats T was slower in 10 of 18 blocks, with a worst observed T/I ratio of 1.143. The paired geometric mean ratio was 0.999. Across HTTP repeats T was slower in 9 blocks despite a mean ratio of 0.989. Relative to P, T took less time in every paired block on both APIs and passes. The B/P comparison already shows much of that difference with uncompressed identifiers. B used the same high-budget search subtotal as P and avoided 570,131 count seeks. These route comparisons change code as well as probe counts.

## Timing at 1 GiB

All 504 assigned requests for the seven selected strategies returned the exact reference bag. Stock and unset account for the remaining 144 timed calls, all memory refusals. **No stock or unset answer latency exists for this target.** Failure durations remain in the call ledger as elapsed time to status. They never enter answer percentiles, rates or ratios.

![Embedded Rust first and repeat requests, observed times and completion](rust.svg)

![HTTP server first and repeat requests, observed times and completion](http.svg)

The timed schedule has 18 blocks for each interface. Nine cyclic translations of SUTPICLBA over SUPCBALIT, each followed by its mirror, put every arm in each position twice. Each ordered adjacency occurs twice within rows. HTTP traverses each row backwards. The leading API alternates. Carryover across block boundaries is uncontrolled. The 18 first calls and 18 repeats for a given API and arm share 18 workers. Treat the two passes as dependent.

The Rust helper measures embedded ID execution and excludes typed export from the native clock. Loopback HTTP includes connection and draining the response. The wall clock includes the client exchange and excludes startup, answer checking and archival. The two APIs have different measurement boundaries. Rates describe serial requests. Reported empirical p95 and p99 are both the largest of 18 observations. No population tail estimate or significance claim follows from these trials.

## Scope and evidence

The target was selected after an earlier diagnosis. Earlier observations contribute no new samples. Of 794 calls across 470 fresh services, two belong to the pilot, 144 to diagnostics and 648 to timing. The pilot tested T only. The three single-relation controls ran only in diagnosis, once per arm and API at 1 GiB. All 54 matched without activating the union strategy. There is no repeated control latency series. Control labels c1, c2 and c3 correspond to the 30-, 46- and 204-row references. The letter T in this packet always denotes the Span arm.

A separate HDT scanner established the four answer bags on the mapped graph. Restricted replay checked the original service and query commitments. A second decoder compared every successful raw response against the held-out bag with exact IRI form, projection and multiplicity checks. The two decoders agreed on all 598 matching responses. The other 196 attempts were query memory limits, including 98 HTTP 503 responses. There were no observed timeouts or mismatches. The public ledger preserves verdicts and aggregate commitments. It contains no graph, query text or answer bodies. Public replay checks the accounting and regenerates the analysis. Independently recomputing the RDF answers requires authorized access to the restricted inputs.

The diagnostic worker emitted one event per enabled target request. Direct credit requires both acceptance and a correct response. All 38 accepted diagnostic probes matched. All 32 declines ended in a query memory refusal. Neither controls nor S/U emitted an event. Timed workers omitted tracing. Attribution requires the separately committed, successful 1 GiB diagnosis for each strategy and complete matched timing cells. This supports comparisons of requested strategies without observing the timed operator path directly.

Each Linux x86-64 service used CPUs 0–7, four Rayon threads, a 6,144 MiB cache target, a 12 GiB cgroup cap and zero swap. Query allowance was separate. The engine had 60 seconds per query with two seconds of client grace. Before each launch, two zero-residency checks covered the source files on both frozen images. Only the stock graph was queried. Opening the store and checking readiness could warm data. The first request is therefore labeled **first**. Device-cache state was uncontrolled. Worker peak RSS spans both calls and startup. The cgroup includes collector and charged file-cache memory. Use the [worker table](data/workers.tsv) to inspect these quantities separately from query accounting.

This evidence covers one selected target on one graph and host. It gives no corpus-wide estimate, multi-client throughput, comparison to another database or basis to enable a default optimization.

## Offline reproduction

The installed directory is `bench/results/path-union-wd-budget-01`. From that directory use Python 3.12 or 3.14 with the standard library. The last command optionally checks the four source cardinalities and the joint typed commitment from the earlier study. Choose a new sibling directory for regenerated outputs.

```sh
python3.12 -IBS -Werror verify.py
python3.12 -IBS -Werror tests.py
python3.12 -IBS -Werror verify.py --summary > ../budget-summary.json
python3.12 -IBS -Werror verify.py --out ../budget-replay
python3.12 -IBS -Werror verify.py --source ../path-union-wd-01/source
```

The verifier reconstructs all assignments, checks response and worker metadata, replays the physical charges, checks phase commitments and compares regenerated Markdown, TSV and SVG bytes. The machine-readable summary includes both clocks, peak distributions, CPU totals, counters and losses. The [phase records](data/reports.json) preserve the original audit commitments. Audit exit 3 for diagnosis and timing records structurally complete evidence with failed queries. SHA-256 commitments below identify restricted inputs. The public file manifest seals only the redacted packet.

| Commitment | SHA-256 |
|---|---|
| Acquisition inventory | `939d1788004c8766bb9de1af45b29c48cb5f7f6b643806901b89a5f92ae4bbf1` |
| Timed audit | `dc33f4dfa84e1ebdcc77e46b862662175fdb1e4fcbb83b56cbe48cfbf7ea828d` |
| HDT receipt | `f9b1aadae8e020b7ed4e84a719fa07c108f95fac8abf6c0837c1f9d3827eb6a5` |
| Four typed answers together | `c95a96c24b6ee223150a4f3d470f8831ec687da88d2ac85973ae7aa29eae36e3` |
