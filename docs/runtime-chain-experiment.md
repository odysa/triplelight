# Anchored chain diagnostic

The [executor note](runtime-anchored-chain.md) gives the admission rule,
bag proof and resource contract. This is a selected failure replay on a
shared machine. No latency or throughput comparison is planned here.

## Selection frozen before graph access

The pinned [registration](../bench/results/runtime-accounting/chain/plan.json)
commits to the corpus, prior evidence, admission set, controls, order,
budgets and synthetic graph. The parser selected 37 of 2,658 original
WDBench queries. These are syntax admissions. The execution report records
the actual selected operator.

| Earlier IDs / HTTP result on the admitted 37 | Queries |
| --- | ---: |
| Delivered on both | 10 |
| Too many rows / too many bytes | 11 |
| Too many rows on both | 2 |
| Blank-node comparison unavailable on both | 7 |
| Memory refusal on both | 7 |

The historical base is the two `full-crj1-*-meeting` logs validated by
`docs.vldb.rescore`. It has 752 paired memory refusals in the whole corpus.
Among the seven admitted paired refusals, two subsequent numeric HDT results
exceed the 100,000-row cap, two fit and three have no numeric result in the
pinned supplementary series. Other symbolic evidence is outside this
classification. The numeric gate includes the post hoc 1,280 MiB secondary
diagnostic. The unsuccessful 768 MiB attempt provides no positive evidence.

The trial takes *all* previously untyped paired refusals with a strictly
positive supplemental numeric length of at most 2,048. This selects three
queries. Both eligible queries are connected. The remaining query is a
disconnected negative control where the new operator must stay inactive.
This targeted subset cannot estimate the full-corpus probability of
recovery. A numeric match alone cannot establish answer equivalence.

## Physical protocol

Before

```text
wdbench-component → component policy + framing + capped SELECT + ledger
```

After

```text
wdbench-component → component policy ─┐
                                     ├→ common framing + capped SELECT + ledger
wdbench-chain ────→ chain policy ─────┘
```

Each binary has its own Cargo feature, command line versions and admitted
policies. The existing component protocol retains its original field names
and order. In `chain-v1` and `chain-fixture-v1` the request is

```text
(ids|owned) TAB (32|1024)/(off|replay|weighted|masked) TAB SELECT LF
```

The first token selects raw-ID serialization or executor-owned term
decoding. The second sets the nonspilling query budget in MiB and arm.
Intervention caps are 2²⁶ work events and 100,000 staged rows. The
deadline is eight seconds inside query evaluation and ten seconds around
the exchange including serialization and validation. Each typed answer
is limited to 100,000 rows and 32 MiB. Owned serialization constructs
the full string before applying that limit. Storage retains its own
1 GiB cache budget, separate from the operator ledger.

A ready message must confirm 1,253,567,798 triples for the real snapshot.
The driver verifies its manifest before and after the worker session.
Each interface and quota gets a new worker, giving four planned workers.
Within each worker, three queries cross four arms, rotating the initial
arm and reversing the sequence across quotas. This yields 48 assignments.
The driver logs child startup and shutdown. Exchange failures terminate
the affected process and the next ticket can start a replacement. Startup
or host guard failures stop new work and leave explicit unexecuted tickets.
One thread checks space and memory pressure at roughly 250 ms intervals
while the child is active. The separate graph-reader workload on this
machine may affect cache warmth and completion under a timeout.

The response line contains status, rows, body bytes, decision, ten chain
counters and fifteen common ledger fields. The full body follows. The
driver saves each complete frame and body privately and records commitments
salted by independent openings. Publish pooled counters only for the
two-member group when both frames exist and agree on the decision.
The control contributes statuses and denominators only. Query peaks
measure charged vector payload at simultaneous liveness. Process peaks
and faults use `wait4` with the host's native RSS unit, including worker
startup, retained caches, serialization, prior requests and shutdown.

Logical decisions, returned status, typed-body validity and independent
agreement are separate columns of evidence. Fallback after a decline
may produce a correct ordinary result without any chain delivery.
`valid_typed` counts syntactically valid canonicalizable answer bodies.
The comparison with an independent HDT multiset must also succeed before
a case is considered recovered. An unsupported blank-node comparison
remains explicit until a verified renaming succeeds.

## Reproduce

