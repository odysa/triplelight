# Independent readers on the systematic projection

Run from this directory. Use the [registered 100M SPO projection](../scale.md)
and locally built workers. The archive checked by [full_packet.py](full_packet.py)
supplies the requests and independent answers. No full graph, dictionary, or
SPARQL service participates.

```sh
python3 -B next_packet.py run OUT --spo ROWS.spo --trial /path/to/relation-trial \
  --succinct /path/to/succinct-next --hybrid /path/to/hybrid-next \
  --radical /path/to/relation-radical-next --starts 2 --seconds 600 --scan-seconds 180
python3 -B next_packet.py pack OUT RUN.json.gz --plan-sha256 PLAN_SHA
python3 -B next_packet.py audit RUN.json.gz --plan-sha256 PLAN_SHA --sha256 PAYLOAD_SHA --tables NEWDIR
python3 -B -m unittest test_next_packet
```

Save the plan SHA printed before the first build. Pack prints the SHA of
the canonical uncompressed receipt. Retain both independently. Replay checks
the registration, source and worker signatures, packet hashes, ordered starts,
process accounting, image sizes, and answers from the receipt. Only packing
also checks local request files and process streams against the recorded logs.
Replay needs the pinned public oracle archive, with no compiled workers or
projected rows. Output directories and archive must be new.

The default order is A, D-next, H-bricks, F-shift. Use `--arms A D-next`
with only `--trial` and `--succinct` for a smaller registration. A comes first
in the registration. D-fixed is an optional trial control. H-pure invokes
H-bricks with zero replica budget, compared with 400 basis points for H-bricks.
Both set reverse weight to one. F-shift-flat, F-shift-literal and F-shift-scalar
use the radical worker. F-shift-scalar must share F-shift's image bytes.
The runner deletes successful images after verification unless passed
`--keep-images`. Failed attempts retain raw files.

## Reading the tables

* One start is a pilot. Two or four starts reverse arm order and the broad
  packet on alternate starts. The 697 targeted calls retain their original
  order. All 58 broad calls use the same image, even after a target timeout.
  Each limit applies per process. A failed proof blocks that packet's timing.
* `starts.tsv` accounts for payload, navigation, replicas and framing once
  per image. Load, construction, persistence, build wall, and build plus
  both timed process walls are separate. The last includes opening and two
  passes per packet. Proof time stays separate. `processes.tsv` retains
  failures, peak RSS, sampled build scratch, CPU, faults, and optional extra
  resident bytes reconstructed by a worker. A blank counter means unknown.
* `events.tsv` preserves all proof, first and warm slots. The proof compares
  ordered SHA-256, scalar, row count and fold. Timed passes check the latter
  three. First starts a fresh process. Warm repeats in that process.
  File page state is unknown throughout. Labels identify the original slots
  even when reversed. Blocked suffixes and wrong answers remain visible.
* `totals.tsv` includes full-order and one-bound scans, the four previously
  expensive requests and their complement. Reconstructed triples, query-time
  sorting, buffering, nominal reads and bytes consumed by the answer fold
  are separate charges. The fold consumes 24 bytes per triple, 8 per ID,
  16 per join pair or scalar. A exposes partial batch work and proof cache
  deltas. Its nominal reads remain unknown. Logical work excludes any claim
  about physical device I/O or allocated workspace.
* `slots.tsv` compares every timed slot with A in the same trial and pass.
  `regressions.tsv` counts strict violations using twice candidate ns greater
  than three times A ns. Observed counts cover correct nonzero pairs even in
  partial streams. Complete counts and paired-ratio p99 require both processes
  successful and every pair resolved. Marginal p99 uses nearest rank on complete
  batches, retaining exact zero ticks. Marginal comparisons require nonzero
  tails. The p99 of paired ratios can differ from the ratio of marginal p99s.
  Never add overlapping groups or pool reversed starts.

## Optional production layouts

Use the same relation-trial binary with the [streaming POS writer](../../production/README.md#bounded-reverse-postings-in-c)
for every arm in this panel. The original default arm list is unchanged.

```sh
python3 -B next_packet.py run OUT --spo ROWS.spo --trial /path/to/relation-trial \
  --arms A B-independent C-shared-zero C-shared-reserve --starts 2
python3 -B next_packet.py pack OUT RUN.json.gz --plan-sha256 PLAN_SHA
python3 -B next_packet.py audit RUN.json.gz --sha256 PAYLOAD_SHA --tables NEWDIR
python3 -B -m unittest test_next_production test_next_packet
```

A stores four independent orders and B stores six. Both C variants use
the same 192 MiB stream planner. The reserve requires the zero control
in the same registration. Only construction enables the stream settings
and price trace. The 400 basis points apply to the all-reference POS file
including its directory and framing. They do not apply to the whole image.
The timed reader runs without price or cache tracing.

```text
Existing    worker → ordered answer check → paired slots against A
Additional  build trace + TLABC01 order lengths + POS directory → physical check
            proof projection and counts → sharing and packed fallback
            matching C starts → retained references and byte reconciliation
                              → paired slots against C-shared-zero
```

* `production.tsv` contains one row per planned production build. `sharing`
  describes the physical projection. `activation` distinguishes replacing
  references, leaving a reserve unused, and missing the zero control
  because of a failed or declined build. An active reserve can leave
  **zero** shared references. Such a file has no remaining donor sharing.
* The driver reads the bundle header and POS directory before image removal.
  The pack rechecks physical records against any retained image and the
  parsed prices against stderr. Offline replay checks the recorded lengths,
  byte categories and projection evidence. For each valid C pair the fall
  in descriptor count must equal retained frames. Each removed 22-byte
  descriptor leaves navigation. Local copies add those bytes and the
  reported extra. Total image growth must equal POS growth and the price.
  Donor bytes removed describe the writer's nominal full-posting model.
* Target and scan proof counts report observed packed intersection counts
  and ordinary fallbacks, with separate proof-prefix lengths. All three
  production adapters leave nominal read bytes unknown. Cache deltas apply
  only to adjacent proof snapshots. The same untraced clocks, failed-slot
  denominators and unknown page state apply as in the primary run.
