# WDBench process startup and repeated queries

The [measured tables](report.md) cover ten registered C2RPQ cases, six requested CRJ policies and two interfaces. **432 of 480 scheduled calls matched the V3 typed reference.** The nine cases with complete answers on every arm include the empty answer for `c2rpqs/124`. The remaining case, `c2rpqs/143`, exceeded the output limits.

## Replay from the repository root

A full checkout and Python 3.10 or later suffice. Replay runs offline from the twelve archives, their [checksums](SHA256SUMS) and the repository's independent answer evidence.

```sh
python3 -B -W error -m unittest bench.vldb.wdbench.thermal_panel.test_replay
python3 -B -W error -m bench.vldb.wdbench.thermal_panel.replay
```

The [panel replay](../../vldb/wdbench/thermal_panel/replay.py) checks the checksum list and passes each archive through the standard [thermal audit](../../vldb/wdbench/paired_thermal_replay.py). That audit reconstructs the independent V3 answers, validates the input and process ledgers, recomputes each call's classification and checks the typed bags. The panel replay also checks a common boot, graph, binaries, settings and nonoverlapping campaign order. It checks complete answers across all arms including row count, bag digest and blank-node count. It then rebuilds [panel.json](panel.json) and [report.md](report.md) and compares both byte for byte. To inspect the generated files in a new directory, append `--out thermal-replay` to the second command.

## What the recordings support

The [collection protocol](../../vldb/wdbench/paired_thermal.md) used Linux workers from revision `83eafe4243f60b9a3620b5d4ee3261bd68a6db89` on the mapped 1,253,567,798-triple graph. Each worker used four Rayon threads, a 6 GiB cache, a 1 GiB query budget and a 12 GiB cgroup with swap disabled. Deadlines were 300 seconds for startup and 60 seconds per request with two seconds of grace. The output limits were 100,000 rows and 32 MiB. No worker recorded a cgroup limit event, out-of-memory event or kill.

**Pi** denotes the embedded IDs interface. Its requested policies ran in the order forward, reverse, heuristic, independent, paired and meeting. **Ph** denotes HTTP, which ran the reverse order. These are requested policies. This timing run collected no execution traces to confirm per-query dispatch.

Each case began in a fresh worker. All 120 prelaunch checks observed zero resident pages in all six store files. Startup includes a graph cardinality check that can bring pages into memory. The state of the cache when the first request began is unknown.

Each initial request had three scheduled repeats. A warm repeat requires a complete answer on every preceding call in that process. On the capped case, all 24 IDs attempts reported the expected 709,993 rows. These counts carry no typed-answer credit. Eighteen of those attempts followed a refusal. The six HTTP workers for this case stopped at the byte limit on their initial request, blocking 18 repeats. Blocked slots carry no measured duration.

## Reading the tables

The first and warm distributions use the nine common cases. The all-request rate includes time spent on refusals. The startup and peak columns include all ten cases. Each clock vector in `panel.json` is ordered as sum, median, p95 and p99 in nanoseconds. The native clocks use different boundaries across interfaces. Tables use request wall time. Worker lifetime includes startup, requests and teardown. Worker peak is the largest individual cgroup peak. The three cgroup event totals count limit events, out-of-memory events and kills in that order.

The [paired comparisons](../../vldb/wdbench/thermal_panel/report.py) subtract the corresponding forward wall total from each policy's three-repeat total for the same case and interface. Each case difference is divided by three. The overall difference divides the sum of the nine differences by 27. The omission range leaves one case out at a time. The ordinal range compares the nine matched cases at each of the three repeat positions.

Case resampling keeps each paired group of three repeats together. Integer convolution counts all 9⁹ ordered draws of nine cases with replacement, including equal sums with their multiplicities. The reported bounds are the nearest-rank 2.5th and 97.5th percentiles of the resampled mean differences. They describe sensitivity to case composition. The selected cases, single boot, fixed policy order and correlated repeats preclude population or causal conclusions. For the nine first requests, p95 and p99 both equal the maximum.

For example, removing `c2rpqs/234` shifts the warm reverse-minus-forward mean from +197.03 to −17.58 ms for IDs and from +230.04 to +11.36 ms for HTTP. The heuristic policy had shorter warm means than forward on eight of nine IDs cases and four of nine HTTP cases.
