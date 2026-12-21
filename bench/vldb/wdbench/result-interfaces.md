# Owned RDF terms, embedded IDs and HTTP on WDBench

One query can require very different amounts of work to enumerate IDs,
decode owned terms and send a complete SPARQL Results JSON response.
The [collector](owned_bench.py) measures each route separately on the
same disk snapshot. In the original protocol a policy comparison uses
**one executable and one interface**. The optional [two-release
protocol](result-releases.md) uses a distinct manifest and separate
reports. The comparison across interfaces is a consistency
check. Matching two TripleLight results alone cannot establish correctness.

```mermaid
flowchart LR
    subgraph Before
        I[ID worker] --> V[Coverage receipt]
        H[HTTP server] --> V
    end
    subgraph After
        P[Registered cases and independent digests] --> D[Fixed schedule]
        D --> S[One isolated worker at a time]
        S --> A[Owned rows]
        S --> B[ID rows]
        S --> C[HTTP body]
        A --> T[Typed SPARQL bag]
        B --> T
        C --> T
        T --> R[Per-slot checks and resource records]
        P --> R
        R --> J[Within-interface policy pairs]
        R --> X[Cross-interface consistency]
    end
```

## Frozen jobs

Pin a clean main revision for all three binaries. Use identical build
and runtime settings within each interface. The base arm has no CRJ
flags. The integrated arm sets `TL_CRJ=auto`, `TL_CRJ_SUPPORT=bits` and
`TL_CRJ_CLOSED=components`. This tests the combined opt-in policy.
It does not identify which rule fired. No engine counters or tracing
are enabled in timed runs.

