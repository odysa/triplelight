# Evidence replay and original engine runs

Run `python3 -B verify.py | diff -u report.txt -` here with pipefail enabled.
The checker reconstructs the roster from the previous full run. It verifies
the paired schedules, accounting and delivery keys, deadlines for successes,
cross-run ordered digests, independent counts and lexical receipts. The
diagnostics print request time in ms, peak tracked bytes and mapping traces.
Panel summaries print outcome counts, total seconds including failures,
completions/s, peak tracked bytes and process RSS bytes. Individual repeat
summaries end with median ms across attempts. CI does not rerun Wikidata.

For engine replay, use the [deferred build setup](../embedded-band-projection-01/reproduce.md)
through private revision 1ea3a4a5a30ba57db741fdfccbf2971158f4866b. Unpack
source.zip here into a fresh working directory. Apply either static.patch or
demand.patch against the same private base. The latter gives revision
03993aae304a776e42d403a3074ac8be2050da5d and includes test additions
made after the release build. SHA-256 of the local macOS binaries in
static then demand order

~~~
ad50c603cd8329823eb3cc908ddd0e4efcabc463e11fded85b9ba09fef1f5f2c
c000a58333e9ac308489b5e13eb760fecdef897bdabc5258e5fdb46a2810f6f8
~~~

Use the 1,253,567,798-edge graph and four auxiliary files from that setup.
Set DEGREE_DIR, HDT and RESULT (absolute path to this result in the repo).
Leave TRACE, DUMP and TIMEOUT unset. Save the complete pinned original
2,658-line input as original.in. Run from the fresh working directory.
Start with the static reader named pages.

~~~sh
python3 -B "$RESULT/prepare.py"
bash hot
mkdir pilot
mv off.tsv off.err full.tsv full.err hot.tsv hot.err pilot/
~~~

Replace pages with the demand build before running

~~~sh
bash trial
python3 -B run.py panel
python3 -B repeat.py repeat
bash "$RESULT/lexical/replay.sh"
~~~

Diagnostics allow 12 seconds per request. Paired experiments allow two
seconds including consumption. One request is outstanding at a time with
alternating first position, startup excluded. The OS cache was not cleared.
Individual histories and deadline crossings will vary on replay. The final
command scans pinned SPO data independently and compares sorted pairs. It
assumes the observed IRI and blank-node shapes on /283 and does not support
general RDF import. Its separate dump includes decoding and output time.
Raw terms remain local. The original lexical run overlapped unit tests,
outside all timed comparisons.
