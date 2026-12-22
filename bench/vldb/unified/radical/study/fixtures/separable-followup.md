# Paired follow-up on the binary grammar

This local diagnostic follows observed weaknesses on the
[original training panel](../../results/separable/check.md).
The same sources are training data throughout. No latency,
held-out transfer, production or large-scale claim is planned.

```text
Earlier   six-order condition → minimum-offset frames → eager heap
New       six or three orders → frames, anchors or optimum
                                   ↓
                              one fixed image
                             ↙               ↘
                     eager replay       stable replay
```

## Frozen comparisons

Use source `4880ffa27366b164874792391ad1f9f39bde23c5`.
All executable switches, the direct operator, work accounting
and controls are fixed before the run. Compare the full ordered
product below.

1. Prior training dumps in registered order, ontology, citations,
   compact then expanded, followed by the same shuffled control.
   Rebind all SHA-256 values from the
   [prior protocol](separable-training.md). No other real graph.
2. Modes in this order, `greedy`, `anchors`, `optimal`, `leading`,
   `leading-anchors`, `leading-optimal`. These cross the
   [original six orders](separable-wire.md) and the
   [three-order condition](separable-middle.md) with ordinary
   frames, two anchors and the [exact optimizer](translated-mask.md).
3. For each mode launch `build`, `open`, `check`, `check-stable`
   serially in fresh processes. The last two read the same image
   and implement eager versus [stable keys](separable-heads.md).
   All scans, largest tails, membership probes, boxes and limited
   visits are identical to the prior panel.

This gives 30 images and 120 process-stage opportunities.
Any interruption remains an interrupted attempt. Keep all
refusals and unavailable stages and never change the order or
denominator. A byte or answer disagreement is a failure.
No retraining, policy selection, repeated timing or external
VM activity belongs to this panel.

## Checks and endpoints

* Repeated `greedy` must match both prior image bytes by SHA-256
  and all prior eager counters exactly. The prior ledger SHA-256
  is `d071ab65d8c9070defbe8bd61256132f9d176cdc961875883b97ec2bfe969684`.
  Compare to prior axial universal by direct reference only.
* Require every stored role start, width, projected delta,
  occupancy, packet and branch to reproduce its source fields
  and sign constraints. Verify per-role drop counts, occupancy
  and physical bytes. Report all partial exchanges by primary
  role. The independent audit on every 97th page starting at
  zero and on the last also reconstructs every explicit child
  exchange from independent six-way sorts. This includes all
  three role-leading orders.
* Report actual net bytes saved, masks admitted, carry scans,
  event transitions and peak retained states. Verify the direct
  anchor optimum on all eligible ordinary-anchor lanes. For
  exact optimization require each lane at most its two-anchor
  charge. On the same sampled pages rerun the
  [independent DP](translated_mask.py) for every eligible exact
  lane, requiring agreement including base ties and fee. No
  additive gain beyond two anchors is assumed. Compare storage
  only after all metadata.
* The structural relaxation may change the number of run
  starts and commands. Require packet count no larger than
  under the stronger condition. Report any adverse effects on
  bytes and reads. Keep terms, trees and merge accounting
  separate. No per-source winning method is preselected.
* Report full, largest-tail and probe nominal reads in all
  modes. For all 18 early limits per image require paired
  identity of returned rows, equal queue insertions and
  header buffering, stable reads at most eager reads, and
  stable full decodes equal to sent rows. Require identical
  work on all completed scans, boxes and probe groups.
  Report queue entry footprint and separate build, opening
  and whole-checker RSS. All logical labels, heap keys and
  process peaks have different units.

## Execution guard

One local worker at low priority. Require more than 16 GiB
free before starting the panel and retain more than 15 GiB
plus 32,000,000 bytes before each stage. At most 150 MiB
disposable files. Each worker has a 32,000,000-byte file
limit and 180-second timeout. Reject any process peak at or
above 2 GiB including the driver's measured peak. Use the
same shared-host caveats as the first panel. Timestamps only
document order.

```sh
nice -n19 rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on \
    study/separable.rs -o "$WORKER"
nice -n19 "$WORKER"
nice -n19 python3 -B study/fixtures/separable_followup.py "$NEW_LEDGER" \
    --worker "$WORKER" --sources "$SOURCE_ROOT"
python3 -B study/fixtures/separable_followup.py "$NEW_LEDGER"
```

The [driver](separable_followup.py) records all pinned source
and script identities, including the independent
[page decoder](separable_audit.py). The final command verifies
the recorded denominator and cost identities from the ledger.
