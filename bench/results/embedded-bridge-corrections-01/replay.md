# Rechecking the observations

Run `python3 -B bench/results/embedded-bridge-corrections-01/check.py`
from the repository root. This offline check needs only Python and
the earlier grouped receipts. It joins every timed success to the 1646
ordered ID/count digest, validates the rotation and records incomplete
prefixes separately. All three audit runs also compare the sorted
IRI/count hashes with the independent [HDT references](../embedded-star-groups-01/decoded.sha256).
This checks recorded evidence. CI does not rebuild the graph or run the private engine.

## Local reproduction dependencies

The archive contains a crate patch against research commit
`ef509bf964c476213a7c7d62b74a8a8d6692cb27`, the consumer, launcher,
measurement driver and digest script. The underlying private tree,
degree store, query text and auxiliary inputs are not bundled.
The final local revision is `0efa37158cc2dea49646e4e3218c60018abce0ae`.
See builds.txt for binary and input fingerprints. On that base, apply
composed.patch and copy pages.rs to bench/vldb/bridge/bridge_ids.rs.
Build with CARGO_INCREMENTAL=0 and the following command.

```sh
cargo +1.100.0 build --release --offline --locked -p triplelight \
  --features server,incidence,degree-bridge --example bridge_ids
```

Use a fresh directory on macOS with the example binary named pages,
the unpacked scripts, support.bin, traineagerproduce.edges, trusted.txt,
eager.txt and both rosters. Each input line contains a key, tab and
single-line SPARQL. Use the [group roster](../embedded-star-groups-01/roster.tsv)
in order, projecting the indicated variable and COUNT(*) AS ?n grouped
by it in all.in. Use 151, 435, 144 in that order in timeout.in.
Export DEGREE_DIR pointing at the authenticated graph and W pointing
at the public checkout for verify.sh.

```sh
mkdir -p out scratch
python3 -B measure.py confirmed timeout audit-lift-1024 1
bash verify.sh
python3 -B measure.py panel all decode-off-1024,decode-thin-1024,decode-lift-1024 3
```

The audit has a 60 s deadline and writes decoded rows. The preliminary
audit and review files retain two earlier builds during development.
The first failed structural checks for dependency cycles and excessive
interface breadth. The second still exposed too much through generic
storage. The final version keeps star access and its monotone cursor
together and separates counted output from rank traversal. Only the
final binary supplied panel timings.

Each mode opens a distinct resident process in fixed order. One client
submits a single query at a time, rotating the first mode by query and
trial. No cache flush, CPU pinning or cold-start control. Construction
reads can warm the graph. Elapsed engine time includes consumer handoff,
digesting and IRI decoding. Decoder time overlaps production and cannot
be subtracted to recover producer time. The two-second deadline is
cooperative. Memory reservations exclude shared graph and dictionary
state. The measured correction allocation is additional snapshot state,
outside both the graph target and query budget. Process peak RSS includes
startup. Zero query spill does not measure temporary disk used for the
separate audit and sort.

## Relaxed ID versus decode follow-up

Use the same setup in another fresh directory. In pages.rs, set
`let secs = 60;` unconditionally in place of the audit-only deadline
selection. This is the only source difference in local diagnostic build
`aa39048d2d4979ab9304e6a4aefa942aad1ad3e3`. Both modes still hash the
complete ID and count stream. Neither writes row files.

```sh
head -1 timeout.in >focus.in
python3 -B measure.py relaxed focus ids-lift-1024,decode-lift-1024 4
```

Run the offline checker from the public repository root.

```sh
python3 -B bench/results/embedded-bridge-corrections-01/focus/verify_focus.py \
  bench/results/embedded-star-groups-03/pivot1646.tsv
```
