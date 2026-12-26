# CRJ operator evidence on the registered WDBench subset

This is a specialized, untimed IDs-worker diagnostic on ten registered requests over the 1,253,567,798-triple mapped snapshot. It measures certificate work. It provides no elapsed-time measurements, storage savings, HTTP results or full-corpus extrapolation.

The regular recorder captured nine operator frames per strategy. The expanded recorder captured all ten. Both runs matched ten typed reference bags totaling 732,075 rows per strategy. The nine common frames matched byte for byte. One additional fixed site declined on case 125. The older recorder omitted case 143 even with the larger answer limits. Its 413,014 distinct pairs and more than 647,000 deliveries exceeded both standard recording limits.

## Public verification

Run from a full checkout. No private store, query or tape is needed for these two commands.

```sh
python3 -B -m bench.vldb.crj.prefixes.visible.evidence
python3 -B -m unittest bench.vldb.crj.prefixes.visible.test_evidence
```

The [compact receipt](receipt.json) contains only aggregate counts, upper costs and digests. The verifier pins its bytes and rejoins the public [prefix](../crj-prefixes), [posting and mixed-price](../crj-posting-oracle) ledgers by registered request and policy. It checks closed historical cuts, schedule identity, cohort arithmetic, exact rational ratios and whether pooling tightens the reported intervals. It reconstructs the three aggregate reports and checks their SHA-256 digests using sorted, compact JSON.

The compact encoding exploits two observed equalities. All visible lower costs equal the corresponding historical sums. All reported extrema have witnesses in the tape model. Rebuilding those fields and matching an aggregate digest checks internal consistency. **A public reader cannot independently establish the new collector's frame or typed-answer matches, recompute witnesses, or verify a flow from these summaries.** The coverage, ambiguity counts and witness flags are attested observations. Replaying the private files below checks them. A digest alone cannot authenticate the collector.

### Price sensitivity

Each cell in the table is paid work divided by the sum of separate per-request optima. E charges each delivery, including list ends and repeated hits. U charges the first purchase of each distinct oriented width-one posting key within a request. A mixed price charges both. These are counterfactual bills of the recorded schedule.

| Price | Paired, nine | Meeting, nine | Paired, ten | Meeting, ten |
|---|---:|---:|---:|---:|
| E | 19780/12179 | 19420/11835 | 668034/410929 | 666578/409593 |
| U | 2681/1359 | 2680/1359 | 218097/38149 | 217989/38149 |
| E + U | 22461/14205 | 22100/13860 | 886131/478316 | 884567/477158 |
| E + 4U | 30504/20081 | 30140/19785 | 1540422/652060 | 1538534/650838 |
| E + 16U | 62676/39061 | 62300/39040 | 4157586/1188887 | 4154402/1188863 |

Case 143 alone contributes 648254/398750 paired and 647158/397758 meeting under E. The corresponding U costs are 215416/36790 and 215309/36790. For 143 the checker streamed the expanded frame for digest identity and transferred the exact historical prices. It did no new graph inspection, posting recount or endpoint proof for this request. Both arms therefore have nine bounded reconstructions and ten conditional historical transfers. The cost for 143 dominates the full result. The worst common nonnegative price ratio rises from below two to above five. Each mixed optimum is at least the matching weighted sum of pure optima, so the worse pure ratio bounds every common mixture and is itself attainable. An event-only competitive guarantee cannot supply the posting denominator.

### What the nine small tapes establish

The [technical proof and counterexample](../../vldb/crj/prefixes/visible/README.md) explain the completion model. Its alternative graphs preserve the recorded operator observations. They need not reproduce the immutable store manifest or the upstream query. The event optimum interval is 12179–12971 paired and 11835–12729 meeting. One event interval per arm closed initially, and five close after reconstruction. Pooling observations by predicate across both arms yields **no additional E improvement**. The U upper sum falls from 1768 paired and 1767 meeting to 1739 for each. The number of closed U intervals rises from one to five per arm. E + 4U and E + 16U each gain one closed interval. A single fresh predecessor in the pooled model changes four E optima per arm, increasing their sum by eight while retaining all observed frames.

