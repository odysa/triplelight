# When query-local memory policies can change an answer's cost

**The first question is whether the query reaches the operator.**
The original 2,658-request syntax census rules out the particular
blocking projection join studied in [the spill series](runtime-policies.md).
Scheduling its inputs can lower retained bytes on derived queries.
For the original workload the more promising experiment is to test a
disconnected mandatory component before constructing a large product.

These two experiments are independently disabled by default. Neither
changes the on-disk format. The evidence below was collected at the
listed source revisions. The combined implementation on base
`6ff39789655a17563705c250f746296676e4a2e4` adds compatibility checks.
It does not provide new end-to-end speed or memory measurements.

## Evaluation boundary

```text
Before
  SELECT → existing flat and path-ID shortcuts
           └─ fallback → recursive evaluation → projection → ID or owned rows
                               └─ blocking join → RAM or spill

After
  SELECT → same shortcuts
           └─ fallback → check the entire query, once
                     ├─ unary identity projections
                     │    → choose child order → original left/right join
                     │                            └─ RAM or spill
                     ├─ disconnected fixed-star component
                     │    → reverse closure → test leading-edge supports
                     │       ├─ complete absence → empty bag
                     │       └─ witness or inconclusive → ordinary evaluation
                     └─ otherwise → ordinary evaluation
                  successful rows → unchanged projection and delivery
                  cancellation or storage failure → query error

Component scratch within the same query budget
  visited vertices + FIFO      tiers or segmented linear hashing
  cursor state                 copied owners or borrowed FIFO positions
  posting work                 scalar, aligned or conditional exposure
  proof completes or defers    release all scratch before fallback
```

The selectors have disjoint algebraic domains. Unary scheduling requires
a projected leaf and projected right subtree over exactly one variable.
The component check requires a basic graph pattern joined to a path,
a separate mandatory factor and the full projected variable set.
Neither selector rewrites a nested subtree under a surrounding operator.
The [projection tests](../tests/spill/projection.rs) and
[component tests](../tests/spill/component.rs) enable both selectors
on the same budget, including forced spill, witness fallback, quota
refusal, LIMIT and both delivery modes.

Use a fresh `MemoryBudget` per request. `with_projection_order` controls
only sibling evaluation order. `with_component_guard` selects the serial
check. `with_component_flow` selects a batched check instead. Apply
`with_component_linear_frontier` and `with_component_window` after the
component policy. They change membership storage and owner retention,
respectively. The serial check ignores window mode. A work cutoff, missing
dictionary term, allocation refusal or vertex limit releases scratch
and restores ordinary execution. A witness is insufficient to determine
the output bag. Only exhaustive absence authorizes a successful empty
result. A failure in ordinary execution still fails the request.

## What to compare next

| Question | Observed evidence | Limitation |
|---|---|---|
| Is the missing memory in the spill file? | [V16](runtime-real.md) measured 96 original and 448 derived calls. All 96 failures were derived and preceded any write. On 98 of 112 writes the ledger peak was below the sum of the two live input payloads. | An operator reservation ledger excludes some resident input vectors. The payload floor alone did not exceed the quota in these 112 calls. |
| Can an earlier evaluation order help? | [V17](runtime-scope.md) reduced simultaneous input capacity on 106 of 122 matched synthetic successes. Sixteen tied. | All orders had the same completion count. A bottom count changes suspended capacity without improving the total input peak in these trials. The [logical bound](runtime-scope-bound.md) assumes contraction. |
| Which original requests merit an absence check? | [V18](runtime-path-pressure.md) tracked 74 historical path refusals. Thirteen of the historical unresolved cases also belong to the [20 lexical candidates](runtime-path-components.md). | The two groups of 20 in that audit describe different populations. A syntax match gives no correctness or recovery credit. |
| Is an absence check exact? | [V19](runtime-component-results.md) verified 352 synthetic tickets. The two larger budgets both deferred on 12 of 88 attempts for work limits. | Every synthetic baseline completed. The separate [original-request protocol](runtime-component-plan.md) requires independent verification. |
| Does a better bound imply fewer probes? | [V20](runtime-flow.md) aligned seeks never lost to matched cyclic counts across 177,496 groupings but lost to source-order first miss in 58,059. [V21](runtime-flow-minimax.md) gives sharp bounds for a specific family of exposure probabilities. | Empty-support request games price neither the whole engine nor all online algorithms. The clipped and whole endpoint comparators differ on 374 inputs. |
| Does batching reduce logical work? | [V22](runtime-flow-physical.md) used 594 synthetic graphs. Aligned groups of one used 91,902 charged operations against 123,172 for serial first miss on the IDs pass. | The scalar all-posting rule used 323,363. The aggregate hides supported and adverse cases. The metric excludes scheduling CPU and fallback evaluation. |
| What fits under byte pressure? | [V23](runtime-linear.md) reduced visited-entry payload from 24 to 16 bytes. [V24](runtime-window.md) saved another eight bytes per reserved cursor slot. | Linear hashing retains a quadratic collision adversary. On the deep V24 panel serial linear completed 332 of 420 calls per delivery, batched linear with a window completed 324, and copied owners completed 310. Window reads can dominate a long chain. |

