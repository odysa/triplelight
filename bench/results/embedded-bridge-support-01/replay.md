# Verification and reproduction scope

Run `python3 -B bench/results/embedded-bridge-support-01/check.py` from
the public tree. Python replays measured observations only. It checks
the order of submissions, both build layouts, eligibility trace, row
counts, every completed ordered ID/count digest and the three sets of
external sorted IRI/count digests. It also checks the timeout logs.
It cannot recover an answer from a prefix. It does not regenerate data.

## Local rerun

The archive contains a source patch relative to the local research
base ef509bf964c476213a7c7d62b74a8a8d6692cb27. That base and graph
artifacts are not bundled. Unpack source.zip outside the checkout.
Apply final.patch in a clean base worktree and copy bridge_ids.rs to
bench/vldb/bridge/bridge_ids.rs. This gives the measured final engine
(fcc60727f56fa0f1f0c701ac6c925e582232adc8) with test-only edits
that do not affect the release example.

Build using the local frozen dependencies.

```sh
CARGO_INCREMENTAL=0 cargo +1.100.0 build --release --offline --locked \
  -p triplelight --features server,incidence,degree-bridge --example bridge_ids
```

Run on macOS. In a fresh directory place the example binary as pages,
the archived scripts and inputs matching builds.txt. The all.in file is
the tab-separated key and single-line grouped SPARQL from the
[prior roster](../embedded-star-groups-01/roster.tsv) in audit order.
Use 151, 435 and 144 for timeout.in and 151 alone for focus.in.
Graph and dictionary support files are external. Set DEGREE_DIR to
the pinned degree store. Set W and J to the public repository checkout.
The launcher uses a clean environment for each process, 8 Rayon threads,
a 128 MiB graph target and 1 MiB tracked query limit. Use fresh output
names. The following reproduces the final audit, four-way diagnostic
and timed comparison. Supply probe-sha.log from this result folder for
the recorded cross-check or regenerate it in the earlier stage below.

```sh
mkdir -p scratch out
bash run.sh
```

For the two earlier diagnostic builds use a separate tree each. After
applying final.patch, apply to-first.patch or to-second.patch. Use
the same consumer with an unconditional 60-second deadline and the
same launcher. Revisions are 997b77809 and 7ab78a216 respectively.
After each run sort and hash the decoded files before reusing out/.
The first and second runs overlapped development and compilation, so
their timings are excluded from the controlled comparisons. The first
version enumerates the entire remaining arm before merging. Its very
large scan motivated reversing the access direction. The second uses
the positive support for both pairs and probes a guard when possible.
An initial structure check on the second revision flagged store.rs
length. The final version shares the base star capability directly
when the overlay is unchanged and the embedded option is enabled.

```sh
python3 -B measure.py audit timeout audit-merge-1024 1
bash verify.sh >audit-sha.log
# Switch to the second binary before the next two commands.
python3 -B measure.py probe timeout audit-probe-1024 1
bash verify.sh >probe-sha.log
```

The start order of resident processes is fixed. The client submits only
one request at a time, rotating the first mode by trial and case.
The workstation filesystem cache is uncontrolled. Opening and building
can warm data. Do not label these cold-cache observations. The wall
interval covers the engine callback, formatting, decimal parsing,
ordered hashing and optional IRI delivery. Decoder activity overlaps
production. The audit also writes files. Only comparison within each
timed run is meaningful. Process peak RSS includes startup. Table
allocations are retained outside the query budget. Reported query
spill excludes the separate audit files and sorting. No on-disk
compression, load time, HTTP or competitor claim follows.

For the additional two-second batch comparison run the following
in the same directory after run.sh. Use the same final binary and no
RELAXED override. Both processes build the hybrid layout.

```sh
python3 -B measure.py batch focus decode-hybrid-1024,decode-hybrid-8192 4
```

## Independent guard checks

The separate guard-reference.sh script requires the pinned WDBench HDT,
Clang with C++20, Rust and a fresh directory. It checks the dataset hash,
extracts the three requested guards and the same two bridge predicates,
computes groups in HDT ID space with the independent direct evaluator from
[the earlier kernel](../bridge-degree-residual-01), decodes them through
HDT, sorts the rows bytewise and prints three SHA-256 hashes. Its extra
kernel runs are internal cross-checks. These are correctness observations,
not time comparisons.

```sh
bash "$W/bench/results/embedded-bridge-support-01/guard-reference.sh" \
  "$HDT" reference > regenerated.log
cmp regenerated.log "$W/bench/results/embedded-bridge-support-01/guards-hdt.log"
cp reference/guards.in .
python3 -B measure.py extra guards audit-hybrid-1024 1
for k in P27 P19 P106; do
    LC_ALL=C sort -S 96M -T scratch "out/$k.tsv" | shasum -a256 | awk -v k="$k" '{print k,$1}'
done > regenerated-iri.log
cmp regenerated.log regenerated-iri.log
```

## Guard routing comparisons

First reproduce the counterexample on the original measured binary
(fcc60727f). Use guards.in from guard-reference.sh. The control uses
the same complete table as the forced probe and keeps the original
join traversal. Rotate both modes across four passes.

```sh
RELAXED=1 python3 -B measure.py reuse guards decode-control-1024,decode-hybrid-1024 4
```

Then apply choice.patch on top of final.patch. Rebuild using the same
consumer and build options. This gives the follow-up engine
3054ddae817dd27dc0d9989d3b6f7bb6a93f7dc5. Replace the binary and
launcher in the run directory, retaining the previous observations.
Rotate all three modes across three passes, with complete IRI delivery
and a 60 s deadline. Each mode admits exactly the same two layouts.

```sh
cp page-choice.sh page.sh
cat focus.in guards.in >four.in
bash run-choice.sh
```

All four patterns used to test the rule were known when it was
selected. There is no held-out performance claim. The default engine
does not use the rule. The adaptive path compares exact support entry
counts only after shape and snapshot checks, and may decline before
output. Skipping a probe still requires a valid original traversal.
