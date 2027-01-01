# Replaying the experiments

Run `python3 -B replay.py | diff -u report.txt -` here with pipefail set.
The published check needs only Python and the sibling studies. It uses
the [original two audits](../embedded-projected-leaves-01/) and the
[eight additional audits](../embedded-bridge-layout-01/). Each complete
stream must reproduce the ordered ID digest from an earlier run whose
decoded multiset was checked independently against the HDT. This does
not verify any partial prefix. Timeouts are errors even when many rows
have already reached the consumer.

Each process line reports label, mode, successful and attempted requests,
sum of request seconds, completions per request-second, process high
water RSS in bytes and maximum tracked query bytes. Query lines report
median milliseconds to first row (zero for empty), median elapsed
milliseconds and each emitted row count. For failures the elapsed
times measure cancellation. Build lines give the predicate pair,
center count, edge count, entry count, retained bytes, seconds and,
for empty-only builds, visited and skipped probes.

## Rebuilding on the private branch

Follow the [reader setup](../embedded-projected-leaves-01/replay.md)
for the release example, local degree store, auxiliary files, 435.in
and 151.in. Generate extra.in using the
[additional roster](../embedded-bridge-layout-01/replay.md).
Use two clean worktrees of 17d5a2585753788bcd3aa2fe0262f13b8f794562.
Set d to the absolute directory of this result. In each tree set
variant to absence or combined. The patches are cumulative from the
same starting revision and include the tests. Retain the original
consumer sources.

~~~sh
unzip -p "$d/source.zip" "$variant.patch" | git apply -
export CARGO_TARGET_DIR="$PWD/target-$variant" CARGO_INCREMENTAL=0
cargo +1.100.0 build --release --offline --locked -p triplelight \
  --features server,incidence,degree-bridge --example bridge_ids
~~~

Use a fresh run directory per build, with that bridge_ids executable
named pages, the corresponding private inputs and the auxiliary files.
Export DEGREE_DIR pointing to the graph. Run on macOS with BSD time.
Run the panels serially, without concurrent builds.

~~~sh
unzip -p "$d/source.zip" "$variant.sh" >page.sh
unzip -p "$d/source.zip" "$variant.py" >run.py
if [ "$variant" = absence ]; then
    SECS=120 python3 -B run.py absence one-1024,empty-1024 2
else
    modes=one-4096,split-4096,point-4096,both-4096
    SECS=120 python3 -B run.py combined "$modes" 4
    SECS=2 python3 -B run.py tight "$modes" 4
    SECS=120 python3 -B "$d/extra.py" extra "$modes" 4
fi
~~~

Use a copy of this folder alongside the earlier audits to check a
new run. Replace the TSV and stderr files in the copy and regenerate
its report. A changed success pattern or larger reservation needs
investigation before accepting new results.

## Rejected build

The initial combined build reused the absence artifact in a shared
Cargo target directory. Its digest and feature markers failed the
preflight check. It supplied no timed samples. We rebuilt the changed
crates and example, confirmed the distinct [artifact hashes](builds.txt),
checked the fixed-leaf and shared-suffix paths and reran the focused
tests. Use separate target directories to avoid reproducing this failure.

## Follow-up on the reader lease

For the additional fused build use the same procedure with variant
set to fused. Its patch starts from the same initial revision. In a
fresh run directory use the following commands in place of the
previous panel commands.

~~~sh
unzip -p "$d/source.zip" fused.sh >page.sh
unzip -p "$d/source.zip" fused-extra.py >extra.py
unzip -p "$d/source.zip" fused.py >run.py
SECS=120 python3 -B extra.py transfer both-4096,fused-4096 2
SECS=120 python3 -B run.py fused both-4096,fused-4096 2
~~~

After discovering the /357 regression we ran a separate follow-up
on that query alone. Repeat in the same fused directory with fresh
reader processes.

~~~sh
unzip -p "$d/source.zip" repeat.py >repeat.py
SECS=120 python3 -B repeat.py repeat both-4096,fused-4096 12
~~~
