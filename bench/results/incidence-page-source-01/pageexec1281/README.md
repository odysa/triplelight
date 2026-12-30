# Exact block unions for predicate-local weighted counts

A smaller set of posting entries can scatter across more blocks. This standalone experiment prices the union of the blocks the executable will actually fetch for labels F and inverse positions V. The query, original SEG encoding, margin extraction, independent answers and certified interval structure are those in `../marginreal1264`. No graph copy or index build is required.

## Objective and limitations

The unit is a 4,096-byte file-aligned read window, clipped only by EOF. On every predicate a new block bank starts empty. Counting a page shared by several requested words or regions once per frame matches the program's read requests. An F and V request can share a window even though the two packed axes are disjoint. Unused neighboring bytes in the same window are charged. Cross-predicate reuse, SEG headers and the separate S/E margin scan are outside the F/V byte metric. The kernel measures actual process time including all these steps. OS readahead, physical disk transfers and CPU cache lines are unobserved. A file window can contain many codec pages or parts of one. We make no claim about an information-theoretic lower bound.

F/V directory metadata required by the planner is **included** in the objective. For a packed page the planner reads only its second descriptor word, extracting width and origin. It never examines a base value, payload label, inverse slot, oracle answer or join result to select lists. The reader retains every metadata window through the end of the frame, including unused portions. A preloaded window costs zero additional bytes when a list later touches it. If a single file page meets multiple requested regions, the bank pins it until the frame closes. Other pages are consumed monotonically and held in one cache per region. An attempted second load of the same page is a hard error. Unplanned controls can avoid planner reads entirely.

## Exact restricted minimization

Let a free piece have positive cost under the cheapest logical single orientation. Keep the local logical rule on every free piece except the most expensive one, breaking ties toward the earliest rank interval. This pivot has the following choices.

1. Choose row or column and omit any one degree class on that axis.
2. At each unit-slack cut k with a strict row-degree drop, choose a high or low threshold pair satisfying the original boundary tests.

We also admit the original frame-wide uniform, per-piece local and mixed plans. For zero free pieces no bytes are needed. For exactly one, all canonical choices above are optimized jointly. For multiple free pieces the method considers the stated finite family. It cannot certify that two or more simultaneous changes would fail to improve it.

A contiguous interval of slots intersects precisely the words between its first and last occupied bit. For paged axes split at each packed-page boundary and include both selected descriptor words. A zero-width run has no payload words. An implicit inverse has no V directory or payload. Consecutive equal degrees can be coalesced because every admissible decision treats them identically. The resulting scan needs the ordered marginal lengths and page shapes, without reconstructing any adjacency.

For each aligned block, record the three original plans' access bits, whether a fixed local piece uses it and the smallest and largest contacting pivot degrees on each side. First account for the mandatory metadata blocks and any fixed local blocks only once. For rank-one choices, every remaining block with pivot contacts on the chosen side costs its length unless all those contacts have the same omitted degree. A histogram of these homogeneous blocks prices all choices.

For a high corner let q(k) be the nonincreasing row threshold. The block is avoided when its minimum row degree is at least q(k) and its minimum column degree is at least k. Absent contacts always pass. One inequality defines a suffix and the other a prefix, so their intersection is one interval of admissible cut indices. For low corners replace minima by maxima and reverse the inequalities. Add the block length to each interval using two difference-array updates. A prefix sum prices every candidate, including blocks shared by both sides. Each block is counted once. Minimize total requested bytes, then logical entries, then deterministic rule and threshold order.

The worker checks every predicted block's membership against the actual stream before accepting a result. Each frame also verifies the union byte total, selected-list price, forced encounters, duplicate entries and residual edge identities. The independent Python replay checks every weighted answer and aggregate budget. It compares the five forecast totals across arms and links the unmodified original, direct reader and planned mixed rule by logical work. The uniform, local and mixed forecasts are all physically executed in trace. The raw aligned page sets are checked in the worker and discarded. Detached replay cannot reproduce a block membership check without the graph.

## Arms and receipts

| Arm | Reader | Plan |
|---|---|---|
| raw | Original region-relative 4 KiB windows clipped at region end | Original logical mixed executable, unmodified |
| direct | Aligned shared bank | Original logical mixed, no block planner |
| mixed | Aligned shared bank | Compute all forecasts, retain original logical mixed |
| local | Aligned shared bank | Compute all forecasts, retain original local |
| uniform | Aligned shared bank | Compute all forecasts, retain original uniform |
| rank | Aligned shared bank | Best uniform, local or pivot degree-class omission |
| page | Aligned shared bank | Best rank, original mixed or pivot corner |

For `raw` the byte metric is the original clipped F/V requests. The policies deliberately differ in read granularity. Compare `direct` with `raw` for the effect of alignment, `mixed` with `direct` for the planner's overhead, and `page` with `mixed` for the effect of changing the lists. The original byte metric can be substantially smaller on tiny frames.

`pages` and `bytes` give the union for the planner and selected lists. `metadata` and `selected` count the two component page sets and can overlap. `shared` counts pages serving more than one selected stream and `cross` counts selected pages shared between F and V. The two sizes `bank_bytes` and `peak_arrays` are capacities of specific arrays at settlement. They exclude allocator overhead, plan tables, stacks and transient allocations. Darwin wait4 reports whole-worker peak RSS separately. `choice` values 0 through 7 mean direct, uniform, local, mixed, row, column, high and low. `active` counts positive local pieces. `classes` and `corners` describe pivot candidates. The subobject `prices` in the aggregate receipt retains the *original list solver* totals. For physical work use each arm's `fetched`, `probes` and `totals`, and the paired `page_minus` deltas.