Use a clean checkout at the pinned runner revision, with a worker from
the recorded source. The worker source and runner must agree on all Cargo
inputs. The runner rejects uncommitted work. Set `private` to a new
private directory outside the checkout and `checkout` to the WDBench
revision in the plan.

```sh
export PYTHONPATH="$PWD:$PWD/bench/vldb/wdbench"
W=bench/vldb/wdbench
A=bench/results/runtime-accounting/chain
WDBENCH="$checkout" WDBENCH_CHAIN_KEYS="$private/keys.json" \
  cargo +1.100.0 test --offline --locked -p triplelight-exec --lib \
  anchored_chain_eligibility -- --ignored --nocapture
python3 -B "$W/chain_plan.py" "$checkout" "$private/keys.json" | cmp - "$A/plan.json"

cargo +1.100.0 build --offline --locked --release --manifest-path "$W/Cargo.toml" \
  --features chain --bin wdbench-chain
worker=$(git rev-parse HEAD)
bin="$W/target/release/wdbench-chain"
python3 -B "$W/chain_driver.py" "$bin" "$private/fixture" --worker "$worker"
python3 -B "$W/chain_report.py" derive "$private/fixture/private.json.gz" \
  > "$private/fixture-summary.json"
python3 -B "$W/chain_report.py" replay "$private/fixture/private.json.gz" \
  --output "$private/fixture-summary.json"
```

For an independent real replay, `store` points to the registered read-only
snapshot and `stop` is the Unix deadline of an assigned local resource
window. A custom `CARGO_TARGET_DIR` changes the binary path above.

```sh
nice -n 15 python3 -B "$W/chain_driver.py" "$bin" "$private/real" \
  --worker "$worker" --source "$checkout" --keys "$private/keys.json" \
  --store "$store" --stop "$stop"
python3 -B "$W/chain_report.py" derive "$private/real/private.json.gz" \
  --roster "$checkout" "$private/keys.json" > "$private/pooled.json"
python3 -B "$W/chain_report.py" replay "$private/real/private.json.gz" \
  --roster "$checkout" "$private/keys.json" --output "$private/pooled.json"
```

The transcript commitments are intentionally fresh on a rerun. Compare
answers and logical observations separately from process counters and
openings.

## Synthetic check

The [fixture transcript](../bench/results/runtime-accounting/chain/synthetic.json.gz)
and [summary](../bench/results/runtime-accounting/chain/synthetic-summary.json)
use worker and runner `4732a9f4caf6180cfc4fbbd4abfba269014a5e74`.
All 48 assigned responses passed the independent typed bag formulas.
Exactly 24 activated the intervention. All four workers reached readiness
and exited successfully. The largest process high-water mark was 5,390,336
bytes on Darwin. The four processes reported 2,274 minor faults and no
major faults. The two connected cases returned eight and four rows.
The disconnected control returned four.

For each quota and interface, the following sums cover the two connected
queries. The last column is the higher of the two query ledger peaks.
The values reproduced across both interfaces and both quotas.

| Arm | Seeds | Posting seeks | Metered events | Peak charged bytes |
| --- | ---: | ---: | ---: | ---: |
| Off | uninstrumented | uninstrumented | uninstrumented | 1,800 |
| Replay | 14 | 46 | 173 | 320 |
| Weighted | 10 | 34 | 139 | 320 |
| Masked | 10 | 30 | 131 | 320 |

The tiny graph validates the separate interventions. Weighted transportation
removes four seed visits. Combining sources then saves four more seeks.
These are logical costs on one deliberately overlapping graph. Broad or
disjoint closures may instead pay extra hash and queue costs.
The two implementations have different charge sites, so a difference in
query ledger bytes does not establish an equivalent RSS saving.

The [compatibility receipt](../bench/results/runtime-accounting/chain/compatibility.json)
compares 32 earlier component tickets between release worker
`379c1e3e17d53a8d5b894cc3c9511d9e0f5fa287` and a debug component build at
`4732a9f4caf6180cfc4fbbd4abfba269014a5e74`. Four small graphs each cover
the two interfaces and all four component arms. Every header, counter and
typed digest agreed. The original real component experiment still runs
its separately pinned binary.

```sh
python3 -B "$W/test_chain.py"
python3 -B "$W/chain_report.py" replay "$A/synthetic.json.gz" \
  --output "$A/synthetic-summary.json"
python3 -B "$W/chain_compat.py" "$legacy_component" "$current_component"
```
