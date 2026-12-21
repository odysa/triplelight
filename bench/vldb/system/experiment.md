# Storage, execution and reachability on the same input

The unit of comparison is a release, physical store, query policy, result
interface and cache condition. This runner crosses them on nine SELECT
queries per graph. The graph generator reads back the serialized facts and
derives typed bags and integer aggregates independently of TripleLight.
See [the external check](oxigraph.md) and [the engine panel](peers.md).
These are small controlled tests of mechanisms. Keep them separate from
real workloads, ingestion at scale and concurrent public endpoints.

```mermaid
flowchart LR
    subgraph Before
        A[Build trials] --> B[Store bytes]
        C[Path fixtures] --> D[Answer digests]
        E[Worker burst] --> F[Concurrent clocks]
    end
    subgraph After
        G[Pinned release pair and policy table] --> H[Mirrored schedule]
        H --> I[Fresh builds and verification]
        I --> J[Serial and burst workers]
        I --> K[Separate diagnostic probes]
        J --> L[Ordered journal and typed responses]
        K --> L
        L --> M[Independent schedule and graph replay]
        M --> N[Conditional latency, failures and resources]
    end
```

## Registration

Use Linux, Python 3.11 or later and two distinct clean release directories
built with the same pinned toolchain. The `main` label is a recorded
commit selected at build time. Record the actual ref and time in the
experiment ledger. Each directory has a `revision` with the full lowercase
Git SHA and a separate copy of each selected executable. From the repository
root at each revision, with an empty release directory in `out`, run

```sh
export CARGO_TARGET_DIR="$PWD/target"
bins="$CARGO_TARGET_DIR/release"
cargo build --release --locked --features server --bin triplelight
cp "$bins/triplelight" "$out/"
git rev-parse HEAD > "$out/revision"
(
    cd bench/vldb/wdbench
    cargo build --release --locked --features owned --bin wdbench-ids --bin wdbench-owned
    cp "$bins/wdbench-ids" "$bins/wdbench-owned" "$out/"
    cargo build --release --locked --features burst --bin wdbench-burst
    cp "$bins/wdbench-burst" "$out/"
    cargo build --release --locked --features runtime-probe --bin wdbench-ids
    cp "$bins/wdbench-ids" "$out/wdbench-probe"
)
```

The [policy table](system_plan.py) is the complete switch list. Use the
composed experimental branch pinned with each published run. A switch
string alone is insufficient evidence of operator use. Inspect the probe
paths, accepted plans, fallback and contact fields. A release lacking a
treatment cannot establish its effect.

In Bash set `main`, `candidate` and `results` to absolute paths. Use an
empty results directory on a machine with no other benchmarks. Preserve
the original checkout of the driver, including Python sources. Example
training command from repository root

```sh
cd bench/vldb/system
export PYTHONPATH="$PWD:$PWD/..:$PWD/../wdbench"
options=(--size 257 --runs 3 --iterations 12 --panels reference cross paths pricing storage throughput contact)
python3 -B experiment.py "$main" "$candidate" "$results/train" --family clustered "${options[@]}"
python3 -B system_report.py "$results/train" > "$results/train.json"
```

For a prospective evaluation, publish the training fingerprint and
family/scale assignment before generating the held graph. The fingerprint
covers code, binary digests, full revisions, resource limits, policy table,
panel definitions and schedule parameters. Input family, salt and paths
are recorded separately. `--plan` still generates its input. Run it only
on training families before registration. Draw an independent fresh salt
once, keep its value with the run and replay the same value thereafter.

```sh
pin=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["fingerprint"])' "$results/train/contract.json")
salt=$(python3 -c 'import secrets;print(secrets.token_hex(32))')
python3 -B experiment.py "$main" "$candidate" "$results/held" --family braid \
    --freeze "$pin" --salt "$salt" "${options[@]}"
python3 -B system_report.py "$results/held" > "$results/held.json"
```

A modified configuration is a separate experiment. Once revealed, an
input cannot validate a policy learned from that input. The registration
hash detects accidental changes. It cannot enforce prior ignorance.
`--smoke` permits other operating systems for protocol development.
It suppresses latency comparisons and throughput. Ignore all clocks and
resource readings from smoke runs.

## What the contrasts identify

| Panel | Purpose and controls |
| --- | --- |
| reference | Contrast main and candidate using defaults, then the compact layout with default, fixed and adaptive policies. All nine query shapes. |
| cross | Full 2 × 2 × 2 on the candidate. Control or compact, cursor or packed intersection, weighted cells or product certificates. Four count shapes. |
| paths | Compare explicit rows, forward, reverse, heuristic, independent, both minimum-cardinality cover directions, paired, meeting, automatic choice, and weighted schedules on the primary query. |
| pricing | Compare intersection selection, posting threshold and gaps on the same compact store. |
| storage | Two builds of each layout. Isolate shared POS, adaptive encoding, their interaction, IRI packing, run encoding and optional fences. |
| contact | Hold the compact image fixed and compare paired, meeting and four contact treatments. A policy can fall back. |
| throughput | Separate fresh processes at one and four closed-loop clients. Prime each with a complete checked burst. |

The primary request is a weighted positive-length reachability count.
The other core counts are a three-list intersection, a star with repeated
witnesses and an unweighted path. Coalescing shared panel cells keeps
their union of queries once. Each half builds a new store for each layout.
The second half reverses both the build order and worker order and reverses
the warm query list. Two launches can expose drift but cannot establish a
stable process-level tail. Publish the number of independent launches.

## What is charged

* The build clock includes external construction. Verification has its own
  clock. Store size includes the dictionary, manifest and all four indexes.
  Child `wait4` records CPU, peak RSS, faults and block I/O. Sampled allocated
  space and temporary bytes can miss brief peaks. File digests must agree
  across repetitions and for every component unaffected by the flags.
* Each serial process opens a store after file-local eviction and a
  zero-resident `mincore` check. The first timed request always runs the
  primary query. Report post-open residency and startup separately. This is
  a cold **open** test. Opening may read pages. Before warm queries read
  the files in full and check residency before each request. No claim about
  device caches, CPU caches or cold first access to every triple follows.
* The HTTP clock includes loopback transport and reading a complete framed
  result. Embedded clocks come from separate ID and owned workers. A burst
  measures successful calls per makespan with validation after the burst.
  Failed priming or missing workers invalidate that throughput observation.
  Record priming separately. `/proc` snapshots bound process activity.
  The RSS high water is cumulative for that process.
* Diagnostics use another untimed ID worker. Distinguish row materialization,
  reservation peaks, spill, accepted packed inputs, path events, edges and
  scheduler nanoseconds from the primary timing measurements. An absent
  receipt is different from a measured zero. The memory log and pipe can
  arrive in either order. Join by request number and require complete logs.
* Persist every journal entry, answer and file checksum. Replay requires
  a contiguous schedule with the same boot, graph, oracle, statuses and
  typed bags. A failed worker leaves assigned but missed calls. Reports show
  these alongside timeouts, errors and mismatches. A missing completion
  record invalidates the run. Retain it separately and rerun in a new path.
* Nearest-rank percentiles describe successful requests. Report denominator
  and completion alongside each estimate. Form a per-query speedup from
  the geometric mean of paired median ratios over the two halves. Aggregate
  with equal query weight only within the same interface and cache regime.
  Show comparable and assigned counts. Withhold the all-assigned geometric
  mean if either half of a comparison is incomplete.

Run `python3 -B -m unittest test_experiment` with the path above. The tests
exercise registration, scheduling, file parity, diagnostic order, framing,
answer multiplicity, failed workers, residency and paired statistics.