For controlled follow-up, keep the disabled and serial aligned controls.
Vary membership storage first. Then vary batch width on inputs exposing
multiple live owners. Measure both scratch pressure and work wasted
before fallback, including successful requests. Repeating a generated
panel or changing delivery mode is a reproducibility check. The V24
matrix includes all V22 and V23 controls. Their denominators must not
be added. No shared-host observation here establishes a throughput win,
a competitive bound for CRJ as a whole or a reason to change defaults.

## Source pins and reproduction

The links above identify the public receipts, frozen plans and full
commands. Preserve these pins when reproducing the historical trials.

| Stage | Historical source |
|---|---|
| V16 | `ffa351b9088ead6f4fec81ef30e25383bcac90f6` worker and `dc7cbc15807a0bfcc07f2b739481a64b49333de4` controller |
| V17 | `0971b58303085c8664b03ec970efbedc2cdd1a65` design and `00af99c275f3d3af78e0d28543b9d8d4b0dff1c9` worker |
| V18 | `2620a5fb118638b202e62ca0427d43491bf788a5` archive and `0e765d6cbff1f2059f6d94543e2ba12caa6afdc0` syntax freeze |
| V19 | `11d983764c0f31d64792dbde529f3e0802fa3b43` guard and `379c1e3e17d53a8d5b894cc3c9511d9e0f5fa287` worker |
| V20 and V21 | `fe5f128a776a6d576742a3b5a8c008c93747a3b2` and `21644e4748d78a5d08a2071dac8e21ca5ff91076` |
| V22 and V23 | `af4430cc57b32235e383ad869e39dc44c58fd66b` and `f8936d2824cf4bc825842d29706b301e1105a7aa` |
| V24 | `9639c77f4a199e58e18f23f6a7be70d6fc1bee64` rejected launch and `8862647107fb48b04ba4d148aaebe8f0e3e7c5e7` corrected harness |

To verify the integration without private graph data, use the pinned
Rust toolchain, Python 3.11 or later and the prerequisites in
[AGENTS.md](../AGENTS.md). The following subset of
[CI](../.github/workflows/ci.yml) checks the two feature-gated binaries
together, the joint execution tests and the archived panels. Independent
source scans and full generated trials use the stage-specific commands.

```sh
set -eo pipefail
w=bench/vldb/wdbench
a=bench/results/runtime-accounting
cargo test --locked --manifest-path "$w/Cargo.toml" --bins
cargo test --locked --manifest-path "$w/Cargo.toml" --bins --features runtime-probe,owned,burst,spill-probe,component
cargo test --locked --test spill
cargo test --locked --workspace --features server,async
cargo test --locked -p triplelight-exec --lib --features rdf-12
cargo clippy --locked --workspace --all-targets --features server,async -- -D warnings
ci/deslop.sh
python3 -B -m unittest bench.vldb.spill.test_selection bench.vldb.spill.test_scope
python3 -B -m bench.vldb.spill.scope_plan | cmp - "$a/stream/scope-plan.tsv"
python3 -B -m bench.vldb.spill.scope_bound | cmp - "$a/stream/scope-bound.json"
python3 -B -m unittest bench.vldb.spill.test_path_pressure bench.vldb.spill.test_path_component
python3 -B -m bench.vldb.spill.publication verify "$a/stream/real-plan.json" "$a/stream/real-public.json"
python3 -B "$w/test_component.py"
python3 -B "$w/component_plan.py" | cmp - "$a/component/plan.json"
python3 -B "$w/component_verify.py" replay "$a/component/synthetic.json.gz" --output "$a/component/synthetic-summary.json"
python3 -B -m unittest bench.vldb.component_flow.test_flow bench.vldb.component_flow.test_window
python3 -B -m bench.vldb.component_flow.receipts
python3 -B -m bench.vldb.component_flow.linear_check | cmp - "$a/flow/linear-tariff.json"
for stage in physical linear window; do
    python3 -B -m "bench.vldb.component_flow.$stage" replay
done
```

Detailed real-query openings stay in private scratch. Public checks
can verify the committed aggregates and their invariants. Independently
matching a new graph run to a private commitment also requires that
run's opening and pinned source files.
