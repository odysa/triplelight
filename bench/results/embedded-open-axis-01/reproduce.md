# Replaying the open-edge pivot study

Run `python3 -B verify.py | diff -u report.txt -` with pipefail enabled here.
This reads the local ledgers, the preceding integrated schedule and the HDT
reference counts. No graph or network is needed for that check. Each arm line
reports completions, attempts, seconds across all requests, seconds inside the
hash consumer, completions per second, maximum tracked reservation in bytes and
process peak RSS in bytes. Pairs and timeout lines list subject first.

## Private engine replay

Use the graph and private reader build from the [integrated experiment](../embedded-integrated-01/reproduce.md).
Apply integrated.patch first, giving a2cbb19eda1899c66ef404b55a87c225d7809ee8.
Unpack source.zip from this directory. Each of its patches is an alternative
increment against that same integrated base.

* probe.patch is the exploratory forced-direction reader.
* measured.patch adds the physical policy and includes the orientation test
  and formatting applied after the release build. Neither affects release code.
* checked.patch is the final d48b5eaa7b1b168bb45fb479321a84f0c92feab1 delta.
  Clippy rejected a redundant error conversion in the measured version.
  The checked version removes the identity conversion. The two release
  binaries used in the study were built before that lint cleanup.

SHA-256 of the local macOS executables in probe and then measured order

~~~
26309ae1a5709734df67f5e23eb13d23a92bc1a6c77693c22b14b70a060e96f8
ba3148e9bee3e868a1decb267a04fa06994b6c9b1ce8ef042f0f23fc753d0c9a
~~~

Create a fresh working directory with the launchers, auxiliary files and
DEGREE_DIR as in the integrated run. Filter the original full.in by first
tab-separated field, preserving order and full query text. Use the selected
keys returned by verify.roster() to make the new full.in and hold.keys to
make hold.in. The latter cohort consists of original open ?x1 to ?x2
single edges with more than 2,097,152 and at most 8,388,608 reference rows.
Leave TIMEOUT, TRACE and DUMP unset. Use probe as pages for the first command
and measured as pages for all remaining commands.

~~~sh
python3 -B run.py probe
python3 -B ab.py adaptive
TIMEOUT=12 python3 -B reverse.py extended
python3 -B reverse.py repeat
python3 -B hold.py hold
TIMEOUT=12 python3 -B holdrev.py long
~~~

Each command starts two new persistent readers against the same graph and
alternates first position per request. The extended, repeat and long runs
invert first position. The OS cache is not cleared. The engine test suite ran
between extended and repeat. Report all errors and partial results, even if
their identities differ from the saved run. The CI report diff checks the
checked-in evidence only. Fresh timings will differ.

## Independent lexical replay of single_bgps/104

From a fresh measured directory with hold.in, page.sh, the measured pages
binary and auxiliary files, export DEGREE_DIR and HDT and run
`bash /absolute/path/to/lexical/replay.sh`. This script requires the original
trusted HDT and the repository scanner header. It emits raw terms locally.
Only digests and a redacted diagnostic log accompany the evidence. The
scanner targets the actual property and lexical shapes in this snapshot,
not arbitrary HDT encodings. The dump run includes decoding and stderr I/O.
Its time must not enter the performance comparison. CI checks linkage to
the timed ID stream and agreement of saved lexical receipts. Only a fresh
data replay can recheck the byte comparison itself.
