# Embedded Rust JSON extension

The supplementary Rust projection uses the 53,375-triple graph, 15 queries, canonical integer reference counts and four order blocks described in [the original panel](README.md). It preserves the original Python and HTTP attempts unchanged. Only an independently verified receipt can add a Rust attempt.

| Interface | Start and stop of the query clock |
|---|---|
| Embedded Rust | Native query call through complete SPARQL JSON in an owned byte vector |
| Embedded Python | Binding call through complete UTF-8 JSON bytes |
| Loopback HTTP | Request dispatch through full response consumption and connection close |

Fresh stores are prepared in separate Python processes. Each Rust worker reopens its assigned store and waits for readiness. TripleLight uses its JSON API. Oxigraph parses and executes the SELECT, consumes every solution and finishes its JSON serializer. The native clock excludes opening, reading the query file, sending the result, grading, waiting for acknowledgment, dropping the final buffer and closing the database. A graph COUNT gate precedes two full sweeps. The parent checks each answer before permitting the next query. These pauses change spacing between calls. Process state is shared across sweeps. These observations cannot isolate programming-language overhead or establish cold-cache behavior.

## Replaying an acquired extension

With Python 3.12, use the independently recorded projection digest in the final command. This step needs only the public files.

```sh
python3 -IBS test_replay.py
python3 -IBS test_rust_replay.py
python3 -IBS rust_replay.py --pin "${RUST_PROJECTION_SHA256:?}"
```

When an acquisition has been projected, `rust.json` contains one record per submitted attempt in acquisition order. `rust-results.md` gives the corresponding tables. Each start preserves the two stage exit codes when available, readiness, terminal frame status, one gate and two ordered arrays of 15 assignments. A pair holds native nanoseconds and the graded integer count. A null cell is ungraded. The marker `different` records a complete response that failed the typed reference comparison. An interrupted frame cannot earn an exact grade.

A qualifying attempt needs eight successful starts, eight exact gates, 240 exact SELECTs, valid worker intervals, closed transcripts and clean worker exits. Any failure suppresses durations for the entire attempt, including its completed prefix. Matched counts remain visible with a null duration. The terminal state describes the transcript. A closed transcript alone cannot establish a successful worker exit.

The statistic, block schedule, nearest ranks and service-time calculation follow the original panel. Ratios and rate estimates remain separate by interface and attempt. They measure service on this specific aggregate workload. Public replay checks reduced counts and recomputes tables. Only private receipt inspection can check typed JSON, native offsets, stage intervals and receipt identity. The archived stream does not capture acknowledgment bytes or prove how the executables were built.
