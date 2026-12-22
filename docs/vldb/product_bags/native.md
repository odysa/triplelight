# Embedded ablation for mixed path products

The [preregistered panel](../../../bench/results/wd-product-bags/native-plan.json) fixes both arms and all 444 assignments before the first native attempt. See the [independent syntax census and typed reference](reference.md) for the 103 requests and their exclusions. The candidate uses `TL_FACTOR_ANCHORS=mixed`. Its control omits the variable in the same executable. Both request the execution plan and per-query memory diagnostics and discard inherited `TL_*` and `TRIPLELIGHT_*` controls.

| Order within the schedule | Requests | Attempts |
| --- | ---: | ---: |
| At most 100,000 projected rows | 47 | 94 |
| Ineligible original Jena controls | 16 | 32 |
| More than 100,000 projected rows | 56 | 112 |
| COUNT mirrors of the first stratum | 47 | 94 |
| COUNT mirrors of the third stratum | 56 | 112 |

The sole in-cap request without an existing typed answer goes first. All other eligible requests sort by query hash within stratum. Controls retain their earlier order. Each setting runs immediately beside its partner. The starting arm alternates within each stratum and reverses for mirrors. Every process receives exactly one request on the same immutable disk store. It uses one execution thread, a 64 MiB cache, a 128 MiB memory budget, 12 s deadline and 64 MiB response limit. A startup has a separate 60 s limit and a query has a 2 s grace period. The supervisor leaves 90 s before the end of its window. It starts above 16 GiB free and requires 15 GiB plus 192 MiB for each assignment, including storage for uncompressed hex payloads. Skips are final. Private compressed packets, process samples, plan markers and reservation ledgers remain sealed for replay. These are shared-host diagnostic observations with no throughput or latency claims.

`validate.score` checks the worker setting before dispatching the existing product consumer trace validator. A trace proves the attempted physical plan. A successful process alone does not. Each pair retains outcome and correctness changes, counts of confirmed activations and fallback paths, work counters, cumulative charged materializations, refusals, spill bytes and peak reserved bytes. Process samples have separate denominators and can miss short peaks. Every complete SELECT is checked against its strongest independent evidence. A cardinality check earns length credit only. A subsequent independent typed replay can upgrade that credit without replacing the primary archive. COUNT results must encode one exact integer. Delivery failures, supervisor aborts, startup failures, shutdown errors and unavailable samples remain visible.

## Reproduction

Build the frozen revision in an isolated checkout with a private target. Use a new private output folder for each capture. Set `checkout`, `store`, `worker` and `scratch` to absolute paths, and `stop` to the UTC end of an exclusive store window in `YYYY-MM-DDTHH:MM:SS` format. The final review also requires the acquisition directory described in [the independent protocol](reference.md).

```sh
umask 077
p=docs.vldb.product_bags
e=bench/results/wd-product-bags
python3 -B -m "$p.design" "$checkout" "$scratch/assignment.json"
cmp "$scratch/assignment.json" "$e/native-plan.json"
rev=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["worker"])' "$e/schedule.json")
(
  cd "$frozen"
  test "$(git rev-parse HEAD)" = "$rev"
  test -z "$(git status --porcelain)"
  cargo +1.100.0 build --offline --locked --release --manifest-path bench/vldb/wdbench/Cargo.toml \
    --features runtime-probe --bin wdbench-ids
  mkdir "$worker"
  cp "$CARGO_TARGET_DIR/release/wdbench-ids" "$worker/"
  cd "$worker"
  printf '%s\n' "$rev" > revision
  shasum -a 256 revision wdbench-ids > checksums
)
python3 -B -m "$p.capture" register "$checkout" "$rev" --output "$scratch/schedule.json"
cmp "$scratch/schedule.json" "$e/schedule.json"
python3 -B -m "$p.capture" capture "$checkout" "$rev" --worker "$worker" --store "$store" \
  --private "$scratch/native" --stop "$stop"
python3 -B -m "$p.review" "$checkout" "$scratch/native" "$scratch/primary.json"
python3 -B -m "$p.review" "$checkout" "$scratch/native" "$scratch/graded.json" --reference "$scratch/acquire"
```

The exact executable hash is local to a build. Response digests include diagnostics that can vary with process sampling and timing. A reviewer can reproduce all checks against the sealed archive or regenerate a fresh panel with its own commitments.

### Independent eligibility

Check syntax separately even when a live request is too expensive to finish. The Rust algebra gate consumes a private packet with one independent Boolean per original SELECT, keyed by the full pinned corpus order. It uses placeholder dictionary slots and never opens a store. The packet SHA-256 is `ddd637308a308c0c8657758ced1caf5417faa28358127f93952701f22808435e`. A syntax match alone gives no activation credit.

```sh
python3 -B -m docs.vldb.product_bags.parity "$checkout" "$scratch/private.tsv"
WDBENCH_MIXED_PACKET="$scratch/private.tsv" cargo +1.100.0 test --offline --locked \
  -p triplelight-exec --lib mixed_product_scope -- --ignored --nocapture
```
