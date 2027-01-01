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
