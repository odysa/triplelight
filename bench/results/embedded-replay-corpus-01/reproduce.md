# Replay

Run in this directory with Python 3.11+.

~~~sh
set -eo pipefail
python3 -B -W error check.py | diff -u report.txt -
~~~

The checker reuses the integrated schedule and reference loaders.
It checks all five families in the pinned key order, timing, statuses,
digests, memory, admissions and complete request logs. The full.tsv
header was normalized from arm to mode to use that checker. All data
rows are unchanged. The boundary file uses the original arm header.

## New measurements

Start with the corrected [sparse replay guide](../embedded-demand-replay-01/reproduce.md)
through the cap build d610aa0899d949ccbc36ae04929ba8c71f0a4ace.
Use macOS, Bash, the pinned graph and auxiliary files. Unpack this
source.zip in a clean directory, export DEGREE_DIR and place pages,
directed.bin, eager.txt, trusted.txt, support.bin and
traineagerproduce.edges there. Use the complete original full.in from
the [integrated schedule](../embedded-integrated-01/reproduce.md).
See inputs.txt for the measured binary and input digests. The binary
hash can vary by build environment. Leave DUMP, TRACE and LIMIT unset.

~~~sh
set -eo pipefail
test "$(shasum -a 256 full.in | cut -d' ' -f1)" = e562c50cf4da4c8c8afbf1be53738b46add31390d681b75aa8998209e189289c
python3 -B run.py full 0
python3 -B boundary.py
python3 -B repeat.py boundary 0
~~~

The subset is selected after observing status changes. For fresh
runs the number of changes can differ. Skip the subset if none
changed. The archived checker pins the observed eight. The summary
rows report total attempts, states, elapsed request seconds,
completions/s including failures, successful nearest-rank p50/p95/p99
in milliseconds, maximum tracked request peak and maximum spill bytes.
The independent controls and old digests come from prior checked-in
results. New measurements do not run on CI.
