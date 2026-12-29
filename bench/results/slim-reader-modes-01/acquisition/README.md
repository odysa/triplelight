# Eight-mode reader crossover on WDBench subsets

This packet reconstructs the complete two-suite Linux campaign from redacted receipts. It retains **128 services, 512 worker processes, 161,792 calls and 242,688 matched rows**. Every scheduled call completed and passed the archived answer checks. The 12 comparisons reuse calls. Their signed rows include 128,729 wins, 113,918 losses and 41 ties. Treat these counts as an accounting check. A win by a microsecond and a loss by a second each count once.

## Offline replay

Run from this directory with CPython 3.12 or 3.14 and the standard library, including `lzma`. The first two commands need only this directory. The optional third also checks the prior panel, common image and binary hashes and the first six block orders.

```sh
python3.12 -IBS -Werror verify.py
python3.12 -IBS -Werror tests.py
python3.12 -IBS -Werror verify.py --prior ../../slim-wd-queries-01
python3.12 -IBS -Werror verify.py --summary > summary.json
python3.12 -IBS -Werror verify.py --pairs > pairs.tsv
```

Both output modes check the entire packet first. `verify.replay()` returns the same JSON object and ASCII TSV bytes. The exported digests in [replay.json](receipts/replay.json) are for these **redacted** streams. The [study ledger](receipts/study.json) retains separate SHA-256 commitments for the original streams, protocol, registration, programs, images, acquisition and audit. The public ID is a decimal string of the zero-based position in the first manifest of its suite. Worker numbers replace PIDs. Monotonic and UTC observations use their respective campaign starts as zero. There are no private labels, paths, response bodies, individual query hashes, original worker handles or log contents in this packet. The aggregate log and index hashes commit to the originals.

If the earlier [panel procedure](../../slim-wd-queries-01/panel/README.md) has already been run with the authorized WDBench source and `--emit`, its private output can check the extension from six to eight manifests per suite. Set `PANEL_DATA` to that output. The command rebuilds 16 manifest commitments, all 256 expected ordered streams of typed bag signatures and the exact original paired TSV digest.

```sh
python3.12 -IBS -Werror verify.py --prior ../../slim-wd-queries-01 --panel-data "$PANEL_DATA"
```

An archive custodian can additionally set `CAPTURE` to the restricted campaign directory containing the pinned plan, start record and worker receipts. This optional command borrows only the original ID mapping, monotonic origin and worker PIDs from those verified inputs. It regenerates and checks both original file digests in memory. It never emits those streams or reads the original summary or pair table.

```sh
python3.12 -IBS -Werror verify.py --original "$CAPTURE"
```

## Scope and clock boundaries

The derived-55-v1 graph has 1,253,567,798 triples. The mini suite uses 36 original SELECTs. Counts uses all 280 single-pattern count rewrites. The separate 482-case natural panel exceeded the registered retained-output budget. These repeated schedules cannot establish coverage of all 2,658 original queries. Both suites run on one boot without optimizer statistics. The earlier writable stock open that exhausted 12 GiB remains a separate [startup failure](../../slim-wd-queries-01/startup/). The present measurements start from bare images.

Each suite has eight blocks. The eight treatments follow the [fixed Williams order](records.py). Every treatment occupies each position once and every directed neighbor pair appears once per suite. Consecutive block pairs reverse query and treatment order. The first API follows embedded, HTTP, HTTP, embedded twice. For each API, a new process follows a verified zero-residency survey of both images. Another new process then reopens the same image with surviving pages. The two consecutive sweeps in each process use the same ordered questions. These are dependent observations. Startup and earlier queries may warm the files before later queries, including those in the first sweep.

| Mode | Binary | Image | Requested behavior |
|---|---|---|---|
| S stock | Clean | V5 | Original reader |
| O offsets | Revision 5 | Compact | Previous reader |
| D scalar | Candidate | Compact | Unset selector |
| H sham | Candidate | Compact | Unrecognized scalar token, scalar fallback |
| F fold | Candidate | Compact | Order and domain fold |
| G group | Candidate | Compact | Fold with prefix specialization |
| C cuts | Candidate | Compact | Endpoint cut test |
| B both | Candidate | Compact | Group and cuts |

