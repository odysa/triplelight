# Substituted-predicate follow-up

Seven additional direct properties replace the original predicate in
the same two-edge query. These are derived workloads on the same graph,
not additions to WDBench. See the [initial protocol](plan.md).
Each experiment uses four persistent readers of a single build,
rotates the first reader and reverses both query order and within-query
order on the next pass. The second pass uses fresh readers.
Readers never have concurrent requests. Use 16 MiB tracked memory
and a two-second deadline including ID hashing.

[First pass pair](first/report.txt) uses the ranked build. General
fallback completed 0/14. The shorter-tail plan completed 8/14. Dense
and ranked each completed 11/14. Both translation schemes timed out
twice on P26 and once on P3373. Per-request rankings differ. P17
used 12,868 tracked bytes for dense and 2,586,912 for ranked. The
small destination domain makes a direct table inexpensive, whereas
both role domains contribute to ranked masks.

The [independent HDT scan](reference.txt) reports shared-endpoint
edges, ordered reciprocal pairs including loops and the loop count.
In a separate 300 s per-query audit the ranked reader completed
1,046,305 bindings. Sort and compare the full two-column lexical bags,
preserving repetitions. All seven agreed. Each timed success is checked
against the audited ordered ID digest. Audit times include dictionary
decoding and diagnostic output. They are excluded from the two-second
performance comparison. The raw private dump is not distributed.

## Reproduce

From this folder with pipefail enabled

~~~sh
python3 -B check_panel.py first | diff -u first/report.txt -
python3 -B check_panel.py second | diff -u second/report.txt -
~~~

Follow the [parent setup](../replay.md) including the pinned HDT digest,
and set d to this published panel directory. Keep the parent's q.in.
From a fresh directory run the two independent scans with the same
trusted hdt.hpp. Both must give the same cardinalities.

~~~sh
python3 -B "$d/generate.py" q.in >panel.in
for tool in panel lexical; do
  clang++ -std=c++20 -O3 -I "$d/../../bridge-degree-residual-01" "$d/$tool.cpp" -o "$tool"
  "./$tool" "$hdt" >"$tool.txt"
  diff -u "$d/reference.txt" "$tool.txt"
done
unzip "$d/panel.zip"
~~~

Use the parent ranked patch for first and the cumulative project.patch
from panel.zip for second, based on the same private revision.
For each subdirectory, place the appropriate build as pages beside
page.sh, run.py, panel.in and the four auxiliary files. Export DEGREE_DIR.
Execute forward then reverse in each. The independent full-bag
audit runs only in first with the private .ref files from lexical.cpp.

~~~sh
python3 -B run.py forward
python3 -B run.py reverse
# Only in first
MAP=ranked MUTUAL=1 MIB=16 SLOTS=4096 SECS=300 DUMP=1 \
  bash page.sh allfullboth wide4off128 bindings-1024 <panel.in >audit.tsv 2>lexical.err
python3 -B "$d/output.py" | diff -u "$d/bags.txt" -
~~~

The two mode reports list outcome histograms, total request seconds,
maximum tracked reservation and peak process bytes. Per request they
list expected rows, then status and ms in forward and reverse order
for each mode in header order.

## Adaptation and output cost

The [second experiment](second/report.txt) keeps dense and ranked as
paired controls. Small uses the lower predicted payload size for each
request. Project uses the same decision plus a destination-indexed
column of compact keys saved during the support merge. This avoids
two role-key lookups per successful pair. It pays four additional bytes
per destination even when almost nothing is returned. Both policies
were designed after seeing the first experiment.

|Mode|Completed / 14|Summed seconds including failures|Peak reservation bytes|
|---|---:|---:|---:|
|Dense|12|14.2944|2,530,184|
|Ranked|12|14.7533|2,586,936|
|Small|11|14.5820|1,427,772|
|Project|14|12.4425|2,854,728|