### Before

```mermaid
flowchart LR
    W[W2 regular recorder] --> N[Nine matching frames]
    W --> O[One omitted frame]
    N --> L[Historical cut transfer]
    G[Graph reader] --> I[Prefix refinement] --> L
```

### After

```mermaid
flowchart LR
    W[W2 regular recorder] --> C[Compare common frames]
    B[Big70 expanded recorder] --> C
    B --> D[Ten matched frame digests] --> H[Historical prices]
    B --> S[Nine small frames] --> F[Forced graph and open lists]
    F --> P[Existing event and posting cuts]
    P --> R[Aggregate bounds and witnesses]
    H --> A[Public arithmetic and digest checks]
    R --> A
    C --> A
```

## Private reproduction

Use three clean checkouts for the two worker revisions and the W2 driver. The verifier runs from the current checkout. Use absolute paths, a private writable scratch area, the pinned WDBench checkout, its bare immutable mapped store and the [isolated V3 reference](../../vldb/wdbench/gap_isolated.md). The recorded worker hashes are in the receipt. Rebuilds may differ at the binary level. The checks require consistent worker identity within each profile and compare actual transcript digests.

```sh
umask 077
git worktree add --detach "$W2" 542344d5fae65897b4231c52122fe120cf38d8f3
git worktree add --detach "$STANDARD" 83eafe4243f60b9a3620b5d4ee3261bd68a6db89
git worktree add --detach "$BIG70" 0d4d34c0debbb91eb09683fb51cae94a14d1a7bb
export RAYON_NUM_THREADS=4
export TMPDIR="$SCRATCH"
cargo +1.100.0 build --release --locked --manifest-path "$STANDARD/bench/vldb/wdbench/Cargo.toml" \
  --bin wdbench-ids --target-dir "$SCRATCH/standard"
cargo +1.100.0 build --release --locked --manifest-path "$BIG70/bench/vldb/wdbench/Cargo.toml" \
  --bin wdbench-ids --features crj-expanded-trace --target-dir "$SCRATCH/expanded"

for profile in standard expanded; do
  for arm in paired meeting; do
    bash "$W2/bench/vldb/wdbench/delegated.sh" subset "$SOURCE" "$STORE" "$OUT/$profile-$arm" \
      --reference "$V3" --isolated-bnodes --case-list crj --crj "$arm" --crj-tape \
      --ids "$SCRATCH/$profile/release/wdbench-ids" --max-rows 1000000 --max-bytes 536870912 \
      --cache-mb 6144 --memory-mb 1024 --cgroup-memory-mb 12288 --timeout 60 --grace 2
  done
done

P="$OUT/expanded-paired"
M="$OUT/expanded-meeting"
python3 -B -m bench.vldb.crj.prefixes.visible \
  --paired "$P" "$P.private/events.trace" --meeting "$M" "$M.private/events.trace" > "$OUT/request.json"
python3 -B -m bench.vldb.crj.prefixes.visible --pool-source "$SOURCE" \
  --paired "$P" "$P.private/events.trace" --meeting "$M" "$M.private/events.trace" > "$OUT/predicate.json"
python3 -B -m bench.vldb.crj.prefixes.visible.evidence \
  --compare "$OUT/request.json" "$OUT/predicate.json" \
  --captures "$OUT/standard-paired" "$OUT/standard-meeting" "$P" "$M"
```

Use Linux with delegated cgroup v2 memory control and fresh destination names. Run separately from any timing trial. Keep captures and sibling private directories private. The last command checks both recorder profiles, streamed frame ranges, answers, controls, overlap and aggregate equality. It rejects a different transcript even when counts happen to agree.
