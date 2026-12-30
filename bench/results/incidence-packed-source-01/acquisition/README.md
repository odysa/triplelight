# Packed S/E/H and singleton-skip experiment

This private acquisition kit binds a fresh executable to the same Coarse layout, one independent SEG answer per predicate and a fixed predicate roster. It covers the same 4,339 I predicates, 937,257,820 triples and 9,728,704,402,469 logical bindings as the historical guard run. The upstream graph has 8,604 predicates and 1,253,567,798 triples. F and H controls are excluded by the frozen layout plan, never by query outcome. No ordinary SPARQL parser, endpoint or general BGP speed claim follows from this one kernel.

~~~sparql
SELECT (COUNT(*) AS ?count)
WHERE { ?x :P ?a . ?x :P ?y . ?b :P ?y . }
~~~

Substitute each predicate separately. Bag semantics permit repeated aliases. The independent answer uses the original SEG S/F stream, with an all-predicate SHA-256 of `92c1a7f688d23f292903eb5a7860261bde53dda05f4644a33a8033d4ead5ab58`. The selected answer receipt has SHA-256 `6f8e8a4c585460cfcc7c1eef7cf96b57281ac37e35faf629a3ba8060c825cd04`. The input Coarse image SHA-256 is `61068f8448415f67e2f9585ca8bf236f4c5253257d17c30efbbcc298005fcb50`. Only a validated immutable snapshot with that provenance may be mapped.

## Assignment and measures

| Stage | Fresh workers | Required behavior |
|---|---:|---|
| mini | 28 | Eight arms traced once and timed for two passes as a functional test, then 12 invalid scan inputs |
| freeze | 0 | Recheck miniature and seal roster, original truth, binary and source |
| trace | 4 | guard, stream, anchors, joint under counters, one pass each |
| axes | 3 | Optional single-factor subjects, ends, hist traces, one pass each |
| time | 4 | guard, joint then joint, guard, with two counter-free timed passes per process |

The IDs, in order 1 to 8, are scan, guard, subjects, ends, hist, stream, anchors, joint. Scan evaluates the complete inverse. Guard is the previous singleton, degree and complete-block policy. The next three arms change only S, E or histogram word extraction. Stream combines those three. Anchors skip singleton sequences via walk offsets and sampled lane positions while retaining scalar extraction. Joint combines stream and anchors. Trace is a 2 × 2 comparison for logical work. The shorter timing schedule measures the combined effect only. Keep both signed differences and their interaction. The earlier guard trace is an invariant check, never a timing control.

Clocked kernels exclude frame parsing but include per-frame scratch creation and destruction. Pass clocks include catalog and frame decoding, kernel work and receipt buffering. Pass clocks exclude receipt output. A marker from the chosen arm survives in every record. Other work counters must be zero on clocked calls. The external wall time includes startup, output and process polling with up to roughly 10 ms of polling tail under normal scheduling. Per-process maximum RSS and page faults come from wait4. RSS includes mapped pages. Peak explicit heap accounting covers the scratch vectors and preallocated receipts, excluding stacks, allocator overhead and the small output buffer. The primary timing check requires lower kernel and whole-pass totals in all four paired leg/pass positions. Report the first and immediate repeat separately. The sample is too small for a population claim. No variant is approved by default.

A verified digest pass over the image precedes each acquisition. Cache state is uncontrolled, likely warm, with the same mapping on the second pass. Schedule timing alone on idle hardware. This is not a device traffic, cold-cache, HTTP or embedded-engine measurement. Logical span sums the distinct words touched in each axis, H, walk, sample and inverse. Fetches include revisits according to the declared scalar or register policy. Catalog bytes are reported separately and inclusive totals are available. Degree tile probes are separate from input bytes. Byte counters concern source-level operations. A compiler, operating system or hardware cache can modify actual traffic.

## Verification

Every result table checks exact order, frame sizes, labels, answers, row multiplicity, variant, pass identity, allocated receipt bytes, catalog accounting, nested times and strict unsigned decimal framing. Every process has a recorded launch, environment, start/end times, typed exit and resource records. Replays reject overlaps, stale manifests, extra files and partial success. All slower frames or higher-cost traces have a signed entry in losses.tsv. Failed attempts are terminal and retain raw evidence. Never combine a prefix from a failed directory with later acquisitions.

The immutable prior guard trace, compressed in guard.tsv.gz, decompresses to SHA-256 `cbe0b6184d1c053b98c2060a7da0be6843e5e461f3e9e037cb156193d21e9521`. Its original report and evidence manifest hashes are `1574d4a99f138d58ca4471fbe3a4e0f30ddea628dde891a467cb39a571611c71` and `a79b23d9388d1e6e76fbf2e2a9dd5804cdce5164fb42da6900ecfc980e06ae87`. The S/E spans, all guard suppressions, visits, exact inverse words, straddles, tile references and scratch remain invariant per frame. A separate descriptor pass computes the exact count of zero-width values for every S/E axis. These validation reads belong to the trace stage alone and are excluded from worker counters.

