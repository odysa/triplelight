# Replay the degree experiments

The two offline checks require Python 3.11 and the previous 1646 results.

```sh
d=bench/results/embedded-degree-memo-01
python3 -B "$d/check.py"
python3 -B "$d/panel.py"
```

These checks compare rows, weighted totals and SHA-256 digests of ordered
little-endian ID/count pairs with previously audited streams. They verify
consistency with historical references. They do not regenerate the HDT
answers or prove that every IRI was decoded correctly. Failure records
retain the number of delivered rows and are excluded from successful
answers. All attempts contribute elapsed time to throughput.

## Experimental source and measurements

Rebuilding requires the private 1646 engine at
`ef509bf964c476213a7c7d62b74a8a8d6692cb27`, its pages.rs consumer, auxiliary
degree files, graph and dictionary. Apply exactly one patch from source.zip
to a fresh checkout. The patches contain the executor changes relative to
that engine. They are not patches for current main. The 1646 consumer
belongs in bench/vldb/bridge/bridge_ids.rs. Build with rustc 1.100.0.

```sh
cargo build --release --locked -p triplelight --features server,incidence,degree-bridge --example bridge_ids
```

Use the original 1646 adaptive group configuration with TL_PICK=byte,
TL_PIVOT=chunk, TL_LINK_MEMO=1024, TL_LINK_COUNT=memo, TL_GROUP_ROUTE=adaptive,
TL_DEGREE_STATS=1 and TL_PACK_DEGREES set to the middle label of each mode.
The final 1024 in a mode label refers to consumer batch size. A full
table ignores the new packed branch. The old table is also the fallback
if no packed reservation is possible. The process graph-cache budget is
128 MiB, Rayon has eight threads and tracked query memory is 1 MiB.
Do not infer physical RAM from workspace counters.

* capacity uses capacity.patch and three resident ID processes in full,
  small, medium order. compact uses tiny.patch and full, tiny. In each
  case replace the consumer's deadline selection with 60 seconds, then
  submit 151, 435 and 144 one at a time. Start each case at process
  (zero-based case index + trial) modulo process count and wrap around.
  Use one trial for capacity and two for compact. Do not compare across
  builds. Both use the fixed graph digest in the stderr headers.
* panel uses tiny.patch and the unchanged 1646 consumer with its original
  two-second limit. Run all 29 derived groups in 1646 audit order with
  decoded output and delayed handoff. Rotate full, tiny, medium as above.

In each ID log the degree_memo records appear in query order. Calls
include hits. The negative field counts cached zeros. Bypassed counts
uncacheable insertion attempts. These still use the exact evaluator.
The workstation filesystem cache was uncontrolled and all runs are
single-client. Process RSS includes graph, dictionary and runtime.

Two more panel passes start fresh processes with tiny, medium, full.
Keep these three processes alive across both passes. Shift the starting
process forward once on pass two as in the ID runs. Thus each configuration
occupies each position exactly once per query. The second and third
passes share processes, so the three passes are not independent replicates.
The first panel was inspected before adding the other passes.

builds.txt gives the hashes of the three release executables in order
(capacity, compact, panel), then the relaxed and original consumer sources.
The executables and private source fixtures are not distributed. To
check stored artifacts without that checkout, run the scripts above
and verify SHA256SUMS from this directory.
