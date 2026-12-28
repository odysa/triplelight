# Rerun the reachability experiment on new inputs

These standalone Rust and Python programs build all three layouts, qualify
the twelve solvers and acquire a fresh set of measurements. Start here in
`methods/` with a 64-bit Rust 1.100.0 toolchain and Python 3.12 or later.
Both programs use only their standard libraries. The [parent replay](../README.md)
reconstructs the historical tables from recorded durations. These examples
use synthetic graphs and test the method. They cannot reproduce the original
predicates, their answers or their elapsed times.

## Untimed smoke test

Run the following commands in one shell. The toolchain selector assumes
rustup. Omit `+1.100.0` if the selected compiler already has that version.

```sh
shasum -a 256 -c SHA256SUMS
RUN=$(mktemp -d)
rustc +1.100.0 --edition 2024 -O -C codegen-units=1 -D warnings src/main.rs -o "$RUN/study"
"$RUN/study" build "$RUN/tiny" smoke.tsv > "$RUN/tiny-build.tsv"
"$RUN/study" qualify "$RUN/tiny" smoke.tsv "$RUN/check" "$RUN/tiny.tsv"
python3.12 -IBS -Werror verify.py smoke.tsv "$RUN/check" "$RUN/tiny.tsv" --enumerate > "$RUN/check.txt"
cmp smoke.expected "$RUN/check.txt"
```

Nine graphs cover duplicate slots, absent paths, self-loops, two-cycles,
interior paths, disjoint roles and labels at both unsigned limits. The
fixture has five eligible graphs and 994 positive answers in 1,120 slots.
All 56 panels run under three layouts and twelve modes, yielding 2,016
untimed results. Full CRJ consumes 664 events against a summed optimum of
424. Both projected CRJ variants consume 648 against 416. The maximum
per-panel ratio is 2 for each of these three modes. See
[smoke.expected](smoke.expected) for the deferred variant as well.

## Input and verification

Supply one tab-separated file with the exact header in [smoke.tsv](smoke.tsv).
Each subsequent line contains a case ordinal, subject and object as unsigned
decimal integers. Cases start at zero and increase without gaps. Each case
represents one directed predicate graph, sorted strictly by subject then
object, with 1–65,536 distinct edges. Both roles use the same 64-bit vertex
namespace. Preserve vertex ordering when substituting inputs because a
change of order changes the prefixes. Use locally trusted inputs and fresh
output names. The driver accepts up to 7,777 cases for qualification.

The public loader replaces a catalog of preselected predicates. The build
entry point exposes the image writer, and the original size requirements
apply at measurement. The layout codecs, request generation, graph readers,
online solvers, exact checker, qualification loop, order and timed loop
use the study implementation. Test-only code and unrelated catalog and
navigation utilities are omitted.

`qualify` freezes a roster and bridge, reopens the bridge, checks all layouts
and writes the untimed audit. `verify.py` reconstructs the roster, bridge ranks
and offsets from the input. It seeds a depth-first search with each root's
outgoing neighbors, checks every position of every answer mask, compares
layout counters, and checks bounds and transpose symmetry. The benchmark
tests positive-length paths on a single predicate. The separate historical
Jena ARQ run is outside this procedure.

With `--enumerate`, [oracle.py](oracle.py) also computes the online work of
all modes from full FIFO traces. A trace pays one unit per neighbor and
one per row end. For each possible forward prefix, the reference computes
the least reverse depth that gives direct arrival, a positive meeting or
exhaustion. A zero-length self-meeting never counts. Fixing all forward
prefixes makes each target's reverse cost the maximum of its incident
requirements. Enumerating those vectors and minimizing their combined cost
gives an independent check on the Rust minimum cut. The reference repeats
this on the full graph and on the relation restricted to source roots plus
bridges on the left and target roots plus bridges on the right. Enumeration
can be expensive on larger inputs.

## Full synthetic design

```sh
python3.12 -IBS -Werror fixture.py "$RUN/graphs.tsv"
"$RUN/study" build "$RUN/images" "$RUN/graphs.tsv" > "$RUN/build.tsv"
"$RUN/study" qualify "$RUN/images" "$RUN/graphs.tsv" "$RUN/site" "$RUN/audit.tsv"
python3.12 -IBS -Werror verify.py "$RUN/graphs.tsv" "$RUN/site" "$RUN/audit.tsv" > "$RUN/audit.txt"
cmp fixture.expected "$RUN/audit.txt"
```

The generator creates 43,548 edges across 384 cases. Twenty-eight contain
an interior vertex with a non-loop predecessor and a non-loop successor.
Four more have only loop-based overlap. Each case runs S and O panels on
the graph and its transpose. Eligible cases also run CS and CO on both
views. The audit covers 32,960 slots in 1,648 panels and 59,328 solver calls.
For an additional independent cost check, repeat the verification command
with `--enumerate` and inspect its extra confirmation line. To substitute
a dataset, keep the 384/28 design for measurement and omit the comparison
against synthetic expected values.

## Optional new measurements

Use the same executable, inputs, sidecar and images throughout. The six
processes run serially in one boot. Keep unrelated work off the machine,
hold power and affinity settings constant and record the compiler, settings,
background load, failures and interruptions with the run. Finish qualification
before timing. Preserve incomplete directories and start fresh after an
interruption. Retain the raw files for diagnosis.

```sh
REPLAY=../replay.py
mkdir "$RUN/processes"
for i in 0 1 2 3 4 5
do
    "$RUN/study" measure "$RUN/images" "$RUN/graphs.tsv" "$RUN/site" \
        "$RUN/processes/r$i.tsv" 2> "$RUN/processes/r$i.log" || break
done
python3.12 -IBS -Werror collect.py --replay "$REPLAY" \
    "$RUN/graphs.tsv" "$RUN/site" "$RUN/audit.tsv" "$RUN/processes" "$RUN/results"
```

Each single-threaded process reopens J, M and N. Pass zero warms the
process. The two scored passes use mirrored order with the boundary swap.
The measured interval spans the instrumented solver call through result
construction. It excludes loading, panel generation, oracle work and
logging. The scratch counter measures vector capacity and excludes stacks,
the allocator, resident images and checker state. The bridge is stored once
and charged separately. No cold-cache or server inference follows.

`collect.py` uses the trusted parent replay as a local Python module. It
verifies all six ordered streams against the audit and regenerated assignment
and rejects missing, extra, inconsistent or out-of-range records. The packet
uses unsigned 32-bit fields and requires positive durations in nanoseconds.
Five tables, a fresh `new-receipts.gz` and checksums go to the new directory.
The historical replay's command line stays pinned to its own packet. See the
[parent definitions](../README.md) for ratios, losses and tail estimators.
The public fixtures were checked through untimed qualification and independent
enumeration. The collector was exercised separately with in-memory test values.
