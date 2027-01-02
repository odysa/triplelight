# Replay

In this directory with pipefail enabled, run
`python3 -B check.py | diff -u report.txt -`. CI checks recorded evidence.
The original runs used a local Apple Silicon host and the 1,253,567,798
edge store. They used no remote compute. This is a warm, persistent-reader
experiment with uncontrolled filesystem caches and background activity.

For fresh runs start from the [decimal experiment](../embedded-digits-01/)
through private revision 59b0620225f88737da1f9211e33f8ed18e749cfe including
its test patch. Use a new run directory with the same four auxiliary files,
export DEGREE_DIR, and supply full.in and groups.in from the
[forest extraction](../embedded-forest-01/reproduce.md). Unpack source.zip
and apply measured.patch in the private worktree to reach
5fd6d61bbda94b9ee6aee35981bd3194de290673. Build bridge_ids as pages as
before. The measured macOS hash is in binary.txt. Additional tests are
separate from the measured patch.

Run serially. Do not set TRACE, DUMP, TIMEOUT or TL_TIGHT_LEAVES during
paired timings. Both paths keep the original owned decimal consumer.

~~~sh
python3 -B paired.py first 1
python3 -B paired.py second -1
python3 -B bindings.py panel
~~~

The first two runs use the native group ID/count sink, two seconds and
1 MiB. The last uses the binding sink, two seconds and 16 MiB. All three
use a separate reader cache. Each pair uses two processes and sends one
request at a time. The second grouped pass reverses which process goes
first at each position. Startup is excluded from request timers.
The archived source and timings compare two settings in the same
experimental binary. The public main branch alone cannot build that binary.

For the separate lexical audit set HDT to the pinned input file and
RESULTS to the absolute bench/results directory. In the fresh run directory
execute `bash "$RESULTS/embedded-driver-rows-01/lexical/replay.sh"`.
The audit mode has a 60-second interrupt, visits decoded IRI/count pairs,
and writes them outside the repository. The independent C++ scan counts
P27 and its square for subjects with P31 Q5, and separately counts P569 and multiplies
P569 and P570 degrees under that guard. A repeated fixed triple remains a
membership constraint. Sort both files in byte order and compare each
pair in full. No audit or sorting time is used for the timed comparison.

The additional tests.patch applies after measured.patch to reach
8e036cfb9e29c0ba93946b3d725fcc3cadc509be. Local verification included
126 degree storage tests, 41 focused execution tests, the execution
library suite (878 passed, 15 ignored), Clippy and deslop. The measured
build predates only the test additions. Run repeat.sh from the run
directory for the traced 126 follow-up. Pilot results are diagnostics
using TRACE=1 on 150, 512, 596, 513, 155, 434 in that order with the
prior decimal binary in owned mode (trace) and measured word mode
(word). Neither pilot belongs to a timed pair.
