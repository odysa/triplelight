# Staged inverse trial

This kit adapts packtrial1168 (SHA256SUMS fd0ee75e5195b076921c7d9198f5b5dec8500eeaa5f03275d5dcf1ad4b92b1ec). It measures a single count kernel on an authenticated immutable Coarse image. For each selected predicate P evaluate the bag of ?x P ?a, ?x P ?y, ?b P ?y. Reusing an edge in two roles is legal. The independent scalar reference recounts from the SEG stream. The original graph has 8,604 frames and 1,253,567,798 edges. Selection by fixed I mode retains 4,339 predicates, 937,257,820 edges and 9,728,704,402,469 bindings, including all losses. No HTTP, full SPARQL or general execution claims follow.

## Frozen comparisons

Only n (frame size), g (distinct objects) and b (block width) drive routing. Simple uses joint when 4g > n and guard otherwise. Hybrid uses forced staging over joint when b = 18, n ≥ 2^26 and 4g < n, and uses simple everywhere else. This selects exactly two previously observed large predicates, 1152921504966481043 and 1152921504966481794, with 387,074,945 rows between them. Report these separately. This is an exploratory policy, with no unseen test population here.

| Operation | Worker order | Goal |
| --- | --- | --- |
| mini | 13 traced, 13 reverse-order repeated, 12 expected refusals | Exact counts and trace predictions on 546 I fixtures |
| freeze | None | Bind trusted plan, truth, executable and code |
| trace | guard, stream, anchors, joint, stage256, stage2048, hybrid256, hybrid2048, simple | One pass with counters |
| time | guard, simple, hybrid256, hybrid2048, then reverse | Primary routing comparison |
| stages | joint, stage256, stage2048, then reverse | Optional isolated staging cost |
| anchors | guard, anchors, joint, then reverse | Optional baseline decomposition |

The primary contrasts simple versus guard and each hybrid versus simple. On selected heavy frames the latter changes both the source backend and staging. Only the stages schedule holds the backend fixed while changing stage width. Other comparisons are descriptive. A timing worker makes two passes. Compare first against first and immediate repeat against repeat within each leg, in both orders. All four paired kernel totals and whole-pass totals must decrease for a clean timing win. Never promote from this small sample automatically.

Mini covers the original eight IDs, four staging IDs 12 through 15, and simple ID 16. IDs 9 through 11 do not participate. It includes 511 nonempty three-by-three sets and stage tails around 256 and 2048. Forced stages exercise staging irrespective of heavy eligibility. A nonempty all-singleton or all-regular frame can return before staging. Each worker emits a 368-byte in-memory receipt per catalog reservation. Clocked runs must clear every work counter while retaining the variant ID.

The exact four historical control tables are compressed independently in this kit. The pinned pack-01 trace manifest has digest cbbc96f0c738fce7115903edcdd8f0e7a0945138ab2b373425c361ca75138930. The new guard, stream, anchors and joint controls must reproduce every original work field. For candidates, predict all work fields from the declared backend and account for every additional stage slot. The historical tables provide no elapsed-time baseline. A second sample check reconstructs skips from 28 independently decoded E axes.

Cost charges for an active stage are 4qW additional scratch bytes, n u32 slot writes, n u32 slot reads and a full stage initialization. Here q = ceil(n/2^b), W is 256 or 2048, and each lane drains ceil(lane length/W) batches. Zero placeholders count. Trace source span and fetches exclude stage traffic. The source_plus_stage measure adds stage initialization and both slot streams to logical source fetch bytes. This deliberately excludes degree-tile accesses, stack, allocator effects and cache behavior. Summed scratch charges are not peak allocations. peak_with_receipts adds the maximum scratch and worker receipt reservation. Wait4 RSS includes mapped pages.

Preserve all workers and raw receipts. Trace losses compare to guard. In timing results every registered pair has its own numeric pair ID, its first and repeat results for both legs, signed per-bucket totals, nearest-rank p50/p95/p99 across predicates and a ledger of every positive slowdown regardless of size. The twelve largest members are repeated in each report for triage. Geometry buckets overlap. Kernel clocks exclude parsing but include kernel scratch. Pass clocks include parsing and receipt buffering and exclude output. Worker elapsed includes process startup, output and polling. Snapshot digest passes run before and after the schedule. Caches are uncontrolled and likely warm. Run each timing acquisition alone.

## Replay

Use canonical absolute paths without symlinks, including the physical temporary directory where applicable. Use a controlled immutable regular file without writers on any path. The shared flock, digests and file metadata cannot prevent uncooperative modification. Keep the independent build and compiler receipts. KIT is the trusted outer digest of SHA256SUMS. The code inventory is candidate.sha256. BIN is the reviewed compiled executable and BH its digest. PLAN, TRUTH and IMAGE are the frozen full plan, all-frame SEG answers and authenticated Coarse image. OUT must be a fresh private directory outside this kit. Keep failures in place and start a fresh acquisition for every retry.

~~~sh
set -euo pipefail
umask 077
(cd "$K" && echo "$KIT  SHA256SUMS" | shasum -a256 -c - && shasum -a256 -c SHA256SUMS)
(cd "$SRC" && shasum -a256 -c "$K/candidate.sha256")
SH=a6d4e435493e17b10a67e2b990c34b7035d4d49099cfd8d62b653d9bb4ec6e01
mkdir "$OUT"
for py in python3.12 python3.14
do
  "$py" -IBS -Werror "$K/checks.py" >"$OUT/$py.check"
  "$py" -IBS -Werror "$K/gate.py" check "$KIT" >"$OUT/$py.json"
done
cmp "$OUT/python3.12.check" "$OUT/python3.14.check"
cmp "$OUT/python3.12.json" "$OUT/python3.14.json"

acquire_lane() {
  local stage="$1"
  shift
  python3.12 -IBS -Werror "$K/gate.py" "$stage" "$KIT" "$@" "$OUT/$stage" \
      >"$OUT/$stage.log" 2>"$OUT/$stage.err"
}
lane_pin() {
  python3.12 -IBS -c 'import json,sys; print(json.load(sys.stdin)["evidence"])' <"$OUT/$1.log"
}
replay_lane() {
  python3.14 -IBS -Werror "$K/gate.py" replay "$KIT" "$OUT/$1" "$2" \
      >"$OUT/$1.replay" 2>"$OUT/$1.rperr"
  cmp "$OUT/$1.log" "$OUT/$1.replay"
}
acquire_lane mini "$BIN" "$BH" "$SH"
MP=$(lane_pin mini)
replay_lane mini "$MP"
acquire_lane freeze "$OUT/mini" "$MP" "$PLAN" "$TRUTH"
FP=$(lane_pin freeze)
replay_lane freeze "$FP"
acquire_lane trace "$BIN" "$IMAGE" "$OUT/freeze" "$FP"
TP=$(lane_pin trace)
replay_lane trace "$TP"
acquire_lane time "$BIN" "$IMAGE" "$OUT/trace" "$TP"
replay_lane time "$(lane_pin time)"
~~~

Optional stages and anchors substitute their stage name for time in the final two lines. They inherit the same trace and must use separate quiet windows. Keep external copies of each evidence digest and replay each stage with its own pin. References to earlier evidence bind digests only. Failed launches or unsuccessful gates retain their attempted files with a failure record and incomplete manifest. Each traced worker has a 240-second limit and each two-pass worker a 420-second limit.
