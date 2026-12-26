# Weighted common-goal reachability replay

Two Rust test captures each exercised the same 432 synthetic jobs. The offline checker reconstructs the answers, traversal order, negative certificates and integer prices from the fixture definitions. Both captures pass. The trace and ordered answer streams are byte-identical across profiles. Only the two clock fields differ in the meter streams.

This is an encoded row-filter check. The ignored Rust test calls the operator directly with a small in-memory triples source. It bypasses parsing, planning, frontend admission, persistent storage, HTTP and the normal refusal path. Nothing here measures application performance or recommends enabling a policy by default.

## CI

Keep this directory and its data together. Run from the directory with Python 3.11 or newer and its standard library.

```sh
python3 -IB -W error run.py --test
```

This single command runs the negative controls and both native replays, including every offline cutoff. It needs no compiler, installed project, external dependencies, network or source-tree writes. The unit tests use a temporary directory. Use the same command with `--three` for a separate model-only sweep over three labels. Without either option, the command still verifies both captures and the fixed cut oracle. The JSON report goes to standard output. Diagnostics go to standard error. Any mismatch fails the command.

The CI command can also use an explicit path to `run.py` from a checkout root. The directory must have an importable package name. In a package installation the equivalent is `python3 -B -W error -m PACKAGE.run --test` with the actual dotted module path.

### Fresh release records

The historical captures have no source-to-binary attestation. [The release gate](RELEASE.md) describes a separate fail-closed check for a newly pinned executable and evidence bundle. It does not assign a revision to the historical captures. The ordinary CI command verifies the historical records and exercises the new parser with synthetic inputs. Running it alone cannot certify a new release. Use the separate pinned verification command for that purpose.

## Corpus and checks

[The registry](workloads.py) defines 18 ordered graphs. Each runs with three fixed prices, direct or meeting evidence, both selected directions and both physical predicate orientations. Direction and inverse settings transform the same logical job. The two profiles and these four transformations check consistency. Statistical replication would require additional independent inputs.

Each graph includes duplicated demands with their original row ordinals. The suite also covers cycles, a nonempty self-return, domain-dependent zero-length paths, missing and known-empty predicates, an unrelated predicate, a maximum integer ID, composed negative witnesses, terminal skips and cancellation of both initial and continuation probes.

[The projection](projection.py) computes truth by a fixed point over the triples. [The replay](replay.py) uses a set of actual selected predecessor keys and absolute cost totals. The Rust implementation uses per-posting maxima and an incremental residual. For every job the checker verifies the original ordered answer rows, event direction and order, cursor results, witnesses, skips, strategy, admission and accounting. [An independent check](independently.py) reruns FIFO traversal at every cut with posting ordinals as keys. [The model note](MODEL.md) gives the precise price, evidence restrictions and proof.

The verifier rejects malformed or duplicate JSON keys, non-integral numbers, Boolean substitutions for integer fields, missing and extra records, shape or order changes, unexpected composite counters, fallback and omitted traces. The archive hashes pin every raw byte. Timing and memory gauges are type-checked. Their physical implementations are outside the oracle.

## Verified outcomes

Counts below are for **one profile**. Repeating the capture does not double the evidence. Each row uses its own fixed integer weights. Cost and optimum are sums of per-job prices. Tight means positive cost exactly twice the matching optimum. Each row has four additional zero-price jobs, with no ratio assigned.

| Delivery to distinct price | Evidence | Jobs | Cost | Single-plan optimum | Tight |
|---|---|---:|---:|---:|---:|
| 1 to 4 | Direct | 72 | 5,472 | 2,892 | 20 |
| 1 to 4 | Meeting | 72 | 4,816 | 2,736 | 16 |
| 1 to 1 | Direct | 72 | 2,372 | 1,244 | 24 |
| 1 to 1 | Meeting | 72 | 2,036 | 1,164 | 16 |
| 2 to 1 | Direct | 72 | 3,696 | 1,936 | 32 |
| 2 to 1 | Meeting | 72 | 3,100 | 1,804 | 20 |

There are 1,464 returned rows and 6,920 deliveries per profile. The selected side delivers 3,676 events using 2,964 distinct cells. The opposite side delivers 3,244 events. Among 3,752 proposals, 328 purchase the opposite event first and 76 then cancel the pending selected delivery. The records show 248 ambiguous posting-start lookups and 228 skipped postings. The oracle agrees at all 14,184 cuts. Separate price-coordinate minima require incompatible cuts in 36 jobs.

### Adverse cases

Across 54 matched graph-price pairs, meeting evidence reduces weighted work in 26, leaves 27 unchanged and raises it in one. It reduces deliveries in 26 with no increases. The recorded peak-byte gauge decreases in 16, stays unchanged in 35 and increases in three. All four orientations agree on these quantities. The readings are internal counters. Resident memory was outside the check.

* In `fee_boundary` at 2 to 1, direct evidence costs 65 and meeting costs 66. Both optima are 38. At root 11 the meeting stops at vertex 50 before a repeated selected hit. At root 70 the next tie then buys a fresh selected hit instead of canceling it. Both schedules deliver 23 events but distinct cost rises from 19 to 20.
* In `owners` the peak gauge rises from 7,496 to 7,624 bytes at every price despite lower weighted work. The replay emits every adverse pair.

The optional three-label sweep checks 18,432 schedules and 122,112 cuts with the highest label as goal. It covers all 512 directed graphs including loops, all root permutations, three prices and two evidence rules. Those are Python model checks only.

## Evidence and provenance

[The pin list](pins.json) binds the two original verifier reports, compressed and raw stream digests, original input source hashes, capture test name and selected source fingerprints. The four [gzip files](raw/) retain the original JSON lines without reserialization. Both profiles used the same trace and answer bytes, so each is stored once. Each meter stream is stored separately. The replay reconstructs and hashes the original profile reports.

The source driver text is available from `emit.rust()`. The recorder writes one JSON line per job in each stream. Trace schema 76 contains ordered pairs, zero-length verdicts, events, skip owners and final decisions. Meter schema 1 includes prices and accounting. Each answer records the fixture and configuration key, acceptance flag and surviving triples of subject ID, object ID and input ordinal. The fixture ID space is synthetic.

The debug record came from Cargo's unoptimized test profile and the release record from its optimized release profile. Each log records one passing ignored test. Raw build logs are omitted to avoid personal paths. A preliminary overlay failed to compile after a telemetry layout change, with a missing statement terminator and a missing trace-omission method. Those failures preceded the successful captures. The first isolated debug checker invocation failed to import a sibling module. Rechecking the same bytes with resolved imports passed. The packaged runner resolves its own imports under isolated Python. The failure log digests are retained.

[The driver generator](emit.py) reproduces the originally registered Rust test text in memory. Its SHA-256 is verified on replay. The packaged Python sources use relative imports, remove the generator's automatic file write and extend the controls. Capture input hashes refer to the earlier source list. Later Rust snapshot hashes are relative to `crates/triplelight-exec/src/path`. The later harness has different formatting and a different byte hash. Neither preliminary patch is a verified final source tree. No binary digest or exact immutable build revision was recorded in these receipts. This package establishes internal consistency of supplied bytes and the independent model. It cannot authenticate a producer or reproduce an exact historical binary.
