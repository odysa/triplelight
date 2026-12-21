# Paired import and physical access on the derived WD graph

This directory registers the design before starting the import. This is
a separate construction block from the [full 2,658-query study](../vldb-wave75/).
A query gate on a newly built store can detect a changed answer on the
gate. It cannot establish full SPARQL equivalence.

```mermaid
flowchart LR
  subgraph Before
    A[One permanent snapshot] --> B[Compare two executables]
  end
  subgraph After
    C[One pinned HDT and one reference] --> D[Main then integrated then integrated then main]
    D --> E[Full native check and separate frame audit]
    E --> F[Same new reader on both layouts]
    E --> G[Current main reader on main]
    F --> H[Default and paired reachability]
    G --> I[HTTP and embedded Rust IDs]
    H --> I
    I --> J[Independent typed answers and retained failures]
  end
```

## Registration

The [driver](../../vldb/hdt_mirror.py) hashes each executable and the
relevant scripts. Both builds are release builds from pinned commits with
locked dependencies on the same Linux compiler host. Use the first clean
main build frozen after the synthetic block, and the same guarded
candidate as that block. On a different campaign choose new release
commits and register them before observing results. The same Linux boot
must host all four builds, validations and gates. Use an otherwise idle
worker. Baseline files, HDT and query sources stay read-only.

The [layout protocol](../../../docs/benchmarks-hdt-layout.md) defines
construction, trace and validation charges, I/O boundaries, overshoot
risks, native format checks and independent sampling. A refusal is a
result. Preserve all files outside the disposable `data` tree. Retain any
incomplete or partially checked attempts and record recoveries separately.
Only reclaim a new store after replaying its evidence and verifying a
second archive. Never reuse an output slot. A complete block must pass
the mirrored cold check. Failed residency attempts stay in the ledger.

Each completed import is followed by these [query gates](../../vldb/hdt_gates.py).

* On both physical layouts run the same integrated release with its
  default query settings, then force paired CRJ. Only the main layouts
  additionally run the frozen main binary with default settings.
* For each policy and each interface separately, request page eviction
  up to three times, then run a new process. Immediately follow it with
  another process without eviction. Reverse the order of policy and
  surface pairs on the second half of the mirror. This gives 40
  independent process launches with 30 assigned requests each.
* Record all six files' total resident bytes before and after each
  launch. Cold means zero observed resident bytes at process start.
  The immediate repeat measures reuse of OS state. It has a new
  application cache. Report partial residency and do not assume every
  request in a cold-start process is cold.
* The [Jena reference](reference.json) has 13 complete typed digests in
  this gate. All 30 queries, query digests, graph substitutions, memory
  limits, row limits, transfer limits, timeouts and failure counts stay
  visible. Surface-level percentiles are nearest rank over successful
  request wall times only. With 13 completions p95 and p99 both select
  the maximum. Process throughput counts verified completions divided by
  the whole worker invocation, including startup and failed requests.
  Report timeouts and resource failures. Reject mismatches, OOM, output
  drift, missing slots, duplicate slots and unverified successes.
* Use four Rayon threads. Give a worker 12 GiB with no swap, a 6 GiB
  cache, 1 GiB query budget, 60 seconds per query and 2 seconds grace.
  Cap the response at 100,000 rows and 32 MiB. Verification, driver
  hashing, page preparation and other arms are outside that invocation.

## Reproduction

Run on Linux with delegated cgroup v2, procfs, Python 3.11 or newer,
libzstd and a manager that can run the supplied [worker](../../vldb/hdt_workers.sh)
inside its own transient systemd unit. Prepare a fresh `$out` and keep
`$base/{store,source,wdbench.hdt}` immutable. Copy the two verified sets of
`triplelight-import-hdt`, `triplelight` and `wdbench-ids` to
`$out/bin/{main,integrated}`. Store the full commit and archive SHA-256
of each release in `$out/main.ready` and `$out/integrated.ready`.
Match them against the build logs and tar archives.

```sh
cp bench/results/hdt-mirror-v1/reference.json "$out/"
tool=bench/vldb/hdt_mirror.py
python3 -B "$tool" "$out" register "$(cat /proc/sys/kernel/random/boot_id)" "$(git rev-parse HEAD)"
pin=$(sha256sum "$out/protocol.json" | cut -d' ' -f1)
# Publish the complete protocol and its digest before running.
python3 -B "$tool" "$out" run "$pin" 1 "$base"
python3 -B "$tool" "$out" verify "$pin" 1
# Archive and verify each slot before continuing with slots 2, 3 and 4.
python3 -B "$tool" "$out" panel "$pin"
```

Offline inspection requires the registered driver, `reference.json`,
`protocol.json` and the arm folders with their logs, result, samples and
gate subdirectories. It needs neither the new store nor Linux. For
incomplete imports, run `bench/vldb/hdt_layout_check.py --failures` on
the retained arm folder and keep any outer launcher failure separately.
