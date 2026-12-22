# How much does a single copy cost to traverse?

In this [generated example](example.json), three experimental readers reconstruct all six
orders. All three still sort rows.

| Layout | Payload B | Navigation B | Replica B | Framing B | Index B | With shared files B | B/triple with shared files | Checked orders |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A, production four-index store | — | — | — | — | 251,049 | 272,895 | 10.423 | 6 |
| D, succinct | 33,000 | 4,040 | 0 | 168 | 37,208 | 59,054 | 2.256 | 6 |
| E, occurrence tiles | 29,223 | 6,042 | 0 | 7,415 | 42,680 | 64,526 | 2.465 | 6 |
| F, sampled predicate catalog | 57,952 | 11,448 | 2,576 | 271 | 72,247 | 94,093 | 3.594 | 3 |
| P, point permutation | 63,088 | 13,176 | 3,080 | 577 | 79,921 | 101,767 | 3.887 | 6 |

The denominator is 26,181 distinct triples. The generator combines a
modular pattern and two hubs, repeats every thirteenth triple and shuffles
with a fixed seed. Its 4,000 subjects, nine predicates, 4,937 distinct
predicate-object pairs and small ID ranges make the graph unusually
compressible. Do not extrapolate these ratios to Wikidata.

Only A is an installed snapshot. We charge the actual A dictionary
(21,676 B) and manifest (170 B) to each image. The replacements have
no independent manifest or SPARQL service in this experiment. Production
conversion could require more metadata. File lengths exclude filesystem
allocation rounding. D and E emit component counters. For F and P the reader
walks the [packed column descriptors](columns.json), charges predecessor
samples as replicas and counts the word padding in each column. A zero in
the replica column still permits reverse navigation structures encoding
information about edges.

## Work deferred to queries

| Order | A rows regrouped by sort | D sorted | D buffered | E sorted | E buffered | F sorted | F buffered |
|---|---:|---:|---:|---:|---:|---:|---:|
| SPO | 0 | 0 | 0 | 25,102 | 49,568 | 31,279 | 31,584 |
| POS | 0 | 0 | 0 | 4,825 | 29,933 | 0 | 0 |
| PSO | 0 | 0 | 0 | 5,321 | 29,583 | — | — |
| OSP | 0 | 26,181 | 26,181 | 33,833 | 59,287 | — | — |
| SOP | 22,244 | 26,181 | 26,181 | 33,822 | 60,896 | — | — |
| OPS | 18,298 | 0 | 0 | 24,698 | 50,094 | 0 | 0 |

P preserves the three direct scans SPO, POS and OPS without sorting or
buffering a row in the scan counters. It sorts and buffers 26,181 rows
on SOP and OSP and 4,504 entries on PSO. The [point image headers](point-columns.json)
include the empty staircase descriptors. The point image costs 7,674 B
more than F. On the three common orders P records lower nominal reads
on POS and OPS and higher nominal reads on SPO. P also emits validation
reads at open under the footprint build. These are distinct from scan
reads.

These are cumulative counters. A row can appear more than once.
A dash marks an unsupported order in this panel. D avoids sorting
on four orders, yet its counters charge 37,853,360 logical bytes on
OPS alone. E reorders 24,698 rows for OPS. Its peak head queue on this
order takes 129,168 B, more than the entire image. Each implementation
counts logical accesses differently. We cannot infer cache misses or
physical reads from these counters.

## Reproduction

Use a full clone with the remote evidence branches fetched, Rust
1.100.0 and Python 3.11 or later. The [builder](../../vldb/unified/trial/bridge_build.sh)
extracts the registered sources and checks the shared contract.

```sh
set -eu
r=bench/results/unified-comparisons
t=bench/vldb/unified/trial
out=$(mktemp -d)
bash "$t/bridge_build.sh" "$out/suite"
python3 -B "$t/bridge_example.py" "$out/suite/tools" "$out/example"
cmp "$out/example/example.json" "$r/example.json"
cmp "$out/example/F/build/columns.json" "$r/columns.json"
cmp "$out/example/P/build/columns.json" "$r/point-columns.json"
python3 -B -m unittest discover -s "$t" -p test_order_physical.py
```

Python takes A's SPO IDs, sorts all six permutations and compares every
byte with each strict native stream. D, E, F and P each consume fresh
streams and check every key and EOF on supported orders. This detects
order loss and duplication. It cannot detect a term substitution common
to all A indexes. Only deterministic output enters the fixture. There
is no timing or cache treatment here.

## Separate Linux comparison

The [driver](../../vldb/unified/trial/bridge_run.py) requires a
preregistered boot, binaries, source hash census, worker preflights
and driver digests. Each process has a 24 GiB address-space ceiling.
Sampled live RSS is a lower bound on the peak, and shared pages can be
counted twice. Wait4 gives individual process maxima. Record sampled
temporary files separately from output length and minimum free space.

A streams each logical order to an independent SHA-256 process. D needs
POS followed by SPO, E needs SPO and F and P need SPO followed by POS. Both
source processes and the comparator are included in wall time. SOP and
OPS use a charged bounded regroup on A. The comparator never treats a
missing order or an admission refusal as a completed scan. Report
construction from native streams separately from raw RDF ingestion.
Charge F's prior source census separately before quoting a total.

Cold and warm label the named index inputs and the candidate image at
entry. The Linux observer maps at most 16,384 pages at a time,
64 MiB with the registered page size. It counts the final partial
page and closes one window before starting the next. This avoids
charging an entire relation against the observer's address-space
limit. The count spans the sampling interval and can change as
soon as each window closes. Neither policy controls CPU
or device caches. Compare the two treatments separately. A checksum
pipeline and a pipeline with a concurrent reconstruction worker can
overlap I/O differently. Subtracting their wall times cannot isolate
operator latency.
