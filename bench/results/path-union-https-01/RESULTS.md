# HTTPS crossover measurements

All ratios below divide left-arm time by right-arm time. Above 1× favors the right arm. Each [registered session](../path-union-https-trial-01/README.md) has its own baseline observations.

![Side-by-side time ratios, ordinary time changes and loss counts](overview.svg)

## Enabled search

A case comparison fixes query, interface and pass across eight paired blocks. The request column counts individual pairwise losses. The block column compares the sum of native times across the profile. See each case and stratum file for all regressions.

| Pair | Profile | Interface | Pass | Ratio | Time change | Cases lost | Requests lost | Blocks lost |
|---|---|---|---|---:|---:|---:|---:|---:|
| K/G | fan | Rust IDs | first | 8.2936× | -87.94% | 0/8 | 6/64 | 0/8 |
| K/G | fan | Rust IDs | repeat | 8.7517× | -88.57% | 0/8 | 1/64 | 0/8 |
| K/G | fan | HTTP | first | 6.6459× | -84.95% | 0/8 | 4/64 | 0/8 |
| K/G | fan | HTTP | repeat | 7.0186× | -85.75% | 0/8 | 5/64 | 0/8 |
| K/G | ordinary | Rust IDs | first | 1.0012× | -0.12% | 4/11 | 48/88 | 5/8 |
| K/G | ordinary | Rust IDs | repeat | 0.9770× | +2.35% | 8/11 | 53/88 | 5/8 |
| K/G | ordinary | HTTP | first | 1.0400× | -3.84% | 5/11 | 36/88 | 3/8 |
| K/G | ordinary | HTTP | repeat | 1.0124× | -1.22% | 8/11 | 46/88 | 5/8 |
| G/H | nested | Rust IDs | first | 9.0372× | -88.93% | 3/18 | 20/144 | 0/8 |
| G/H | nested | Rust IDs | repeat | 9.3721× | -89.33% | 2/18 | 23/144 | 0/8 |
| G/H | nested | HTTP | first | 6.9033× | -85.51% | 2/18 | 21/144 | 0/8 |
| G/H | nested | HTTP | repeat | 7.3811× | -86.45% | 2/18 | 20/144 | 0/8 |
| G/H | ordinary | Rust IDs | first | 1.0071× | -0.71% | 5/11 | 40/88 | 4/8 |
| G/H | ordinary | Rust IDs | repeat | 1.0035× | -0.35% | 6/11 | 36/88 | 4/8 |
| G/H | ordinary | HTTP | first | 0.9581× | +4.37% | 8/11 | 54/88 | 7/8 |
| G/H | ordinary | HTTP | repeat | 0.9907× | +0.94% | 6/11 | 46/88 | 5/8 |
| G/E | nested | Rust IDs | first | 12.8869× | -92.24% | 0/18 | 7/144 | 0/8 |
| G/E | nested | Rust IDs | repeat | 13.7120× | -92.71% | 0/18 | 6/144 | 0/8 |
| G/E | nested | HTTP | first | 9.3281× | -89.28% | 0/18 | 12/144 | 0/8 |
| G/E | nested | HTTP | repeat | 10.1105× | -90.11% | 0/18 | 8/144 | 0/8 |
| G/E | ordinary | Rust IDs | first | 0.9834× | +1.69% | 5/11 | 45/88 | 4/8 |
| G/E | ordinary | Rust IDs | repeat | 0.9513× | +5.12% | 8/11 | 51/88 | 6/8 |
| G/E | ordinary | HTTP | first | 1.0002× | -0.02% | 6/11 | 36/88 | 3/8 |
| G/E | ordinary | HTTP | repeat | 1.0700× | -6.54% | 3/11 | 38/88 | 3/8 |

## Same-binary controls on ordinary queries

U and W use the disabled selector in the left and right builds respectively. U/left and W/right compare disabled time with enabled time within the same binary. U/W compares disabled builds.

| Pair | Interface | Pass | U/left | W/right | U/W |
|---|---|---|---:|---:|---:|
| K/G | Rust IDs | first | 6.9810× | 7.1551× | 0.9768× |
| K/G | Rust IDs | repeat | 8.4916× | 8.3526× | 0.9933× |
| K/G | HTTP | first | 2.7331× | 2.7847× | 1.0207× |
| K/G | HTTP | repeat | 2.7951× | 2.8555× | 0.9910× |
| G/H | Rust IDs | first | 6.8557× | 6.9347× | 0.9956× |
| G/H | Rust IDs | repeat | 8.2222× | 8.1984× | 1.0064× |
| G/H | HTTP | first | 2.8025× | 2.6085× | 1.0294× |
| G/H | HTTP | repeat | 2.8248× | 2.8562× | 0.9798× |
| G/E | Rust IDs | first | 6.9133× | 6.6644× | 1.0201× |
| G/E | Rust IDs | repeat | 8.1564× | 7.6127× | 1.0193× |
| G/E | HTTP | first | 2.9088× | 2.6872× | 1.0828× |
| G/E | HTTP | repeat | 2.7271× | 3.0011× | 0.9723× |

## The prefix cutoff

Each stratum here includes both predicate orders on the 256-child fixture. The root's active slot equals the number of ancestors on this graph. Only the G/H session tests a bounded prefix. G/E separately tests unrestricted age checks against its G.

| Pair | Interface | Pass | Eight ancestors | Nine ancestors |
|---|---|---|---:|---:|
| G/H | Rust IDs | first | 8.5751× | 0.9816× |
| G/H | Rust IDs | repeat | 8.4722× | 0.9683× |
| G/H | HTTP | first | 5.4107× | 0.9424× |
| G/H | HTTP | repeat | 6.0089× | 0.9728× |
| G/E | Rust IDs | first | 7.8404× | 8.2191× |
| G/E | Rust IDs | repeat | 8.5057× | 8.8619× |
| G/E | HTTP | first | 4.9370× | 5.3806× |
| G/E | HTTP | repeat | 5.4743× | 6.0842× |

## Answer checks

Direct coverage requires a successful 60-second Jena reference. Model-only calls have independent graph evidence and a cancelled Jena query. Slice differences are legal alternatives within direct coverage. An attempt hitting the memory limit has neither answer nor speed credit.

| Pair | Interface | Assigned | Direct | Model only | Memory limit | Different slices |
|---|---|---:|---:|---:|---:|---:|
| K/G | Rust IDs | 1,104 | 1,090 | 5 | 9 | 8 |
| K/G | HTTP | 1,104 | 1,090 | 5 | 9 | 8 |
| G/H | Rust IDs | 1,492 | 1,478 | 6 | 8 | 8 |
| G/H | HTTP | 1,492 | 1,478 | 6 | 8 | 8 |
| G/E | Rust IDs | 1,492 | 1,478 | 6 | 8 | 8 |
| G/E | HTTP | 1,492 | 1,478 | 6 | 8 | 8 |

## Background activity

Each cell shows CPU readings immediately before and after that session. One core is 100%. The samples cannot attribute variance to a particular request.

| Pair | fseventsd | WindowServer | 27 busiest processes |
|---|---:|---:|---:|
| K/G | 100.0% → 100.1% | 68.1% → 74.3% | 228.4% → 227.8% |
| G/H | 101.6% → 101.4% | 74.9% → 74.1% | 240.1% → 236.1% |
| G/E | 101.4% → 100.4% | 74.1% → 74.0% | 236.1% → 227.7% |
