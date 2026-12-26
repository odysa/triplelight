# Common-goal reachability evidence

This package checks nine captures of seven search policies on small synthetic graphs. It rebuilds every input and compares the recorded answers with an independent reachability calculation. It also checks every recorded traversal event and compares the work with three exact offline prices under a specified FIFO model. It does not launch a database.

## Run

Python 3.12 and its standard library suffice. From this directory run

```sh
python3.12 -B -W error replay.py
python3.12 -B -W error -m unittest -v test_replay
python3.12 -B -W error replay.py --out results --inputs --steps
```

The first command is read-only. The second is the CI check and uses a temporary export directory. The third requires a fresh destination. Each fails on any verification error. A package installation can instead run `python3.12 -B -W error -m PACKAGE.replay`, substituting its dotted package path. Keep the two data files beside the modules. No network, local collector, native binaries or other datasets are needed.

Read [the operator and offline model](MODEL.md) before interpreting prices. [The measured outcomes](RESULTS.md) include the counterexample to uncapped Product, other unfavorable cases and memory increases.

## What was captured

All blocks register one experimental engine. The version numbers identify operators and tape formats within that executable. The following identities are claims in the sealed records.

| Item | Revision or SHA-256 |
| --- | --- |
| Source revision | `cb2e5f01a06c27f4d04ca6d3b8990f1d957ead69` |
| `triplelight` | `ea24d0188896147fb87f312bdf488975de9d91da99f5ac4eb95b075ee933877e` |
| `wdbench-ids` | `b68e1a50a18593b44f382fd7b22aebdd515fe697b2a82bd1cda15e56cb424f01` |
| [Capture index](pins.json) | `e1248e35281c814dc294ca7708b93311253824749cadbdb9fbb68b804952f995` |
| [Compressed evidence](captures.json.gz) | `74029761342f059c07c85cad47656b1b5c7c521a9e76be758cb3df14ab98f18a` |

The index maps each registration and completion record to its original digest. The gzip file contains a JSON object of 1,065 unique ASCII file contents keyed by SHA-256. Each value restores the full original bytes, including line endings. Repeated bytes share a key. The records include all nine plans and seals, worker ledgers, graph inputs, replies, dispatch and memory logs, stderr and every tiny trace. Internal relative source names in historical registrations are provenance fields. The replay never opens them.

The replay checks the pinned index, compressed digest, all content addresses, and coverage of every blob. Each seal binds the worker ledger and its plan. Each worker record binds the query stream and output hashes. Each plan binds the fixture, protocol, expected counters, prices and tape digest. Independent inputs and prices are reconstructed in [workload.py](workload.py) and [oracle.py](oracle.py). The checks run before accepting a registered prediction.

All nine seals record a source stamp and stable engine files. Each reports the same pre/post store manifest digest, with one distinct manifest per graph inventory. The binaries, source checkout, build logs and store are outside this package. Hash agreement detects altered evidence relative to the published pins. It cannot establish which process produced the files or independently certify the store or source-to-binary relationship.

## Capture protocol

Each block has a fresh external build over its N-Triples input and one worker process per scheduled job. The recorded collector used `RAYON_NUM_THREADS=2`, fresh scratch directories and a clean operator environment. Its command shapes were

```text
triplelight build-disk GRAPH STORE --build-external --parallel-load=1 --build-memory-mb=256
wdbench-ids STORE 1024 TIMEOUT_SECONDS MEMORY_MIB 1000000 33554432
```

Normal requests used a 1,024 MiB cache, 60 seconds, 256 MiB query grant, 1,000,000 rows and 32 MiB result cap. The two intentional guards set either the query grant or timeout to zero. The collector admitted launches within a 300-second block budget and used up to 240 seconds per worker. `TL_CRJ` selected a named strategy or was unset for OFF. `TL_MEMORY_LOG` and `TL_CRJ_LOG` captured per-request ledgers. Only tiny jobs enabled `TL_CRJ_TRACE`. The release executable is unnecessary for the evidence replay.

Each query occupies one line. A reply stream starts with `ready TRIPLES`. Each request has a status, a recorded nanosecond field, a row count and a byte count followed by that many response bytes. Timing fields are preserved to keep the original hashes. These instrumented, single-capture controls support no speed or throughput comparison.

## Exported evidence

| File | Contents |
| --- | --- |
| `outcomes.csv` | 864 requests. One row per worker and request index with status, typed answer-bag digest, cardinality, grant accounting and measured peaks where available. |
| `prices.csv` | 280 proof cases. Logical work and list ends, membership and stopping counters, exact optimum and earliest opposite cutoff, unreduced cost columns and exact ratio strings, selected and auxiliary factor checks, meter-only and traced memory. |
| `deltas.csv` | 404 signed differences at fixed graph, direction and case. Of these, 332 change only the clock and 72 compare direct with meeting under one clock. |
| `contrasts.csv` | Per comparison and measure, counts lower/equal/higher, extrema and signed sum. A sum of memory differences is descriptive across requests and has no concurrent-memory interpretation. |
| `summary.json` | Registration and store pins, all denominators, cross-panel comparisons and every miss at the reported diagnostic factors. |
| `inputs/` | With `--inputs`, three exact graph files and 34 ordered SPARQL texts. The worker streams follow [the schedule](workload.py). |
| `steps.jsonl` | With `--steps`, all 280 native tape objects alongside the inferred posting keys and purchases. Use an integer-preserving reader for term IDs above 2⁵³. |

For deltas, positive means an increase from `before` to `after`. Blank fields indicate inapplicability. Hashes for typed answers include multiplicity and ignore row order. No missing diagnostic tape is treated as a zero-event traversal.
