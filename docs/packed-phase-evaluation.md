# Scoped compressed reads in a native worker

The [earlier workspace proof](packed-bank-evaluation.md) assumed
the temporary buffer could shrink while the retained interval
was being written directly. This [registered experiment](packed-phase-protocol.md)
tests that assumption on the same native V5 fixture. It changes
only the acquisition. Both compressed and ordinary validation and
the five later replay phases use the original worker's paths.

## Before and after

```mermaid
flowchart LR
    subgraph Fixed
        A[Capacity C held for whole opening] --> B[One or three explicit views]
        B --> H[Temporary prefix and suffix with hole]
    end
    subgraph Scoped
        C[Ordered frame groups] --> D[Longest common capacity interval]
        D --> E[Release previous allocation]
        E --> F[Compact prefix and suffix]
        F --> G[Scalar or exact two or three views]
    end
    G --> V[Same CRC and ordered answer verification]
    H --> V
    V --> L[Publish completed lease]
```

For a group of width `g`, route `k` contiguous held bytes to
the unchanged lease. The new temporary prefix and suffix together
occupy `t=g−k` bytes. Scalar reads go directly to one contiguous
destination. A positional vector read uses two views when only
one outer slice is present and three otherwise. They take `v=32`
or `48` B respectively on the measured target. Every group allows
a temporary capacity in `[t,C−v]`. Extend each allocation phase
until the interval intersection would be empty, then request the
smallest capacity in the intersection. The prior vector leaves
scope before the next allocation. A scan of the directory plans
each phase without an auxiliary per-group array.

Pure held groups need no temporary space and no vector views.
When a mixed group receives a partial completion, the worker
advances only the views consumed and resumes at the physical file
offset reached. Unsupported vector submissions switch to scalar
continuations. An invalid extent, non-progress, integrity failure
or early cancellation cannot publish the lease. This study
compares counts and requested memory.

### Charge boundaries

* The fixed copy path builds one 16 B read view. The original
  vector path allocates a three-view array even if some slices
  are empty. Charge the largest explicitly live caller table
  during the operation. The direct path constructs exactly the
  views needed for a mixed group. The separately reported
  descriptor count is the number actually submitted to vector I/O.
* The allocator diagnostic uses the
  [existing isolated adapter](../bench/vldb/packed_study/batch_probe.rs).
  It forwards allocation requests to the system allocator and
  records requested byte counts. The opening includes the newly
  allocated lease. Replay starts with that lease already live.
  Its payload is reported separately. Decode temporaries or other
  requests during the measured interval count in process totals.
  Hash formatting, result emission and fixture setup occur outside.
* The local capacity tracks allocated temporary vector capacity
  plus the table alive during that phase. It excludes retained
  payload, other decoder state and the allocator diagnostic.
  Requested heap and table capacity are different metrics.
  No count measures kernel memory, physical stack layout,
  allocator rounding or RSS. Running a single test thread
  reduces process interference without proving its absence.

## What changed and where it failed

All 1,200 phases matched the independent Python V5 encoding, ordered
ID digest and aggregate. The 48 ordinary openings in each arm issued
452 native positional reads, transferring 7,067,220 B. The copy arm
additionally moved 2,455,032 B into leases in user space. Those
bytes went straight into the lease in all vector arms.

| Ordinary openings | Temporary allocations | Temporary capacity B | Heap requested B | Largest opening heap B | Vector calls | Descriptors sent |
|---|---:|---:|---:|---:|---:|---:|
| Fixed copy | 48 | 3,000,212 | 5,539,052 | 271,832 | 0 | 0 |
| Fixed vector | 48 | 3,000,212 | 5,539,052 | 271,832 | 54 | 113 |
| Scoped forward | 42 | 2,006,911 | 4,545,751 | 172,673 | 54 | 113 |
| Scoped aligned | 42 | 2,028,214 | 4,567,054 | 172,673 | 40 | 84 |

Scoped forward used 993,301 fewer requested heap bytes over these
openings, a 17.93% reduction against fixed vector. Temporary capacity
fell by 33.11%. The largest opening requested 36.48% less live heap,
and all 48 paired opening peaks fell. The six full-demand leases
required no temporary allocation.

**The maximum over acquisition and replay did not fall.** Counting
an already-live lease on replay, the common later high point was
271,832 B for each arm. Each arm retained the old full-scratch
allocation even on a pure replay hit. Per arm the 240 later ordinary
phases requested a further 8,266,830 heap bytes. The opening-only
peak reduction cannot be used as a whole-workload peak claim.

