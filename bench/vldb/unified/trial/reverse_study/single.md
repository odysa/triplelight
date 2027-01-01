# Charging reverse directory misses

The previous [100M experiment](../../../../results/unified-reverse-01/tier.md) added 29 lists without covering another direct request. Every missed lookup still had to examine more keys. Can the reader keep the useful list and avoid paying for a larger directory?

## Experimental reader

```text
D-lists   sample heavy runs -> price exact payloads -> admit by density -> binary search
D-single  sample heavy runs -> price exact payloads -> largest fitting run -> one comparison
                                                                     miss -> shared reader
```

D-single reuses the coarse sample, 64-row cost forecast, packed codec, full framing charge and 4% cap. Among qualifying runs with forecast above price it chooses the largest by count, breaking ties by fewer bytes and then key. An empty directory leaves the original representation intact. The choice is workload independent at construction, but the idea was motivated by this packet. It can lose badly if the workload favors a different run.

At most one exact key comparison adds 16 nominal bytes on each eligible miss. For a positive original charge C, the miss ratio is 1 + 16/C, hence at most 1.5 only when C is at least 32. No such ratio follows at zero. On a hit the posting replaces the operation, so the miss formula does not apply. Neither this bound nor the forecast measures disk blocks or latency.

## Counterfactual from archived operations

Run the following commands from this directory.

```sh
python3 -B directory_cost.py
python3 -B test_directory_cost.py
cargo test --locked --manifest-path ../Cargo.toml --features fiber reverse_lists
```

The script verifies the pinned archive with the original packet auditor. It reconstructs predicate-object keys from the oracle, checks lookup and hit decisions, and checks that subtracting 16 bytes per comparison recovers the shared cost on misses. In both mirrored proofs the two directories cover exactly the same one requested key. Replacing the search charge with one comparison gives identical predictions from each directory. This calculation assumes the selected posting remains identical, including its block boundaries. The experiment does not rebuild the 100M image or establish the full candidate set from the archived directories.

| Layout | Extra image bytes | Nominal bytes over 697 targets | Worst single request |
|---|---:|---:|---:|
| D-fixed | 0 | 77,586,097,688 | 19,293,959,304 |
| D-lists | 8,100,914 | 430,357,952 | 79,975,032 |
| D-tier | 23,668,824 | 430,368,832 | 79,975,096 |
| Single posting model | 6,219,410 | 430,355,232 | 79,975,016 |

Relative to D-lists the model removes 1,881,504 image bytes but saves only 2,720 charged bytes over this packet. The projected posting handles 20 calls among 170 direct lookups. The other 150 pay 2,400 bytes in total beyond the shared reader. The checker also counts charges above 1.5 times the minimum of the four columns per request. That retrospective minimum includes the model. It cannot establish a general amplification bound. No A comparison is possible with this meter because A has no nominal-byte observations. Broad-scan failures in the original experiment remain unresolved.

The next test needs an independent projection build, per-block access traces and a second workload with different keys. The large residual at slots 454 and 576 is particularly informative. Their 12,138 subjects fall below the coarse admission threshold.

## Counterexample from the actual reader

Run `cargo test --locked --manifest-path ../Cargo.toml single_directory_prices -- --nocapture` from this directory. The fixture contains duplicates and two eligible runs. All three readers deliver identical ordered triples.

| Predicate and object | Rows | Shared | Two lists | One list |
|---|---:|---:|---:|---:|
| 3, 5 | 456 | 365,928 | 992 | 976 |
| 71, 13 | 410 | 333,200 | 900 | 333,216 |

These are instrumented nominal bytes from complete scans. A hit saves 16 bytes compared with two entries. A miss on the omitted run costs an extra 332,316 bytes compared with two entries. One omitted scan therefore erases the savings of 20,769 retained scans. If the only requests are these two scans, and the omitted run has probability q, the single directory has lower expected read cost exactly when 332,332 q < 16. This crossover ignores construction and storage prices. One comparison bounds directory overhead but leaves the cost of reconstructing a missing run exposed. A hard cap on total reading needs a separate certificate for each unmaterialized run.
