# Reproduction

With pipefail enabled run `python3 -B check.py | diff -u report.txt -` here.
The checker imports the previous panel verifier. Top lines give completion
states, elapsed request seconds including failures, completions/s, maximum
tracked reservation bytes, process RSS bytes, and mean per-request peak
bytes. Diagnostic lines show key, route, state, rows, peak reservation bytes
and mapping traces. CI verifies the recorded evidence only.

Use the [multi-pattern setup](../embedded-band-leaf-01/reproduce.md)
through private revision 03993aae304a776e42d403a3074ac8be2050da5d.
Use a fresh working directory with full.in (240 rows), hot.in (four rows),
the same four auxiliary files and DEGREE_DIR. Unpack source.zip there.
The following patches apply to the private research code.

* Apply measured.patch alone for the panel and regular diagnostics.
* Alternatively apply checked.patch to the same base for revision
  43f88c6824d2cb47e0fc94b568f1f3c93df0b654 with formatting and unit tests.
  Add tight.patch on that revision for the benchmark-only cap in
  b2c88ea646fcdad83369c4a85a2f9dfc3019ce6f.

Build the two release readers as in the preceding experiment. The local
macOS hashes are in [binaries.txt](binaries.txt). Leave DUMP, TRACE and
TIMEOUT unset. Using the measured binary as pages run

~~~sh
python3 -B run.py panel
for arm in demand grow; do
  ARM=$arm TRACE=1 MIB=16 SECS=12 SLOTS=4096 bash page.sh allfullboth wide4off128 bindings-1024 <hot.in >"$arm.tsv" 2>"$arm.err"
done
~~~

Replace pages with the tight binary. The launcher tight.sh sets
TL_TIGHT_LEAVES=1, overriding the harness budget to 256 KiB.

~~~sh
mkdir tight
for arm in off demand grow; do
  ARM=$arm TRACE=1 MIB=16 SECS=12 SLOTS=4096 bash tight.sh allfullboth wide4off128 bindings-1024 <hot.in >"tight/$arm.tsv" 2>"tight/$arm.err"
done
~~~

Graph size 1,253,567,798 edges. The panel uses one outstanding request,
two persistent readers alternating first position, a two-second inclusive
deadline and a 128 MiB graph target per reader. Startup is excluded. The
OS cache remains warm. The two diagnostic budgets use separate builds
and processes. Keep fresh logs even when timing-dependent results differ.

For the separate direct pass, use a fresh directory with the measured
panel executable, the same 240 original requests and auxiliary files.
Change the arm pair in the supplied launcher and run it once.

~~~sh
sed "s/'demand','grow'/'off','grow'/" run.py >direct.py
python3 -B direct.py integrated
~~~

Run the saved check from this result directory with pipefail enabled.

~~~sh
(cd integrated && python3 -B compare.py | diff -u report.txt -)
~~~