Descriptor minimization also had a cost. Against scoped forward,
aligned grouping increased heap peak on six openings, decreased it on
two and tied on forty. On `prefix` at cap 131,072 the live heap rose
from 133,343 to 172,673 B. Including the logical table but excluding
the lease and decoder gives the separate local capacity comparison
from the [earlier geometry](packed-bank-evaluation.md), with four
improvements and six regressions. A table change can affect this
local comparison even at the same heap capacity.

### Adversarial volume

With cap 8,383 B and a 443 B lease, each fixed acquisition
requested 8,826 B. In both scoped arms the maximum live heap was
still 8,826 B. The middle group's two temporary slices require
7,849 B and three views. They cannot coexist with either outer
allocation of 8,383 B within the logical cap. Releasing buffers
at each phase boundary keeps local capacity bounded while raising
total requested volume.

| Half-open frame range | Groups | Temporary allocations | Temporary capacity B | Total heap requested B |
|---|---:|---:|---:|---:|
| `1..26` | 2 | 2 | 16,232 | 16,675 |
| `1..39` | 3 | 3 | 24,615 | 25,058 |

The scoped logical peak is 8,383 B on both cases, compared to
8,431 B for the fixed vector path. This is the explicit downside
of fitting the descriptor table into the source allowance.

### Independent checks

The [anonymous receipt](../bench/results/vldb-packed-acquire/phase.json.gz)
has 200 acquisitions and 1,000 replay phases. It includes both
controller counters and allocator measurements. Every live delta
at phase return equaled the newly retained lease size, or zero on
replay. On all 432 phases reaching the final 97-row frame, the
additional heap request was exactly 2,328 B, consistent with 97
decoded triples of three 64-bit IDs. The other 768 had no residual
requested bytes. Every distinct temporary interval and capacity
was recomputed from the fixture independently of the Rust planner.

The compact-destination fault tests exercised all 9,180 positive
first returns on tiny layouts and all 1,996 positions through the
first four actual frames. Nine Rust tests across old and new paths
passed, including corruption, insufficient capacity, non-progress,
interruption, cancellation and unsupported vector fallback. Neither
ignored collection test ran during the fault-only invocation.
The subsequent registered scope run completed with no short read,
fallback or failed admission. The source was pinned before this run.
No elapsed-time comparison or deployment change follows.

* Source `d524cce5e2457a603c08d926d5c7f35e12333723`
* Worker `55604da6de0a72f3a92c847fd02d4727c064dbcd3e34761880aab295a73661df`
* Archive `870c5dac51a99ce30313e8d85e53c64a3e245e6e06d95c5487256408c772ed22`
* Report `0a6f4b14f6f9f6e829cc3367efb1c3699e59e78c85e6709dbdd145e7c4135bb6`

The measured worker used Rust 1.100.0, arm64 Darwin and one
low-priority test thread on a shared host. Python 3.14.5 ran the
independent verifier.

## Replay and recollection

Validate the compact anonymous record, including all answer hashes
and allocation intervals, without a native toolchain.

```sh
p=bench/vldb/packed_study
python3 -B "$p/phase_replay.py" > phase.json
shasum -a 256 bench/results/vldb-packed-acquire/phase.json.gz phase.json
python3 -B -m unittest discover -s "$p" -p 'test_phase*.py'
```

For native recollection, use a fresh worktree at the worker pin on
64-bit macOS or Linux. The stage script creates a private archive
and installs test-only modules in it. No allocator change is linked
into the production binary. Exact binary identity depends on the
host. A new platform can produce different allocator and partial-I/O
behavior. The collector retains raw diagnostics even on failure.
The verifier requires complete successful transfers for the matched
comparison.

```sh
p=bench/vldb/packed_study
t=$(mktemp -d)
bash "$p/phase_stage.sh" "$t/work"
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 RUST_TEST_THREADS=1 RAYON_NUM_THREADS=1
nice -n 19 cargo +1.100.0 test --manifest-path "$t/work/Cargo.toml" \
    --locked --release -p triplelight-storage --features pos-vectored \
    --lib --no-run --message-format=json-render-diagnostics > "$t/build"
worker=$(python3 -B - "$t/build" <<'PY'
import json,sys
items = [json.loads(row) for row in open(sys.argv[1]) if row.startswith("{")]
path, = [r["executable"] for r in items if r.get("target",{}).get("name") == "triplelight_storage"
         and r.get("executable")]
print(path)
PY
)
nice -n 19 "$worker" --test-threads=1 disk_index::reader::acquire_probe
nice -n 19 python3 -B "$p/phase_collect.py" "$worker" "$(git rev-parse HEAD)" "$t/run"
python3 -B "$p/phase_replay.py" "$t/run/phase.json.gz" > "$t/replay.json"
```
