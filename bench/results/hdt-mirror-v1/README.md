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

## Failed first slot and revised I/O contract

[Attempt 01](attempt-01/receipt.json) is a failed measurement under
[the original registration](hdt-mirror-01.json). The importer returned
zero. The gate stopped before independent store validation and all query
launches because final `/proc/PID/io` was unavailable. The [log](attempt-01/build.log)
and all 21,293 [disk samples](attempt-01/build.jsonl.gz) remain available.
Reproduce the [incomplete reduction](attempt-01/failure.json) with

```sh
run=bench/results/hdt-mirror-v1/attempt-01
python3 -B bench/vldb/hdt_layout_check.py --failures "$run" | cmp - "$run/failure.json"
```

The sampled scratch peak was 38,439,272,448 bytes. Peak allocated output
plus scratch was 56,356,270,080 bytes, with a maximum interval of 106.612 ms.
These sampled peaks can miss short bursts. The terminal sample had
26,451,636,224 allocated output bytes and zero scratch. The live write
maximum was 219,132,329,984 bytes. Exit accounting reports 427,992,840
output blocks, or 219,132,334,080 bytes in Linux block units. The 4,096-byte
gap rules out substituting the final **live** value. The originals remain
null for the registered exit counters. No importer performance or
equivalence result is admitted from this run.

Use the historical driver `e13e86f2090eb6194f84459ba8f8cb5416835ead`
to check the original [protocol and release bundle digests](hdt-mirror-01.freeze).
The new mirror, `hdt-mirror-v2`, preselects `linux-wait4-blocks-v1`
for **every** phase of every arm. Standalone imports keep their original
strict procfs contract unless passed `--io-meter linux-wait4-blocks-v1`.
Never pool phases using different units or change the contract after
starting an arm.

[Linux 7.0 converts per-task counters](https://github.com/torvalds/linux/blob/v7.0/include/linux/task_io_accounting_ops.h#L18-L34)
into units of 512 bytes by truncating low bits. The kernel accumulates
[exiting threads](https://github.com/torvalds/linux/blob/v7.0/kernel/exit.c#L190-L199)
and [reports resource usage](https://github.com/torvalds/linux/blob/v7.0/kernel/sys.c#L1736-L1791).
Record both raw block counts and their byte equivalents. They are
kernel-accounted block I/O, which may differ from device traffic, file
sizes or application requests. Sub-block rounding is possible. Procfs
[access depends on a permission check](https://man7.org/linux/man-pages/man5/proc_pid_io.5.html).
When final procfs values are available, require exact agreement in this
campaign. Otherwise preserve null for those fields. No character or
syscall count is inferred. Require at least one complete live sample, a
positive input count for both cold phases, positive output for import,
and no observed byte maximum above the corresponding exit total. The
protocol can reject a run on a different filesystem or accounting model.

[Attempt 02](hdt-mirror-02.json) registers this change before replay.
The [new release and driver pins](hdt-mirror-02.freeze) keep the first
attempt's release binaries, order, flags, deadlines, reference, boot,
query schedule and resource settings. Three driver files change to
select, capture and recheck exit accounting. Registration is not evidence
of a successful import.
