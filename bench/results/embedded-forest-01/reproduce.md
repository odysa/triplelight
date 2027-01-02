# Replay

Use an assertion-enabled build on a little-endian host. This HDT reader is
specific to the trusted file below. Verify the digest **before** parsing.
Keep raw queries and the HDT outside the repository. Use a fresh directory
with the 240-line full.in prepared by the [prior extraction](../embedded-band-leaf-01/prepare.py)
from original.in. Set RESULT to this directory of published evidence and
HDT to the absolute input path. Use Python 3.11+ and C++20.

~~~sh
set -eu
set -o pipefail
echo "d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f  $HDT" | shasum -a 256 -c -
python3 -B "$RESULT/prepare.py" full.in "$RESULT/.." >spec
c++ -O3 -std=c++20 -I"$RESULT/../bridge-degree-residual-01" "$RESULT/forest.cpp" -o forest
./forest "$HDT" <spec >answer.tsv
cmp answer.tsv "$RESULT/answer.tsv"
~~~

For the embedded run use the **measured** pages binary and page.sh
from [the optional leaf experiment](../embedded-optional-leaf-01/reproduce.md),
including its four auxiliary files and exported DEGREE_DIR. This part
requires that private research base. The independent counter above does
not depend on the engine. Execute separately from the counter, without
other timing work. GROUP_BATCH is 1024. PAGE_MODE selects the harness
branch that controls the actual deadline and budget.

~~~sh
python3 -B "$RESULT/groups.py" full.in "$RESULT/.." >groups.in
sed 's/PAGE_MODE=bindings/PAGE_MODE=ids/' page.sh >group.sh
ARM=grow MIB=16 SECS=2 SLOTS=4096 bash group.sh allfullboth wide4off128 bindings-1024 <groups.in >groups.tsv 2>groups.err
~~~

The request timer includes the ID/count digest. Timeouts and timing
can vary. To replay the recorded checks, run from this evidence directory.

~~~sh
set -eo pipefail
c++ -O2 -std=c++20 -I../bridge-degree-residual-01 test.cpp -o "$TMPDIR/forest-test"
"$TMPDIR/forest-test"
python3 -B check.py | diff -u report.txt -
~~~

CI runs the ledger checks and small exhaustive tests on two-node graphs,
including loops, repeated relations, constants, chains, a reciprocal join,
and disconnected components. It compiles the reader without running the
large HDT scan. Individual query digests exclude key, tab and newline.

The first local scan with the center bitmap took 84.59 s with maximum
RSS 12,153,339,904 bytes as reported by macOS time -l. This includes
mapped pages. It is an offline verification cost. The scan without that
bitmap agreed on all 240 row counts.
