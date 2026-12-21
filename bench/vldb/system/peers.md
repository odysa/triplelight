# Same-boot HTTP comparison on the running example

This protocol measures the [training fixtures](fixtures.py) at size 257 on six
SPARQL endpoints. One TripleLight binary is built from the frozen main
revision and another from the integrated candidate. Four external engines
provide comparison points. This panel studies small-graph semantics and
latency. The billion-triple WDBench runs, held graph, large-store ingestion
and concurrent-client experiments have their own schedules.

## Architecture

```mermaid
flowchart TB
    subgraph Before
        A[Suite per engine] --> B[Build and start]
        B --> C[Engine-specific drains]
        C --> D[Result hash and times]
    end
    subgraph After
        E[Seven generated graphs and graph-derived bags] --> F[Rotated launch order and mirror]
        F --> G[Existing external loaders or pinned TripleLight build]
        G --> H[One shared HTTP client]
        H --> I[Full graph probe and four passes]
        I --> J[Per-slot journal and distinct response bytes]
        G --> K[TripleLight snapshot files]
        K --> L[Independent frame decoder]
        J --> M[Two typed canonicalizers]
        L --> N[Replay and conditional contrasts]
        M --> N
        O[Worker cgroups] --> N
    end
```

The [loader callback](../engines/measure.py) hands a live, ephemeral
loopback URL to the collector while retaining process teardown in the loader.
Existing suite commands keep their original drains. The [protocol](peers.py)
defines inputs and order. The [driver](peers_run.py) manages resources and
the [client](peers_http.py) owns timing and answer capture. [Replay](peers_audit.py)
checks file commitments and the schedule before [analysis](peers_report.py).

## Prespecified comparison

* Use one four-vCPU Linux host and boot, with no overlapping benchmark.
  Reject inherited `TL_*` and `TRIPLELIGHT_*` variables. Pin both release
  archives, binaries and Git revisions, the harness revision, policy bytes,
  OS boot hash, architecture, kernel and CPU set. The
  [existing external pins](../engines/README.md) select Oxigraph 0.5.14,
  Jena/Fuseki 6.4.0 and the QLever and Virtuoso container digests.
* Create fresh stores in 84 separate launches. For each of the seven
  training families, rotate the six endpoints by the family index and then
  repeat in reverse order. Every engine occupies complementary positions
  within each graph. Reverse query positions too on the return sweep.
* First export every triple via `SELECT ?s ?p ?o WHERE { ?s ?p ?o . }`.
  This tests the exact default graph seen by each endpoint. Virtuoso loads
  into a named graph and the request selects it as the default graph.
  Follow with one full nine-query warmup and three measured passes.
  The assignment is 84 graph probes, 756 warmups and 2,268 timed requests.
  Every slot receives an outcome, including unattempted requests after a
  transport failure, startup error or guard. The journal flushes each row.
  An interrupted run lacks a completion receipt and must remain separate.
* All requests use fresh HTTP connections, loopback form POST and SPARQL
  JSON. Time from sending the request through the complete body read. Cap
  the exchange at 30 seconds and 32 MiB. Require explicit length or valid
  chunk framing. Parse and retain distinct response bytes after timing.
  QLever clears and checks its result cache before **every** request,
  outside the service timer. Oxigraph runs after optimize, Fuseki after
  TDB2 statistics, and Virtuoso uses the pinned four-thread configuration.
  TripleLight disables startup statistics and uses a 12,288 MiB cache.
  This measures warm service with engine-specific internal caching.
  Startup, graph export and OS page cache can all warm the data.
* Each server gets a 24,576 MiB cgroup limit with zero swap. Native
  servers enter a new delegated leaf before exec. Container processes
  use Docker limits and the client checks their actual leaf and CPU set.
  The journal captures ready, post-warmup and end counters plus the
  final native snapshot. Lifetime peaks include startup and file cache.
  Virtuoso loads in the serving process. The other separate loaders
  fall outside server peak accounting. Load clocks, optional optimizer
  clocks and post-load directory bytes describe each configuration.
  These small builds do not support a bulk ingestion ranking.
* Check scratch filesystem free space between starts. Stop admitting
  launches after 1.5 GiB observed growth against a 2 GiB allocation or
  after 23 minutes. These checks cannot bound an in-flight operation
  or detect every transient peak. The reported delta includes changes
  elsewhere on the filesystem. Retain evidence separately from stores.

## Correctness and estimates

Regenerate all 63 graph/query combinations from the fixture equations.
Rehash the original N-Triples and query bytes. Validate successful JSON
bodies against both typed canonicalizers, retaining column names, unbound
positions, RDF term types, datatype IRIs and duplicate rows. Columns and
rows are sorted for this unordered panel. A COUNT with an equal nonnegative
integer spelling and a different RDF representation is labeled
`count_representation` and excluded from strict comparisons. An empty
SELECT still commits to its variable names. Rejected bodies and launch
tracebacks stay private, with their digests in the public ledger.

