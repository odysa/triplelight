# Audit and reproduction

Run from this directory with Python 3.11+ and assertions enabled.

~~~sh
set -eo pipefail
python3 -B -W error check.py | diff -u report.txt -
~~~

This replays the evidence on CI. For fresh timings follow the
[previous reproduction guide](../embedded-link-budget-01/reproduce.md)
to the private route revision 75832e9848bc2c3845f12eeac3fd239c83f9a2c1
without the output-loop or lexical audit extensions. Reuse its graph,
full.in and auxiliary files. Extract source.zip into a fresh run directory.
Place pages from each build at the indicated destination. Each build uses
a clean target and the same release command as the previous study.

| Cumulative patch | Private revision | Purpose |
| --- | --- | --- |
| volume.patch | fc8e5fb2f1bfc7b4e99ef9a44e71813a74437e30 | First executable in the run directory |
| test.patch | a541d3ee1b664dbb6020bf40377c6db62ed7e464 | Empty-driver test and volume test opt-in |
| parity.patch | 5d214f49ba2e1361312e5873f2f6c3ab7364748b | Second executable in parity/ |

Export E as the absolute path to this evidence directory, INPUT as
the previous full panel directory, DEGREE_DIR as the absolute graph
path and HDT as the pinned raw input. On macOS with Bash run the
following in the unpacked directory. Leave LIMIT, TRACE and DUMP unset.
The first 16 generated queries and eight additional cases are separate
from the original WDBench control. The new cases are appended to the
second timed roster. The second relaxed pass covers only the new cases.

~~~sh
set -eo pipefail
test "$(shasum -a 256 "$HDT" | cut -d' ' -f1)" = d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f
for d in . parity; do
  clang++ -std=c++20 -O3 -I"$E/../bridge-degree-residual-01" "$E/$d/counts.cpp" -o "$d/counts"
  "$d/counts" "$HDT" | diff -u "$E/$d/counts.tsv" -
  for f in eager.txt trusted.txt support.bin traineagerproduce.edges; do
    ln -s "$INPUT/$f" "$d/$f"
  done
done
python3 -B "$E/grid.py" >full.in
grep '^multiple_bgps/168[[:space:]]' "$INPUT/full.in" >>full.in
python3 -B "$E/parity/grid.py" >parity/new.in
cat full.in parity/new.in >parity/full.in
ln -s ../page.sh parity/page.sh
bash launch
bash verify
(cd parity && bash launch)
~~~

Each launch rotates three persistent readers by pass and query. Only
one request is active. The two-second deadline is cooperative. Relaxed
runs allow 240 seconds and exclude startup as in the timed panel.
The separate verify script allows 720 seconds for a single original
direction that exceeded the relaxed deadline. It is for checking the
answer only. Neither relaxed nor verification runs count toward timed
summary metrics.

The HDT reader computes each bridge key's incoming count and sum of
incident outer-list lengths. Summing incoming counts over keys satisfying
the type test with a nonempty guarded list gives the original point
demand. Multiplying each incident length sum by the corresponding
guarded list length and adding with a 128-bit accumulator gives the
independent result count. It uses no engine code. Answer comparisons
between directions additionally use engine binding bag digests. Within
an expected direction we check ordered digests against the fixed
controls. A matching order alone cannot distinguish plans with identical
output sequences.

Both executables passed the execution library tests, Clippy and the
structure check. The test-only patch covers an empty guarded driver
as well as singleton and repeated keys. From the second checkout run
the extracted focus and parity/focus scripts with Z and P42 pointing
to absolute log directories. They select the volume and parity paths
respectively and verify a named opt-in test actually ran.

Summary rows list the arm, requests, successes, timeouts, completions
per second including timed-out requests, mean and maximum tracked
request peak bytes and nearest-rank p50/p95/p99 milliseconds including
timeouts. Per-process RSS is separate. Paired state counts are ordered
fixed control then adaptive rule. The ratio is median adaptive/fixed
elapsed time on common successes. Per-key lines give the predicted
orientation, three relaxed milliseconds or timeout when collected,
then successes by arm over three timed passes. See TSV state fields
for partial results. No new relaxed timings were collected for the
first grid or 168 under the second build. The verification-only
retry overlapped preparation of the next build. Timed requests did
not overlap other benchmarks or builds.

## Post-hoc overlap check

Compile this independent diagnostic in the run directory. It counts
every B edge whose subject also has an A edge, even when the object
will fail the later guard. An eight-bit mask per HDT object counts
distinct probe keys for the eight predicate pairs. This temporary
oracle storage is outside every engine budget.

~~~sh
clang++ -std=c++20 -O3 -I"$E/../bridge-degree-residual-01" "$E/overlap.cpp" -o overlap
./overlap "$HDT" | diff -u "$E/overlap.tsv" -
~~~

The checker reports a retrospective completion count by selecting
one of the two fixed arms per query in the second build. It compares
the original demand to the reverse demand. This selection was made
after seeing the data. It has no measured planning or ingestion cost.
