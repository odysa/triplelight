# Reproduction and limits

Saved checks in this directory with pipefail enabled

~~~sh
python3 -B verify_order.py | diff -u report.txt -
python3 -B analyze.py .. | diff -u analysis.txt -
python3 -B compare_cost.py | diff -u cost.txt -
~~~

The [original reader setup](../embedded-full-order-01/reproduce.md)
specifies how to build from the private base, reconstitute full.in
from pinned WDBench, authenticate the graph and set up auxiliary
files. Use only integrated.patch in this directory's source.zip,
cumulative from 17d5a2585753788bcd3aa2fe0262f13b8f794562.
The integrated private revision is a2cbb19eda1899c66ef404b55a87c225d7809ee8.
The local executable used here has SHA-256
39cf4e73709c1f481737023f9180b4c90f9e3cc1eae5b49758eaffc94176a47f.
The archive contains no graph, queries, credentials or executable.

On macOS use a fresh directory with the two launcher files, full.in,
the private reader executable named pages, and the four auxiliary
files. Export DEGREE_DIR, leave DUMP and TRACE unset and run

~~~sh
python3 -B run.py full
~~~

Each request starts after the prior response. The two processes
alternate first position at each subsequent key. Each has its own
scratch directory. Aggregate time sums per-request nanoseconds
including unsuccessful attempts. Readers exclude startup and IPC.
The deadline includes the ID consumer. A timeout may report rows
already delivered and is never counted as complete. Success latencies
are nearest-rank quantiles and refer to different success populations.

The independent single-edge count audit, scratch constant checks and
historical lexical bags are linked by key and successful ordered ID
digest. The reciprocal reference uses the original projection from
the [ranked audit](../embedded-reciprocal-01/). Failed requests are
never credited. Neither the checks nor equal digests from one shared
implementation establish correctness on every original request.
No disk-cache reset, HTTP adapter, ingestion, or competitor run is
part of this experiment.
