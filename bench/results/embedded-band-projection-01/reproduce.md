# Reproduction

Run the following here with pipefail enabled.

~~~sh
python3 -B verify.py | diff -u report.txt -
~~~

The first twelve lines give per-request milliseconds, ranks, selects, steps,
page reads and hits. Work counters are differences of consecutive cumulative
snapshots in one process. Subsequent arm lines give successes, attempts,
total seconds, completions/s, median and maximum first-batch ms over all
attempts, peak tracked bytes and process peak RSS bytes. Timeout rows include
the HDT reference count then each state and delivered count, control first.
A partial stream never counts as complete.

## Engine runs

Use the private research base, graph authentication, full.in and hold.in
from the [axis replay](../embedded-open-axis-01/reproduce.md). Start from
its checked.patch revision d48b5eaa7b1b168bb45fb479321a84f0c92feab1. Apply
either eager.patch or deferred.patch from source.zip against this same base.
Both patches include the focused tests. The eager patch also includes
formatting and test-only changes made after its release build. The deferred
patch reproduces revision 1ea3a4a5a30ba57db741fdfccbf2971158f4866b.

Release executable SHA-256 values for eager and deferred, respectively

~~~
41856e146fb9c168b4ece8d071884daea9ff79009427ac3ce9337a3d24b878e6
2a43553e125200a743d93923ea7f145e1a3d4cecf484d92d60d61af99c192d07
~~~

Use the matching macOS executable named pages and the four auxiliary files.
Export DEGREE_DIR. Leave TIMEOUT, TRACE, DUMP and J unset. Unpack source.zip
in a fresh directory. With the eager build run

~~~sh
bash prepare.sh
bash probe
for f in ab holdab rev holdrev; do python3 -B "$f.py" "$f"; done
~~~

Replace pages with the deferred build. The storage and execution tests,
Clippy and deslop ran between campaigns. Run

~~~sh
for f in dab dholdab drev dholdrev; do python3 -B "$f.py" "$f"; done
TIMEOUT=12 python3 -B dholdab.py long
~~~

The local 1,253,567,798-edge graph was warm, with a 128 MiB graph target
per reader. Each paired command starts two new persistent readers. One
outstanding request at a time, alternating first position, inverted on rev.
The hash consumer runs inside the deadline. Keep all fresh logs, including
differences from the saved timing-dependent outcomes. CI checks the
committed measurements without timing a new reader.

Every complete result must match independent HDT counts and the earlier
physical reader's bag screen and ordered ID digest. For a separate full
lexical comparison set HDT to the pinned file and run the absolute path to
lexical/replay.sh with bash from the deferred run directory. It writes raw
terms only in lexical-run. The pinned SPO scanner assumes the specific
lexical shapes of these three properties. The comparison preserves
duplicates. Decoding and writing all bindings is outside the timing study.

To reconstruct the failed /122 comparison, reverse lexical/escape.diff on a
copy of open.cpp. Run the scanner on P281 with count 1836329 and sort with
LC_ALL=C as in replay.sh. Compare to the unmodified reader dump. The first
hashes refer to this earlier raw format. After checking each differing
literal body, we reran the complete scan from the pinned file with the
corrected formatter. Format assumptions are deliberately limited to plain
literals, IRIs and blank nodes occurring in this panel.