| Suite | Cases | Policy option | Attempts per job | Rows | Body | Deadline plus grace |
|---|---:|---|---:|---:|---:|---:|
| `cohort` | 15 | `mirror` | 120 | 1,000,000 | 512 MiB | 180 + 2 s |
| [`bound7`](result-releases.md#bound-selection-on-the-same-release) | 7 | `mirror` | 56 | 100,000 | 32 MiB | 60 + 2 s |
| `gate` | 30 | `base` or `integrated` | 30 | 100,000 | 32 MiB | 60 + 2 s |
| `full` | 2,658 | `base` or `integrated` | 2,658 | 100,000 | 32 MiB | 60 + 2 s |
| `cold124`, `cold125`, `cold129`, `cold234` | 1 per job | `mirror` | 16 | 100,000 | 32 MiB | 60 + 2 s |

The cohort takes ten earlier path candidates in SHA-256 rank order,
then five additional independently checked paths in lexical ID order.
The [protocol](owned_protocol.py) reconstructs both the expanded list
and its checked answers from the published HDT evidence. Selection
used prior measurements. Interpret effects on these 15 IDs only.
The gate and full jobs follow the [frozen corpus order](README.md#scope-and-provenance).
A fresh process handles each launch. The mirrored schedule is
`A B B A` then `B A A B` with base A and integrated B. Each query
appears once per launch in a fixed order, apart from the immediate
repeats in the cache jobs. Mirroring balances mean launch position
within each block. OS cache state and earlier requests still matter.

The gate and full use one launch per policy per interface and one
attempt per query. Measure both policies in separate nonoverlapping
windows on one boot. These single samples measure coverage, flag
regressions and support descriptive comparisons. A latency ranking
requires repeated measurements. Freeze interface order, policy order,
machine and build receipts separately before execution.

Each Linux worker uses four Rayon threads, a 6 GiB cache and a 1 GiB
query memory budget. Its cgroup has 12 GiB of memory, group OOM
handling and zero swap. Startup checks 1,253,567,798 triples, with a
300 s startup timeout. Each launch creates a new private scratch
directory. A failed exchange with outstanding work terminates that
process. The next assigned query starts a fresh isolated worker.
No failed query is retried. A startup or harness failure leaves a
partial directory. Keep it and the failed job log separately. Missing
slots cannot enter a complete report.

### Cache treatment

Ordinary jobs do no explicit warming or eviction. In each `coldN`
launch, request eviction of the six base files using
[per-file advice and mincore](../layout_trials.py). Retry up to
three times. Keep all residency checks. Zero means no pages observed
resident **before starting the process**. Opening the database and
checking its size can fault pages back in before the first query.
These trials say nothing about device caches.

Repeat the same query immediately. The `locality` comparison requires
zero observed prelaunch residency, both matching bags in the same
process, and zero measured cgroup reads and major faults on the
repeat. The first-over-repeat ratio uses the geometric mean over
qualifying launches only. The report keeps residual pages, restarts,
reads and missing I/O measurements separately. All-slot policy pairs
by repeat index retain every assigned slot regardless of residency.

## Timing and independent checks

* `owned_ns` covers `query_with` in owned mode and visiting every
  returned row. It includes term materialization. The public serializer
  allocates one complete result string after the row cap check.
* `ids_ns` covers the ID execution and visiting the returned ID slices.
  The worker then resolves terms for validation using a bounded writer.
* `http_ns` covers a fresh loopback HTTP request through complete
  receipt of its response body. Connections are closed after each
  request.
* `wall_ns` covers the full exchange, including embedded workers'
  JSON export and pipe transfer. The byte limit bounds accepted
  responses. The cgroup also covers serialization allocations.

The Python supervisor checks the complete body outside the request
clocks. Sorting canonical typed rows retains duplicates, language
tags, datatypes, missing variables and zero-width solutions. Blank
nodes are unsupported here. The supervisor and checker run outside
the worker memory limit. A row or byte cap never yields a match,
including when a count agrees. Keep every timeout, OOM, protocol
failure, unsupported term and conflict.

Only independent answers on the `derived-55-v1` graph qualify. The
[derived gate](../../results/vldb-wave68/gate/derived.json) supplies
13 Jena bags and HDT supplies one additional bag. The
[derived full ledger](../../results/vldb-wave75/derived.json) supplies
1,065 Jena bags. The five [HDT sources](owned_protocol.py) supply
16, with one overlap. Both sources must agree on the overlap. Thus
1,080 of 2,658 IDs have reference evidence. One of these,
`c2rpqs/143`, has 709,993 rows and exceeds the full-suite row limit.
The expanded cohort includes this query and has references for all
15 IDs. Complete results elsewhere remain unverified. No count-only
or cross-graph evidence enters the match numerator.

## Replay

Start with the [private checkout and verified derived store](README.md).
Use a clean build tree for the selected engine revision, and record
the collector revision separately if it differs. Set `wd` and `store`
to absolute paths, `parent` to the [delegated cgroup directory](cgroup.md),
`out` to a new output directory outside the checkout and `bin` to
a private compilation target. Leave `TL_*` and `TRIPLELIGHT_*` unset.

```sh
export RAYON_NUM_THREADS=4 CARGO_TARGET_DIR="$bin"
w=bench/vldb/wdbench
engine=$(git rev-parse HEAD)
driver=$engine
cargo build --locked --release --features server --bin triplelight
cargo build --locked --release --manifest-path "$w/Cargo.toml" \
  --features owned --bin wdbench-ids --bin wdbench-owned
export WDBENCH_IDS="$bin/release/wdbench-ids"
export WDBENCH_OWNED="$bin/release/wdbench-owned"
export WDBENCH_HTTP="$bin/release/triplelight"
python3 -B -m unittest discover -s "$w" -p 'test_owned*.py'
mkdir "$out"
sha256sum "$WDBENCH_IDS" "$WDBENCH_OWNED" "$WDBENCH_HTTP" > "$out/workers.sha256"

collect_interface_job() {
    local suite="$1" mode="$2" policy="$3" exe sha tag
    case "$mode" in
        ids) exe="$WDBENCH_IDS" ;;
        owned) exe="$WDBENCH_OWNED" ;;
        http) exe="$WDBENCH_HTTP" ;;
        *) return 1 ;;
    esac
    tag="$suite-$mode-$policy"
    sha256sum -c "$out/workers.sha256" || return 1
    sha=$(sha256sum "$exe" | cut -d ' ' -f1)
    python3 -B "$w/owned_bench.py" "$wd" "$store" "$out/$tag" \
      --mode "$mode" --suite "$suite" --policy "$policy" \
      --revision "$engine" --driver "$driver" --binary "$exe" \
      --binary-sha256 "$sha" --cgroup-parent "$parent" || return 1
    python3 -B "$w/owned_audit.py" "$out/$tag" --pack "$out/$tag.json.gz"
}

collect_interface_job cohort owned mirror
collect_interface_job cohort ids mirror
collect_interface_job cohort http mirror
python3 -B "$w/owned_report.py" "$out"/*.json.gz > "$out/report.json"
python3 -B "$w/owned_report.py" "$out"/*.json.gz --verify "$out/report.json"
```

Each call runs independently. Use `collect_interface_job gate owned base`
and `collect_interface_job gate owned integrated` for the owned gate
pair and substitute `full` for complete coverage. Preserve all
archives and the command exit statuses. The auditor validates the
entire schedule, controls, worker starts and raw digests before
packing. A mismatch or malformed answer returns nonzero **after**
packing so the conflict survives. Cross-job analysis rejects changes
in worker identity, revisions and boot, duplicate jobs and overlapping
run windows. External build receipts establish the link between
binary hashes and source revisions. An archive on its own only records
that link.

## Reading the report

Per-arm clock and wall distributions use nearest-rank p50, p95 and
p99 on complete exchanges. Exchange throughput charges the wall time
of every assigned query including failures. Whole-job throughput
also charges launches, bookkeeping, validation, any cache preparation
and shutdown. All measurements are serial. Cgroup peak is cumulative
per worker including cache. Process high-water marks are observed
through `/proc`. The report separates missing observations, CPU time,
device reads and writes, and memory events. I/O counters cannot
estimate peak scratch space. Measure temporary storage independently.

For timing pairs require matching complete answers at every launch
of a query. Exclude every ID with inconsistent bags and all reference
mismatches. Compare the two launch medians within each block. The
summary per arm takes a median over those block medians, and divides
base by integrated per query. The cohort ratio gives equal weight to
each eligible ID by taking a geometric mean. Above one favors the
integrated arm. The report retains every slower ID and status
transition. It also compares all single-launch choices within each
block and records the range after omitting one query. These test
sensitivity to pairing and influential IDs. They give no sampling
guarantee for a different corpus.