The [snapshot reader](peers_store.py) checks the bytes of all six files in
every captured TripleLight build. It verifies dictionary directory and
block checksums, counts compression tags and uses the independent
[frame reader](../verify_frames.py) to decode every block. PSO, POS and
OSP must reconstruct the permutations of the entire SPO relation.
Count actual POS references and borrowed rows separately from file magic.
Dictionary payloads are checked as bytes. The graph export exercises term
decoding. Logical bytes per triple include the manifest and dictionary.
Tiny file overhead and generated IRI prefixes restrict external validity.

For a query to enter an engine's timing set, both launches must finish
without an abort or OOM, both graph probes must match, and all eight
responses including warmups must have the exact expected typed bag.
A pair uses the intersection of its timing sets. Also report the common
set across all six servers. For each query and launch use the median of
three measured clocks. Take the geometric mean of the two matched ratios,
then the geometric mean over eligible graph/query pairs. A ratio
`A/B` above one means B used less time. Keep each ratio, each slower
case, both launch summaries, and leave-one-family-out sensitivity.
The two launches are order checks with shared hardware and related data.
They cannot supply independent-query confidence intervals.

Per-engine p50, p95 and p99 use nearest ranks on the eligible measured
requests. Service QPS divides that count by the sum of those service
timers. Separately, exact-window QPS uses complete 27-request windows
where every answer including warmup matched. Its wall clock includes
inter-request work, client verification and QLever cache control.
Both measurements use one client.

## Reproduction

Use installed artifacts from the [engine setup](../engines/README.md), a
local Docker socket, Python 3.10+, and cgroup v2 with `memory.peak`,
`memory.swap.max` and `cgroup.kill`. The Linux launcher uses
`sudo -n systemd-run` for delegation and runs the client as the caller.
It neither installs software nor pulls images. Keep both destination
directories absent before starting. Each build archive should contain
its release under a directory named `sysref1` (or `fresh1`) or `sys1`.
Prepare the following two files in a dedicated working directory.

* `releases.json` maps `base` and `candidate` to objects containing
  `label`, `revision` (full Git SHA), `archive_sha256` and `binary_sha256`.
  The launcher independently checks the executables. The person packaging
  the releases must verify the original archive hashes.
* `policy.json` contains `build` and `query` objects of environment
  strings for the integrated arm. Use `json.dumps(value, indent=2,
  sort_keys=True) + "\n"`. Pin the hash before the run. The allowlists
  are in [peers.py](peers.py). Main receives neither set of switches.
  Each candidate read uses only the query keys so it must recognize the
  store layout from the files.

From the checkout root, set `WORK`, `TOOLS`, `POLICY_SHA256` and
`RELEASES_SHA256` to the verified paths and hashes. Keep the output
and scratch directories on the same filesystem.

```sh
harness=bench/vldb/system
bash "$harness/peers_linux.sh" \
  --base "$WORK/sysref1/triplelight" --candidate "$WORK/sys1/triplelight" \
  --tools "$TOOLS" --driver "$(git rev-parse HEAD)" \
  --releases "$WORK/releases.json" --releases-sha256 "$RELEASES_SHA256" \
  --policy "$WORK/policy.json" --policy-sha256 "$POLICY_SHA256" \
  --output "$WORK/evidence" --scratch "$WORK/stores"
python3 -B "$harness/peers_report.py" "$WORK/evidence" \
  --pack "$WORK/ledger.json.gz" > "$WORK/report.json"
python3 -B "$harness/peers_report.py" "$WORK/ledger.json.gz" \
  --verify "$WORK/report.json"
python3 -B -m unittest discover -s "$harness" -p 'test_peers*.py'
python3 -B -m unittest discover -s bench/vldb/engines -p test_measure.py
```

A successful replay establishes coverage and receipt integrity. Inspect
the per-engine exclusions, count term breakdown, launch stops, missing
measurements and regressions before interpreting any speed comparison.

## Two independently replayable transport versions

The first measurement used driver
`6a579268855fa003cbdd0b74da954a4bb1844a13`, protocol `system-peers-v1`.
Its 84 launches remain in the record. Each Fuseki graph probe stopped
at transport and all Virtuoso bodies were rejected before comparison.
A separate loopback diagnosis with the same Fuseki jar on 5,000 generated
triples isolated a request-side choice. With `Connection: close`, both
the full export and its COUNT returned status 200 without a length or
chunk frame. Omitting that header made both explicitly chunked. The
reader must continue to reject an ambiguous or truncated body.

Version `system-peers-v2` runs **all six** engines again. It omits the
request header for all, opens a fresh client for each request, enforces
the same bounded framing checks, and still closes the socket. It accepts
the additional Boolean fields `distinct=false` and `ordered=true` only
together, only with exactly those values, and only for Virtuoso. They
are metadata. They do not authorize row reordering beyond the original
unordered bag rule, duplicate removal, numeric conversion or repair of
an RDF term. Capture and replay segregate profiles in their caches.
Both canonicalizers read the original bytes.

This amendment follows inspection of the first attempt. It retains
both releases, policy, graph equations, request texts, order, resource
limits and eligibility rule. The same training graphs have already been
observed. Treat the repeat as a measurement with a repaired harness.
Never pool timers across the two versions or replace failed first-run
slots. Keep differences in graph exports, path multiplicity and COUNT
terms in the respective ledgers, even when the underlying numeric
values can be explained.