The range-reuse and diagnostic selectors were absent throughout. H/D probes sensitivity to a nominal no-op. D/O also includes deployment and code-generation differences. B/D compares requests on identical binary bytes. Branch activation was uninstrumented. A requested mode and a static exposure label cannot establish actual branch counts.

* Embedded Rust uses the owned iterator through row traversal, including per-query budget setup. Export, fingerprinting and separately timed result destruction fall outside the request clock.
* HTTP uses a new loopback POST through the final entity byte or chunk terminator. Hashing and persistence follow the clock.
* Per-process wall time includes launch, checks, both sweeps, export gaps and shutdown. Readiness comes from observing a marker. Each successful HTTP server was terminated with SIGTERM after collection. The recorded exit code is −15.
* Serial throughput divides requests by summed request time. Lifecycle throughput divides calls in both sweeps by the sum of process wall clocks. RSS is a child high-water mark. The service cgroup peak spans all four children and charged cache. Kernel block counters do not measure device bytes directly.

## What the receipts establish

The seven compressed ASCII tables in `receipts/` preserve exact integer nanoseconds and the original CPU seconds.

| Table | Contents |
|---|---|
| `services` | Mode, launch position, first API, service clocks, budget, protection version, return code and receipt commitments |
| `workers` | Process and observer clocks, readiness, wait status, faults, I/O, CPU, peak RSS, file events and evidence commitments |
| `phases` | Cold and reopen trial clocks and plan, trial, index and typed-stream commitments |
| `memory` | Fourteen service and child control-group samples per service |
| `cache` | Resident pages per file across both images, including the initial and post-advice surveys for cold launches |
| `passes` | Fresh and repeat counts, verification, rows, bytes, request and destruction totals |
| `calls` | Worker, sweep, ordinal, case label, exposure, elapsed time, drop time where applicable and outcome bits |

The private export checked every staged query, response length and SHA, HTTP transport record and embedded timing line. It independently rebuilt the reference sets from the earlier Jena and HDT evidence and authenticated them against the prior oracle digest. Mini comparison uses canonical typed multisets including multiplicity. Counts requires exactly one correctly typed integer. Identical response digests for the same case reuse their first typed parse. Every phase also matches its ordered stream digest. The `changed` bit compares each body to its own case's first body. All were zero. Public replay checks commitments and accounting. Rechecking an actual returned RDF term requires the restricted bytes.

The service budget was 12 GiB with zero swap. There were no observed OOMs, throttling events, worker timeouts, skipped assignments or nonzero service exits. The controller retained 1,721,405,440 charged bytes before finalization against a 5 GiB policy. Free space polling and scratch censuses can miss transient files. Admission checks, access notifications and sequential page surveys cannot establish exclusive host use or rule out competing work between observations. No continuous host-wide isolation trace is available.

## Report arithmetic and cautions

For each suite, cache condition, API and pass, sum each arm's request nanoseconds within a block. Divide candidate by control, then take the geometric mean of all eight ratios. Below one favors the candidate. The summary also includes pooled ratios, nearest-rank p50/p95/p99, launch and leading-API splits, mirrored-pair ratios, omission ranges, worst signed case totals and the group-by-cut interaction. The prespecified focus cases use mini labels 22 and 16 and counts label 165. The previous campaign motivated these choices. The summary keeps each case, their joint contribution and the complementary subset.

The descriptive stability screen requires a primary ratio below 0.98 and agreement across both launch, API and direction splits and all four leave-pair estimates. Three warnings survive replay.

* Mini cold HTTP repeat has sham/scalar 0.979523, outside the 0.98–1.02 band.
* Counts cold HTTP repeat has scalar/offsets p99 ratio 1.121285.
* Counts reopen embedded repeat has offsets/stock p99 ratio 1.151837.

These are sensitivity and tail checks. No significance test or default change follows from the screen.

To make serialization portable, `metrics.py` obtains binary64 log and exp values via 52-digit decimal evaluation with the original compensated sum and binary64 division. Three split means differ from the measured Linux libm encoding by one adjacent binary64 step. [replay.json](receipts/replay.json) exposes both encodings and each exact field. The verifier requires the portable result and the single-step distance before restoring the measured representation. These adjustments occur after the screen computation. No clock or paired delta changes.
