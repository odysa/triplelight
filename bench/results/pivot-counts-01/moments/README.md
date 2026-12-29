# Bounded pivot summary on a billion-triple graph

**A 1,299,113-byte sidecar took 111.155 seconds to build. The cgroup reached 12 GiB.** The screen settled 13 of 32 eligible whole-query row-limit decisions. An exploratory two-flag projection preserved every decision on this panel while widening 233 pair intervals.

[Results and ablations](RESULTS.md) separate the observed six-flag run from offline projections. One post-build statistics pass on an existing mapped V5 graph gives no comparison of ingestion, writable startup, planner quality, HTTP or embedded execution. There were no repeated timings or controlled cache treatments.

## Reproduce the tables

Run in this directory with standard-library Python 3.12 or 3.14.

```sh
shasum --algorithm 256 --check SHA256SUMS
python3.12 -IBS -Werror verify.py
python3.12 -IBS -Werror test_verify.py
```

The verifier checks the [aggregates](aggregates.json), regenerates the tables and compares report bytes. Mutation tests use in-memory copies. [Field definitions](FIELDS.md) explain the arithmetic. Authenticating the graph or repeating individual checks requires private inputs.

## Protocol and failures

- The supervisor failed before child launch because `io.stat` was missing. Only that missing field became optional. Block counters come from child usage and cannot establish physical device bytes.
- The successful attempt used one Linux cgroup, swap disabled, eight allowed CPUs, a 3,300-second deadline, one Rayon worker, phase tracing and a 64 MiB cache target. The build preceded the screen. No eviction was requested. One 4,096-byte page across six store files was initially resident.
- The harness checked boot, inventory, file identities and snapshot binding, held advisory locks and restricted writes to the run directory. The transfer included source pins and a recorded executable digest. The executable was unavailable for independent rehashing.
- Child RSS comes from `wait4`. Cgroup peaks are cumulative and include other processes and charged file cache. Sampling targeted 50 ms.
- Earlier checks retained a formatting failure also seen on the base, a chunking lint failure and a directory-width failure. Final scoped checks passed. Synthetic replay reconstructed fixtures, expected sidecars and bounds and checked independent binding counts.

## Evidence limits

The workload census uses a corpus-specific parser. Whole checks use matching private validation reports on two Python versions. The 26 exact lengths come from primary or calibrated HDT results. Calibration retained two earlier failed controls. Six Jena observations supply only a strict threshold. Lengths cannot establish binding equivalence.

Private replay reconstructed all reported pair intervals from the file and checked nesting along every one-flag refinement, covering 59,136 comparisons. Independent truth is unavailable for most pairs. Flag selection and bound composition comparisons are exploratory. A different flag order would need signaling beyond the projected file accounting.
