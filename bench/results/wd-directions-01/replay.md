# WDBench direction controls

This offline verifier targets one fixed #721 Linux collection on the mapped six-file base. It reads ordinary single-interface `run.py` records through `gap_pack`, joins them by frozen case ID and replays the same seven policies in both interfaces. The sweep has 37,212 assignments. Every slot keeps all 2,658 IDs, including failed and missing attempts.

The collection order starts with baseline IDs and ends with baseline HTTP. IDs use baseline, forward, reverse, heuristic, independent, paired and meeting order. HTTP reverses that order. The modes alternate. The baseline leaves `--crj` unset. Each slot has one binary, one requested policy and one scheduled attempt per case. The timed runner emits no dispatch log. Historical preflight checks cannot establish which algorithms ran in these sweeps.

## Public replay

Use Python 3.11 or newer and a full checkout with the existing public WDBench evidence. The verifier requires no engine, query text or data store. Set `PIN` to the **independently published SHA-256 of lock.json**. A digest taken from the same untrusted download does not authenticate it.

```sh
B=bench/results/wd-directions-01
python3 -IB "$B/replay.py" inventory
python3 -IB "$B/test_replay.py" -v
python3 -IB "$B/replay.py" check "$B/evidence" --pin "$PIN" --tables
```

Outside the checkout, pass `--repo "$REPO"` before the subcommand. Supply the checkout path as the first positional argument of `test_replay.py`. The tests generate a short synthetic schedule and retain the actual raw collector, typed comparison, worker, shape and cache checks. The public inventory independently checks the full frozen schedule and cohorts. Fixture outcomes provide no performance evidence.

Exit 0 denotes a consistent replay. Ordinary refusals, timeouts, missing independent references and recorded worker OOMs still appear in that report. Exit 1 retains reviewable problems, including missing assignments, unexpected errors, residual pages, ledger or coverage gaps and answer disputes. Exit 2 rejects an invalid invocation or structurally inconsistent evidence. A clean replay does not imply full coverage.

## Private collection handoff

Wait for the final external `INDEX` pin. Keep the original wrapper, directory tree, logs and proof inputs private. Set `EVIDENCE` to the import and binary evidence directory required by `gap_provenance.collect`. It needs `MANIFEST`, `worker.sha`, `importer.sha`, `bin.sha256`, `hdt.sha256`, `store.sha256`, `build.log` and `verify.log`. Keep the original importer entry and bind the two measured worker digests. `worker.sha` contains the measured source revision `f852799d7b308a8193d610461858b5ba64f0f06b` and a newline. `REF` is the isolated V3 export. `OUT` must be a new directory.

```sh
python3 -IB "$B/replay.py" freeze --raw "$RAW" --index-sha256 "$INDEX_SHA" \
    --wrapper "$WRAPPER" --reference "$REF" --evidence "$EVIDENCE" --out "$OUT"
python3 -IB "$B/replay.py" check "$OUT" --pin "$PIN" --tables
```

The raw path verifies every consumed indexed file, wrapper digest, time boundaries, status, order and the pack link to each measured ledger. It emits separate redacted gzip packs, two reports and a lock. Keep its `lock_sha256` outside the bundle and replay against it before staging `OUT` as `evidence/`. A wrapper index digest commits to the private inputs. Public replay independently checks their redacted projections and timing order. It cannot reconstruct logs, prove the executed shell command, or prove private producer authenticity.

A fallback input takes `freeze --packs "$PACKS" --out "$OUT"` with exactly 14 residency-aware `gap_pack` archives named e.g. `baseline-ids.json.gz`. It validates and repackages the contents and sets `raw_index_evidence` to null. This route has no private wrapper-index verification. Driver hashes identify the expected procedure. The 300-second startup timeout exists only in that procedure.

Only the closed evidence inventory is public. It contains public case IDs and structural labels, bag fingerprints, numerical measurements, approved metadata and digest commitments. No original query or RDF text, OS boot UUID, local paths, raw kernel string, worker logs or free-form errors enter the published files. Public checking rejects unexpected files, links, unknown fields, forged summaries and additional gzip members.

## Interpretation

* `cases.json.gz` gives the schedule in `assignments`. Its vectors follow the explicit 14-slot `order`. A per-case `typed_class` is an equality label for the observed count, typed digest and blank count. Null means no typed answer. Two successful unverified answers can disagree even if the baseline failed. A count-only tie never earns a match. `supplemental` holds a separate post-hoc comparison for 16 disjoint HDT witnesses. It never changes the 1,249 primary V3 verdicts.
* `summary.json.gz` retains per-slot outcomes, the standard funnel, worker lifetime and memory metrics, requested and observed residency, per-case refusal and timeout wall exposure, common verified IDs, paired transitions and sparse shape tables. `problems` names disagreements and evidence issues. `unsupported` in the funnel combines explicit unsupported, unsupported blank-node handling, query budget refusal, and row or byte limits. The raw status labels keep all five reasons distinct. Worker OOM and the two timeout types stay separate from that bucket.
* `pairs` contains 42 within-interface pairs in policy order and seven IDs/HTTP answer contrasts. Clock comparisons use only the same interface. Each within-mode pair reports its own verified intersection. Baseline comparisons also give the all-seven and all-fourteen fixed supports. Match gains and losses, including changes beyond either side's inclusive p95 and p99 thresholds, use the original schedule. Tail lists contain `[case, left_ns, right_ns]`. Differences are right minus left. The largest ten changes in each direction break ties by case ID. The strict test `2 × right > 3 × left` uses integers, with zero-clock pairs counted separately. Quantiles use nearest ranks. Differences of per-case clocks and differences of quantiles are distinct quantities.
* `shapes` uses `gap_shapes.tables` on every case and again on V3-covered cases in `primary_only`. Partitions retain ordered written paths, lowered sites, binding demand and static products. Overlapping site screens count a case once per group and expose site multiplicity. A prefix product requires `by_key` or `independent`. The coupled label alone does not qualify. `columns` defines the axes for independent cohorts, size, exposure, supplements and common sets. Status and baseline-change vectors follow slot order. Within each family, partitions sum to the family denominator. Overlapping screens must never be added.
* Historical exposure uses a locked no-work observer and the public registration. There were ten eligible cases, seven further static candidates, 227 other cases with a record and 2,414 other cases without one. Missing records do not prove rejection. All ten eligible cases have independent references, but `c2rpqs/143` has 709,993 rows and accounts for 413,014 of 416,443 historical ordered pairs. Its historical timeout stays visible. At most nine of the ten can verify under the 100,000-row cap. Two of the 1,249 V3 bags exceed that cap. Neither fact predicts current failure causes. The 30-case gate has no such static candidates.
* The ID helper clock and HTTP request/body-read clock have different boundaries. Request walls exclude startup and later reference scoring. `window_per_s` uses the whole between-observations interval, including startup and recovery, without adding request times again. Advice applies once per sweep. Zero sampled resident pages at that boundary cannot establish per-case cold reads. The maximum worker peak is an observed cgroup lifetime peak. It is not a per-query allocation estimate.
* `censoring` considers typed completions and deadline cases only. `capped_verified_sensitivity` brackets all assignments at the 62-second horizon. The latter charges an observed verified wall up to that cap, deadline lower bounds up to the smaller observed wall or deadline, and zero-to-horizon uncertainty for other unresolved slots. These are sensitivity calculations. Failed attempts never enter the verified latency set. With one scheduled observation per slot there is no replication for a causal speedup, significance or workload-generalization claim.