Small reduced the maximum tracked space but lost a P3373 completion.
Project completed P26 twice at 1.854 and 1.838 s, close to the deadline.
P3373 took 1.029 and 1.129 s. Project increased maximum tracked space
versus dense and did not improve every request. The effect is driven
by high output. The sample is small, includes repeated properties,
and has no held-out validation for the second policy. Keep it opt-in.

## Packed projection

[Third comparison](third/report.txt) uses a fresh four-reader process
set. The previous project arm writes a full compact key at every common
destination position. Packed splits each key into a high quotient and
a low field of b bits. Mark the first destination of each quotient
run in a bitmap. Store the quotients in run order. Only access positions
known to be common. The inclusive rank of a run start mask through such
a position, minus one, selects its exact quotient. Concatenating the
stored low bits reconstructs the original compact key. A gap of
non-common destinations does not change the quotient of any marked
entry. No special sentinel value is needed in a low field.

Let U be the compact subject universe, S the physical source count
and D the destination count. Monotonicity prevents a quotient from
returning after it changes. There are at most min(S,D,ceil(U/2^b))
runs. Choose the minimum of the following bounds over b from 0 to 29
before allocating. Sizes below are bytes in addition to translation
and fixed workspace.

~~~
8 ceil(D b / 64) + 4 min(S,D,ceil(U / 2^b)) + 12 ceil(D / 64)
~~~

This is a bound on reserved payload, not allocator overhead or RSS.
The low-bit array pays even for holes. The tests cover zero-width
fields, every supported bit width, word boundaries and missing runs.
The initial build missed error propagation in the mask constructor.
The corrected code and explicit test error check passed 119 storage
tests, the packed fixture, Clippy and deslop.

|Mode|Completed / 14|Summed seconds|Peak reservation bytes|
|---|---:|---:|---:|
|Ranked|11|14.8495|2,587,040|
|Small|11|14.6952|1,427,876|
|Project|14|12.9702|2,854,832|
|Packed|14|12.7766|2,125,700|

Packed reduced the maximum reservation by 25.5% versus project.
It was slower in forward order and faster in reverse order. Both
readers had similar process peaks. This motivated the paired repeat.
The packed build is opt-in. This experiment concerns transient output
keys only. No new persistent index or index compression is claimed.

To rerun third, use the same private base and build with packed.patch,
page.sh and run.py from third/source.zip. Use the same panel.in,
auxiliary files and graph as above. For the repeat use paired.py
with this build and the same inputs in a fresh directory. Run
`python3 -B paired.py` once. For saved evidence checks use

~~~sh
python3 -B check_panel.py third | diff -u third/report.txt -
(cd repeat && python3 -B verify_repeat.py | diff -u report.txt -)
~~~

## Balanced repeat on the same seven requests

Two persistent readers process four shuffled blocks. Each block
randomizes reader order per predicate and then reverses the entire
schedule, balancing first position exactly. One request at a time.
The blocks share readers and warm caches. They are not independent
replicates. The same requests informed the implementation.

|Mode|Completed / 56|Total seconds|Completed/s|Peak tracked bytes|Process peak bytes|
|---|---:|---:|---:|---:|---:|
|Project|53|50.73849|1.045|2,854,832|239,124,480|
|Packed|56|50.30466|1.113|2,125,700|241,664,000|

All three timeouts were on P26 with 669,237 to 671,488 of 675,796
rows consumed. Partial outputs never count. Packed finished all eight
P26 requests with a successful median of 1,926 ms. This margin is
small. A 0.86% difference in total time is not convincing evidence
of faster execution. The completion count changes throughput.
Peak tracked bytes fell on every predicate while peak process memory
rose by 2,539,520 bytes. There is no demonstrated RSS improvement.
The [repeat report](repeat/report.txt) gives per-block elapsed seconds
and per-key success counts, median successful ms and maximum tracked
bytes. All successful ordered digests matched the independent bag
audit's reader stream. No new default is recommended.
