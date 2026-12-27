# Replay the native reader

Use the same [toolchain and trusted static zstd archive](../README.md) as the full layout rebuild. Verify the release manifest, review the sources and use a private workspace. Run these commands from the **layout directory** containing `native.py`. The reader requires the unmodified full profile. The small and rotated profiles are ineligible.

The portable tests exercise tiny graphs, stale profiles, missing outputs, shifted IDs and mismatched counters. They use Python’s standard library and never start a reader.

```sh
python3 -IB timing/test_native_timing.py
```

Set `WORK` to your existing private workspace and `ZSTD_LIB` to the trusted library directory. The first command creates the layout run. Skip it if this run already exists. Each new output directory must be unused. If your authenticated archive differs from the reference, supply the same `--zstd-sha256` on both commands.

```sh
python3 -IB native.py --full --out "${WORK:?}/main" --zstd-lib "${ZSTD_LIB:?}"
python3 -IB timing/native_timing.py --images "${WORK:?}/main" \
  --out "${WORK:?}/check" --zstd-lib "${ZSTD_LIB:?}"
```

The second command verifies all four images by size and digest, checks the compiler, rebuilds the original reader with [its measurement harness](meter.rs) and reconstructs the original request stream from [requests.csv](requests.csv). The reader modules remain unchanged. Only the entry point in the private copy changes.

A separate [reference calculation](check_answers.py) rebuilds the integer graph, verifies all 16 ordered projections, and evaluates the 4,542 requests without the Rust reader. It uses bisection into each predicate stream, selects globally ordered rows and checks subject membership from the shortest posting. It shares the graph generator with the layout rebuild. Each layout then checks every answer, including ordered scans, in an untimed process. Its 1,152 intersection counter vectors must equal the recorded [preflight values](intersections.csv). Allow memory for the full graph and both reference projections during setup. The reference process exits before any measurements.

## Optional new measurements

Reserve an idle host for one run. The following command repeats the checks and explicitly enables measurement. It leaves the published observations untouched.

```sh
python3 -IB timing/native_timing.py --images "${WORK:?}/main" \
  --out "${WORK:?}/repeat" --zstd-lib "${ZSTD_LIB:?}" --measure
python3 -IB "${WORK:?}/repeat/data/replay.py" --layouts "$PWD"
```

The [protocol](README.md) uses 32 query processes and 32 separate memory processes, one at a time. It checks all 1,162,752 measured answers after their respective sweeps. Individual calls and whole-sweep throughput retain separate clocks. The limits are 90 seconds per measured child and 1,800 seconds for the schedule. The first failure stops the repeat. Logs stay in the new directory. A valid measurement requires `data/results.json` and no `incomplete.json`.

Timings and memory depend on the machine, allocator and file cache. Setup touches all four images. Neither a cold cache nor isolated CPUs are guaranteed. On macOS the parent samples resident bytes through process task information. On Linux it reads the approximate `VmRSS` value from procfs. Peak RSS comes from `wait4` with platform-specific units converted to bytes. Compare layouts within one repeat and keep the original decisions separate.
