# Replay on the private snapshot

For a saved-data check run `python3 -B verify_pairs.py` in this folder
and compare to report.txt. The check uses sibling audits of the
three-column requests. No raw query or answer files are distributed.

Use the [reader setup](../embedded-projected-leaves-01/replay.md).
Start from private 17d5a2585753788bcd3aa2fe0262f13b8f794562,
including its original bridge_ids example. Create separate worktrees
and target directories for audit and paired. Each patch in source.zip
is cumulative from that revision. Set variant accordingly, d to the
absolute directory of this result and DEGREE_DIR to the authenticated
graph directory.

~~~sh
unzip -p "$d/source.zip" "$variant.patch" | git apply -
export CARGO_TARGET_DIR="$PWD/target-$variant" CARGO_INCREMENTAL=0
cargo +1.100.0 build --release --offline --locked -p triplelight \
  --features server,incidence,degree-bridge --example bridge_ids
~~~

Copy the audit executable as pages and the paired executable as pages2
in a fresh macOS run directory with the same private auxiliary files.
The consumer is restricted to this roster, using the presence of ?x3
to select two or three columns and verifying the column mapping. The
reference scanner is specific to this pinned little-endian HDT. Leave
assertions enabled. Set src to the private WDBench source root, hdt
to the HDT path and repo to the repository root.

~~~sh
mkdir scratch
python3 -B "$d/roster.py" "$repo/bench/vldb/wdbench" "$src"
cp "$d/../bridge-degree-residual-01/hdt.hpp" "$d/oracle.cpp" .
test "$(shasum -a256 "$hdt" | cut -d' ' -f1)" = d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f
clang++ -std=c++20 -O3 oracle.cpp -o oracle
/usr/bin/time -l ./oracle "$hdt" <"$d/spec.txt" >counts 2>oracle.err
unzip -p "$d/source.zip" trace.sh >trace.sh
SLOTS=4096 DUMP=1 SECS=300 bash trace.sh allfullsparse wide4off128 bindings-1024 <pairs.in >audit.tsv 2>audit.err
bash "$d/sort.sh"
unzip -p "$d/source.zip" page.sh >page.sh
unzip -p "$d/source.zip" run.py >run.py
bash "$d/panel.sh"
~~~

The first scan of the HDT collects bridge edges and tests fixed guards.
For every matching subject it emits all corresponding two-column rows.
The sorted lexical bag from the embedded ID consumer must match, including
multiplicity. The subsequent timed runs must reproduce the audited ID
digests. Logs from the trace configuration are evidence of path selection
only. Timing excludes process and reader initialization.

We added a separate, post hoc order check after observing large
differences on the first /344 sample. Run from the same directory.

~~~sh
unzip -p "$d/source.zip" once.py >once.py
SECS=120 python3 -B "$d/cold.py"
~~~

Each order runs twice with fresh processes. Query storage starts
without a center record. This does not flush OS caches. For each
direction alternate which method goes first at each position.

The report prints total milliseconds, maximum resident bytes for the
reader process and maximum tracked query reservation per arm. Query
lines print the ID, first observation in ms and the median of subsequent
observations if any. Builders and followers denote first and second
positions in each pair, including for the uncached control.

| Variant | Research revision | Measured executable SHA-256 |
|---|---|---|
| audit | 752b01e11121de2c773418adf5b78a2076f4a95e | 465232c573a71e16499a9b50143fd8463a7e2d01778a724161f2ed68fcc9626b |
| paired | 52dbf6b4164518dace682a9daf20fa77fe085670 | 0eeaf4756d44c7225e84bcf7a5c701d72454689611d05256380a25c68a2f8012 |
