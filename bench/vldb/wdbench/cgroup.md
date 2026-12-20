# Optional Linux worker isolation

This mode needs a [unified cgroup v2](https://docs.kernel.org/admin-guide/cgroup-v2.html)
mount at `/sys/fs/cgroup`, including `memory.peak`, `memory.swap.max`,
`memory.oom.group` and `cgroup.kill`. Supply a delegated parent with no
direct processes, the memory controller enabled for children and permission
to migrate processes into those children. Enable the I/O controller if
available. Run trusted binaries in a dedicated delegation.

## Scope of the limit

```mermaid
flowchart LR
  subgraph Before
    A[Supervisor] --> B[Worker with query budget]
    B --> C[Cache and other process memory outside that budget]
  end
  subgraph After
    D[Driver in sibling group] --> E[Create a new worker leaf]
    E --> F[Set memory limit and disable swap]
    F --> G[Start the worker and limit all descendants]
    G --> H[Record resources, reap and clean up]
  end
```

[Linux fixture results](../../results/wdbench-fixtures/linux-worker.txt)
use the HTTP and ID binaries from `aa240c8a`, four Rayon threads and the
driver from `5beffd50` on an x86-64 `n2-highmem-4`. All eight checks passed,
including a forced kernel kill, a timeout, a descendant process, scratch
cleanup, restart and successful execution against a tiny local store.
The two SHA-256 lines identify the tested binaries. The
[offline fixtures](../../results/wdbench-fixtures/reference.txt)
also cover the reference graph view and blank-node protocol. That suite
skips the three delegated cases exercised in the Linux run. The logs
omit connection details and local paths. These checks establish harness
behavior only. They do not measure WDBench performance or establish that
two versions of its graph are equivalent.

## Temporary service example

From the checkout root, use Bash and set `http` and `ids` to the absolute
paths of the two release binaries. This example uses a transient
[systemd service](https://www.freedesktop.org/software/systemd/man/latest/systemd-run.html)
in the default system slice. It runs as the calling user, puts the
supervisor in a sibling cgroup and writes only within the new
[delegated subtree](https://systemd.io/CGROUP_DELEGATION/). It requires
permission to launch the service. Set `RAYON_NUM_THREADS` explicitly to
override the example's two worker threads. Set `TMPDIR` to a writable
disk-backed scratch directory when testing spill.

```bash
run_wdbench_delegated() {
    sudo systemd-run --quiet --wait --collect --pipe \
        --uid="$(id -u)" --gid="$(id -g)" --working-directory="$PWD" \
        --setenv=TMPDIR="${TMPDIR:-/tmp}" --setenv=RAYON_NUM_THREADS="${RAYON_NUM_THREADS:-2}" \
        --unit="tl-wd-$$-$RANDOM" -p Delegate=yes -p OOMPolicy=continue \
        /bin/bash -eu -s -- "$@" <<'UNIT'
group=$(awk -F: '$1 == "0" {print $3}' /proc/self/cgroup)
case "$group" in /system.slice/tl-wd-*.service) ;; *) exit 1 ;; esac
parent="/sys/fs/cgroup$group"
mkdir "$parent/driver"
printf '%s\n' "$$" > "$parent/driver/cgroup.procs"
printf '+memory\n' > "$parent/cgroup.subtree_control"
if grep -qw io "$parent/cgroup.controllers"; then
    printf '+io\n' > "$parent/cgroup.subtree_control"
fi
if [ "$1" = check ]; then
    export WDBENCH_CGROUP_PARENT="$parent" WDBENCH_HTTP="$2" WDBENCH_IDS="$3"
    exec python3 -m unittest discover -s bench/vldb/wdbench -p test_cgroup.py -v
fi
exec python3 bench/vldb/wdbench/run.py --cgroup-parent "$parent" "$@"
UNIT
}

run_wdbench_delegated check "$http" "$ids"

run_wdbench_delegated "$src" "$store" "$work/limited-gate" \
    --http "$http" --ids "$ids" --suite gate --cgroup-memory-mb 4096 \
    --cache-mb 1024 --memory-mb 512 --reference "$work/derived-gate/reference.json"
```

The check uses an invented one-triple graph and a synthetic worker. It
intentionally requests 128 MiB only after checking a 64 MiB limit and
zero swap in the child. It also tests a hung worker with a descendant
and an unfinished spill. Confirm that none of the delegated tests are
skipped. Use the [main instructions](README.md) to prepare the inputs
for the second invocation. Use fresh directories for every measurement.

## Boundaries and receipts

Each process start gets a new leaf. The launcher writes and checks the
requested `memory.max`, zero `memory.swap.max` and `memory.oom.group=1`,
then moves itself into the leaf before executing the worker. The
supervisor checks membership and limits outside the query timer. It
refuses a missing controller, a lower visible ancestor limit or an
unavailable required metric. A worker start failure terminates the
run and leaves unattempted cases in the denominator.

* `receipt.json` records the requested controls under `cgroup_v2`.
* `cgroups.jsonl` records each worker after reap. Join it to
  `samples.jsonl` by `(mode, start)`. The `ready` snapshot includes
  startup and the graph-size check. It is null for a failed start.
  `final` includes cleanup. A supervisor-initiated termination can
  produce a negative `worker_exit` even for `reason=complete`.
* A request's `cgroup` object reports `current_bytes`, `anon_bytes`
  and `file_bytes` just after the exchange. `peak_bytes` is the
  **worker lifetime** peak through that boundary. The `*_delta` fields
  measure changes in limit events, OOM events, OOM kills, major faults
  and device reads across that exchange. Unavailable or decreasing
  optional counters yield null. Read bytes sum the reported device
  `rbytes` in `io.stat`. They exclude cache hits and can include
  multiple layers of a storage stack.

The supervisor distinguishes `startup_failure`, `startup_timeout` and
`startup_oom`. A query with a kernel-recorded OOM kill is `worker_oom`
and has no answer digest. The kernel counters are checked again after
reaping an aborted worker. An engine `memory_limit` and a supervisor
`client_timeout` remain separate outcomes. On abort the supervisor
reaps the process, kills surviving descendants in that leaf, removes
the empty leaf and spill directory, and starts fresh for the next case.

Charged file cache contributes to memory use. Shared pages may already
belong to another cgroup, and ancestor contention can reduce available
memory. A new worker does not guarantee a cold page cache. An OOM kill
counter alone does not identify which limit triggered the kill. Record
the machine, competing activity, cache policy and every restart.