Trace runs seven independent processes. Timing runs raw, page, mixed and direct, then reverses the order. Trace and timed repetitions must agree on every deterministic observation. The time budget per child is 900 seconds on the registered SEG and 20 seconds on the fixture. Parent polling at about 20 ms affects process intervals. Phase clocks cover margin reconstruction, planning and setup, each direction and final settlement. Admission hashing, prior histogram generation and solver time are separate from the worker. The cache state after admission hashing is uncontrolled. Report both rounds, all ties, reversals, partial outputs and failures. Do not infer cold-cache performance or publish synthetic smoke times as benchmarks.

## Reproduction

Preserve the sibling directory structure. Use Bash, shasum, rustup with 1.100.0, CPython 3.12 and 3.14 on Apple Silicon Darwin for acquisition. Use absolute, physical, immutable paths. Set `ROOT` to a fresh output directory outside all source trees. These commands start in `pageexec1281/src`.

```bash
set -euo pipefail
umask 077
KIT=0584e163493e513eee6dacd40e9271135917be6d70e3000d5460d2d6773239a3
BASE=b8ea8ca936087a8af0074ee98199ffb1b4ada17055171183390aade209c720e5
HKEY=d9a338550cffbf441822f097c7f91602459bb137a2cb20d1aa84f9900e510413
verify_inventory() {
    (cd "$1" && printf '%s  SHA256SUMS\n' "$2" | shasum -a 256 -c - && shasum -a 256 -c SHA256SUMS)
}
verify_inventory . "$KIT"
verify_inventory ../../marginreal1264/exec "$BASE"
verify_inventory ../../marginreal1264/hist "$HKEY"
mkdir -m 700 "$ROOT"
python3.12 -IBS -Werror tests.py
python3.14 -IBS -Werror tests.py
EXE="$ROOT/page"
RAW="$ROOT/raw"
rustc +1.100.0 -vV > "$ROOT/toolchain.txt"
rustc +1.100.0 --edition 2024 -Dwarnings -Coverflow-checks=yes --test main.rs -o "$ROOT/unit"
"$ROOT/unit"
FLAGS=(--edition 2024 -Dwarnings -Coverflow-checks=yes -Ccodegen-units=1 -O)
rustc +1.100.0 "${FLAGS[@]}" main.rs -o "$EXE"
(cd ../../marginreal1264/exec && rustc +1.100.0 "${FLAGS[@]}" main.rs -o "$RAW")
shasum -a 256 "$EXE" "$RAW"
```

Record the builds as `BIN` and `OLD`. Supply `PACK` and `SOLVER` from supporttruth1179 and margin1261. The optional stress helper instruments a private copy to force up to four corner ordinals per synthetic frame. It accepts only the prescribed 2,149,992-byte fixture. The instrumented executable must never be used for measurements.

```bash
python3.12 -IBS -Werror ../../marginreal1264/exec/factory.py "$ROOT/pool" "$PACK" "$SOLVER"
python3.12 -IBS -Werror ../../marginreal1264/exec/negative.py "$EXE" "$ROOT/pool" "$ROOT/refusals"
python3.12 -IBS -Werror ../corner_qa.py "$ROOT/pool" "$ROOT/stress"
SEG="$ROOT/pool/graph.seg"
INPUT=(pool "$ROOT/pool")
RUN="$ROOT/synthetic"
```

For a real campaign substitute the registered SEG and the same previously audited histogram, solver and detached pins used by `marginreal1264/exec`. `HPIN` identifies the histogram's EVIDENCE.sha256. `PPIN` identifies the solver's summary.json. Retain the prior independent oracle commitments and calibration costs externally.

```bash
SEG="$REAL_SEG"
INPUT=(real "$HIST" "$HPIN" "$PLAN" "$PPIN")
RUN="$ROOT/real"
```

For either set, assign `A` and `B` from the respective printed evidence commitments and store them independently. Every attempt needs new output paths. A failed run stops issuance and leaves partial files plus an incomplete inventory when possible.

```bash
python3.12 -IBS -Werror trial.py run "$KIT" trace "$EXE" "$BIN" "$RAW" "$OLD" "$SEG" "$RUN-trace" "${INPUT[@]}"
python3.14 -IBS -Werror trial.py audit "$KIT" "$RUN-trace" "$A"
python3.12 -IBS -Werror trial.py run "$KIT" time "$EXE" "$BIN" "$RAW" "$OLD" "$SEG" "$RUN-time" "${INPUT[@]}" "$RUN-trace" "$A"
python3.14 -IBS -Werror trial.py audit "$KIT" "$RUN-time" "$B" "$RUN-trace" "$A"
```

## Synthetic check and failure record

Across 1,764 synthetic frames and 577,140 edges, all seven traced arms and all timed repetitions agreed with the independently enumerated counts. The stress helper checked 172 high and 224 low candidate executions. Fourteen malformed policies were rejected. The first temporary stress instrument mistakenly inserted a variable in two scopes and failed to compile under denied warnings. The revised helper targets the single candidate-selection site. No original worker was altered.

The selected plan fetched 4,608,000 bytes compared with 4,710,400 for planned mixed. Against direct it saved 32,768 bytes in aggregate, with 22 wins and 14 losses. It used 58,922 logical entries versus 55,095 for mixed. The original executable requested only 208,056 bytes. This large adverse result reflects tiny frame boundaries and fetching adjacent file pages. No performance improvement on real graph data follows from this fixture.
