# How to replay the projected-chain trials

## Captured data only

Run `python3 -B bench/results/embedded-bridge-layout-01/verify.py` from
the repository root. The check uses the earlier audit for 151 and 435,
the direct HDT reference for the additional eight cases, log counters,
charged memory, spill, graph identity, all request positions and full
ordered ID digests. CI does not execute the research engine or fetch
the input corpus.

## Private engine

Use the [same prerequisite build and auxiliary files](../embedded-projected-leaves-01/replay.md)
as the earlier projection study. Start each variant separately from
17d5a2585753788bcd3aa2fe0262f13b8f794562. Apply the named files from
source.zip with patch -p1. Rebuild bridge_ids with the original two
consumer source files. No change to the query text is needed.

| Label | Patches in order | Code revision |
|---|---|---|
| split | split.patch | 519d470133c4c6b22955658f700c7fe82af8e501 |
| zero | zero.patch | cdaa646edde76039a2b3da2dffc90786fd87b187 |
| point | zero.patch then point.patch | 9065c4c8bca8d6360eaa61d131bf30bab517b5bb |

The point binary was built before moving the identical fixed_leaf
function above the test module to meet the lint rule. Binary digests in
builds.txt identify the measured artifacts. Each experiment uses the
same binary for both methods. Compare times only within a label.
For each run, start a fresh directory with the two private request
files from the previous study, its auxiliary inputs, an empty scratch
directory and that variant's binary named pages. Set DEGREE_DIR to the
absolute store path. Supply d as the absolute path of this result folder.
Run the following once per directory, with label set to the variant.

~~~sh
unzip -p "$d/source.zip" "$label.sh" >page.sh
unzip -p "$d/source.zip" "$label.py" >run.py
slots=1024
if [ "$label" = split ]; then slots=4096; fi
SECS=120 python3 -B run.py "$label" "one-$slots,$label-$slots" 2
~~~

The one prefix designates the control within that build. Only split
uses a single-value control. Both zero and point use the 1,024-slot
four-value memo on both sides. Zero builds two residual tables per
process before timing in both modes. Point builds neither table. Its
filter option is off.

## Additional original requests

In another fresh directory use the split binary and matching auxiliary
files, with scratch present. Keep all private query text and answers
local. Use the original HDT, the hash-pinned source described by the
[WDBench protocol](../../vldb/wdbench/README.md) and an absolute
repository path. Leave assertions enabled. The trusted reference reader
assumes the pinned SPO format, dictionaries and little-endian host.

~~~sh
unzip -p "$d/source.zip" split.sh >page.sh
cp "$d"/oracle.cpp "$d"/run.py .
cp "$d"/../bridge-degree-residual-01/hdt.hpp .
python3 -B "$d/roster.py" "$repo/bench/vldb/wdbench" "$src"
bash "$d/validate.sh" "$hdt"
~~~

The roster filter parses all three-edge BGP permutations. The bridge
and leaf share their middle variable and the start has an IRI guard.
Variable roles must be distinct. The code requires exactly ten original
IDs, then excludes the two used for design. The direct HDT evaluator
obtains all predicate and constant IDs from the private requests. It
projects into x1, x2, x3 order even when the join starts at x3. Output
normalization and ordered ID hashing follow the earlier audit.
