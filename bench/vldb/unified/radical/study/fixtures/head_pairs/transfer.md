# Transfer to different endpoint IDs and predicates

Registered on 2026-12-21 at 22:11 UTC, before running either
[fixed](README.md) or [credit](credit.md) diagnostic on these
requests or their original four training panels. The
[funded proof and negative controls](funded.md) and executable are
frozen separately at `47f4df06b8cae3ebbe48f45f51f857b3bc6ef28a`.
The local executable has SHA-256
`c377ef2d18820c620ceaf298af486dc9ecf06d6dce70d2fa1d942fdeb04d7ad5`.
Other builds must record their own digest.

```text
Original   sorted SPO → fixed 17×17 endpoint packet

Transfer   exact same SPO and original endpoint IDs
              ↓ remove both old axes from each new anchor candidate
              ├ unchanged predicate    → new-roots
              └ alternative predicate  → new-predicate
                  ↓ deterministic selection without reachability scores
              reverse BFS on all edges ↔ all six grammar policies
```

Only the requests are held out relative to the original 17×17 panel.
The same graphs, dictionary assignments, earlier diagnostic workloads
and worker design are known. No inference about a previously unseen
dataset follows. The compact and expanded projections are related.
Do not count them as independent replications. No temporal, cache
latency or end-to-end speed claim follows from this protocol.

## Fixed inputs and exclusions

Use the exact source and previous packet digests in
[audit.py](audit.py) for `pilot-compact`, `pilot-expanded`,
`pilot-ontology` and `pilot-citations`, in order. Build one ordinary
unfolded, unstrided reverse grammar from the strict SPO relation per
graph. No large synthetic control, held web graph, WD store or
alternative image enters this panel. For each original packet, block
the union of IDs on both axes. Remove any edge touching a blocked ID
from the *candidate pool only*. The relation on which paths are
evaluated remains intact, including the blocked IDs in paths.

1. The **new-roots** lane uses the previous predicate. The
   **new-predicate** lane uses the other predicate with the greatest
   eligible edge count, breaking ties by smaller numerical predicate
   ID. It can share new term IDs with the first lane. In each lane
   mark fewer than sixteen candidates ineligible, including an absent
   alternative predicate. Retain the counts and reason. No retries or
   supplemental graph are allowed.
2. In a lane, order candidates by ascending SHA-256 of the ASCII prefix
   `head-transfer-v1/NAME/LANE/` followed by the little-endian u64
   triple S,P,O. Break digest ties by the raw triple. Take the first
   sixteen edges and repeat the first endpoint occurrence on each side.
   At zero-based edge rank i, assign weights 1+i mod 3 to the left and
   1+i mod 5 to the right, taking the modulus before adding one.
   Repeat the initial weights for the final copies. Sort each side by
   ID then weight. Evaluate the entire product of the two bags in
   left-major order. Sampling real edges ensures positive witnesses
   and can bias this panel towards satisfiable demands.
3. A separate [Python oracle](demand.py) computes all 289 distances by
   reverse BFS over every edge of the selected predicate, preserving
   positive returns to a seed. It consumes the raw file, independent
   of grammar construction. [Audit](audit.py) verifies each returned
   edge against that file, every cell and length, rectangle ownership,
   duplicates, weights, ordered materialization and endpoint grouping.

## Fixed observations

Run forward, reverse, paired, whole-head credit, sliced credit and
funded lookups in that order. For each run the instrumented scalar
cache model and the full shortest-chain product in fresh processes.
Use the same 256 MiB query allocation budget, image and endpoint order.
Both supplemental modes must activate on this layout. Keep all failed
calls. A failed or missing comparison invalidates completion of the
panel, including disagreement between scalar and richer execution.

Report each graph and lane separately. Primary quantities are correctness
and packed expansion bytes W. Show mandatory setup S, image and validation
costs, expansion and occurrence counts, reserved storage and lookup polls.
For the two resumable schedules compute a common lower bound as the
larger service counter and a feasible upper bound as the least W over
all six schedules. These bounds use identical prefix offers and completion
prices. Compare each funded charge directly with forward, reverse,
paired and sliced, keeping both signs. A better upper bound can narrow
the interval even when another schedule does less work. No calibration
or outcome-dependent rerouting is allowed.

Run one low-priority worker during the approved 23:35–23:50 UTC slot.
Retain at least 15 GiB free. Limit individual worker files to 32 MB
and reserve 128 MiB for the ledger, within 200 MiB total. Build only one image at a time.
Each child must finish within 180 seconds below 2 GiB resident.
The harness declines a launch if the remaining fourteen-minute
campaign budget cannot accommodate the full timeout.

```sh
cd study/fixtures/head_pairs
HEAD_EXE="$OUT/paired" HEAD_ORACLE="$OUT/oracle" \
  python3 -B -m unittest test_campaign.py test_transfer.py
nice -n 19 python3 -B transfer.py "$OUT/transfer.jsonl" \
  --exe "$OUT/paired" --exe-sha256 "$EXE_SHA256" \
  --sources "$INPUT_ROOT" --packets "$ORIGINAL_PACKETS"
python3 -B transfer.py "$OUT/transfer.jsonl"
python3 -B transfer.py "$OUT/transfer.jsonl" --sources "$INPUT_ROOT"
```

Use absolute paths and the [pinned compilation flags](funded.md).
The final check recalculates both candidate populations, selection,
distance packets and witness coverage. Without sources only internal
consistency, charges and coverage digests can be checked.