A predeclared real sample retains E for every 97th I predicate, zero-based, restricted to at most 8,192 objects and at least two blocks. Its 28 frames and 82,815 labels give independent exact predictions of skip extents, auxiliary spans and fetches, remaining H spans, H value counts and scalar H fetches. Other real frames are checked with conservation bounds and paired invariants. The full register-cached H fetch sequence is independently reconstructed only on the miniature. No partial-read policy authenticates a skipped inverse itself.

The miniature retains all 511 nonempty 3-by-3 relations from the original fixture and adds repeated subjects across packed page cuts, nonunit first differences on otherwise unit E pages, ragged tails, large identifiers, complete records and equal margins with unequal counts. Its 538 I predicates total 40,144 edges. Python computes all logical counters directly from edge lists. Each of 12 malformed fixtures must fail with its specific message, exit status and exact empty/header-only output. Predicate 2^60 + 48 is a required negative control. A singleton jump begins at 160 and ends at 256, saving two histogram words while touching three extra words. Total span increases by eight bytes despite fewer fetches. The pilot is an adversarial test, not a representative sample.

## Run and replay

Use a trusted system Python, reviewed source and executable. The collector checks a supplied binary digest, source manifest and kit inventory. The build operator attests the relationship between source and binary. Use canonical absolute paths with no symbolic link components, private fresh outputs outside this kit and a local filesystem. Mapping requires a fixed regular file with no writers through any path or hard link. Advisory flock plus digest and identity checks do not protect against uncooperative writers.

Supply K, SRC, OUT, KIT, PLAN, IMAGE, TRUTH and BIN. KIT is the externally recorded SHA-256 of this directory's SHA256SUMS. SRC contains eight reviewed Rust files including join/postings.rs. Check the source even with a compiled BIN. Preserve the build and compiler receipts separately.

~~~sh
set -euo pipefail
umask 077
(cd "$K" && echo "$KIT  SHA256SUMS" | shasum -a256 -c - && shasum -a256 -c SHA256SUMS)
(cd "$SRC" && shasum -a256 -c "$K/candidate.sha256")
# rustc +1.100.0 --edition 2024 -Dwarnings -Ccodegen-units=1 -Coverflow-checks=yes -O "$SRC/main.rs" -o "$BIN"
SH=194ad9940296108cb60a6a5baf0404a80eca8cb4fabfa38a50edbfef42815c81
BH=$(shasum -a256 "$BIN" | cut -c1-64)
mkdir "$OUT"
for py in python3.12 python3.14
do
  "$py" -IBS -Werror "$K/checks.py" >"$OUT/$py.check"
  "$py" -IBS -Werror "$K/gate.py" check "$KIT"
done
cmp "$OUT/python3.12.check" "$OUT/python3.14.check"

acquire_pack() {
  local stage="$1"
  shift
  python3.12 -IBS -Werror "$K/gate.py" "$stage" "$KIT" "$@" "$OUT/$stage" \
      > "$OUT/$stage.log" 2> "$OUT/$stage.err"
}
pack_pin() {
  python3.12 -IBS -c 'import json,sys; print(json.load(sys.stdin)["evidence"])' <"$OUT/$1.log"
}
check_pack() {
  python3.14 -IBS -Werror "$K/gate.py" replay "$KIT" "$OUT/$1" "$2" \
      > "$OUT/$1.replay" 2> "$OUT/$1.replay.err"
  cmp "$OUT/$1.log" "$OUT/$1.replay"
}
acquire_pack mini "$BIN" "$BH" "$SH"
MP=$(pack_pin mini)
check_pack mini "$MP"
acquire_pack freeze "$OUT/mini" "$MP" "$PLAN" "$TRUTH"
FP=$(pack_pin freeze)
check_pack freeze "$FP"
acquire_pack trace "$BIN" "$IMAGE" "$OUT/freeze" "$FP"
TP=$(pack_pin trace)
check_pack trace "$TP"

# Optional single-axis traces
acquire_pack axes "$BIN" "$IMAGE" "$OUT/trace" "$TP"
AP=$(pack_pin axes)
check_pack axes "$AP"

# Only during an exclusive timing window
acquire_pack time "$BIN" "$IMAGE" "$OUT/trace" "$TP"
XP=$(pack_pin time)
check_pack time "$XP"
~~~

Each independently sealed directory contains its registration, inventory and summary. Retain the JSON output with each evidence digest externally. The next stage replays its predecessor and binds the previous digest. Replay each original directory with its own externally recorded digest when reviewing a campaign. A lone stage can be replayed but its prior private directories are not included. The deadlines are 240 s per traced worker and 420 s per two-pass worker.
