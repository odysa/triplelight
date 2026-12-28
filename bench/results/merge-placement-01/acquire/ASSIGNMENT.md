# Proposed 216-worker crossover assignment

Run `node schedule.cjs` to check and emit a deterministic JSON array in the prior study's worker schema. Retain array order. Indices are zero-based. Each worker makes its four listed calls and repeats that same sequence once in the same process. Bind the schedule and all input, binary and control identities before taking measurements.

## Design

Cross six layouts with IDs and HTTP. Each of six blocks has twelve consecutive groups of three fresh workers. The three workers share a layout, mode and phase order. M means stock, O means the candidate without the switch and F means the same candidate with the fence request. The primary contrast is F versus O. Keep M as a build control and require separate binary provenance. If M and O are byte-identical, treat them as a repeated control. A fourth arm would need a separate intervention and a new balance check.

The first three blocks use fixed seed rows. To construct the last three, take blocks 1, 0 and 2 in that order, reversing the order of the groups, the workers in each group and the four phases. The matched block pairs are (0,4), (1,3) and (2,5). This ordering avoids immediate repetition of the same layout at a block boundary. The paired blocks are temporal counterbalances without being separate independent acquisitions.

The generator checks the following properties.

* Each layout/API cell sees all six worker orders exactly once. Every worker pair occurs consecutively twice in either direction. O and F have signed position gaps −2, −1, −1, +1, +1 and +2. The nonadjacent cases put M in the middle. At fixed degree, mode and block, the partial and clustered groups have opposite worker order, so their O/F gaps have identical magnitude. Within a layout and block the two APIs also have opposite worker order.
* Every API/arm combination occupies each absolute worker slot 0 through 35 once across blocks. Every specific layout/API/arm has one appearance in each six-worker band and a mean global launch index of 107.5. Each arm occupies all three positions once in the first half and once in the second half of that cell's six appearances.
* Every arm permutation sees each phase three times at every pass position globally. Each block has three groups for each phase at every position. Within each API and block or each layout/API cell, every phase appears once or twice at each position. The four adjacent O/F groups in every cell put each phase in each slot once. Each O/F direction sees three distinct lead phases.
* Within a cell, the seven transitions in each eight-call worker, counted once per group, give 42 transitions across six groups. Each distinct directed phase pair occurs three or four times, with exactly equal counts in opposite directions. Calls sharing a worker are still dependent.
* Within blocks, group transitions alternate APIs and change layout. All 60 possible directed API changes between distinct layouts occur once or twice, with each transition mirrored. At group boundaries each cross-API pair of arm labels occurs three or four times per direction. The five seams between blocks are outside that mirror guarantee. Across all 215 consecutive worker transitions, each equal-arm edge occurs six times and each unequal-arm edge 33 times except M to O, which occurs 32 times.

This finite assignment controls the listed margins. It does not guarantee independence from time-varying host load or longer cache histories. The first three blocks start on IDs and the last three on HTTP. A single seam has HTTP on both sides. Phase order can differ across layouts and modes. Exact call pairing holds within a group.

## Analysis and clocks

Require full qualification and independent answer checks for every worker. Preserve all assignments, failures and raw receipts. If an observation fails, record the incomplete pair and withhold the affected complete-panel estimate. Never silently replace a failed worker.

For each layout, API, block and pass, pair the four requests by phase and slot. Sum `ids_ns` for IDs or `http_ns` for HTTP. Compute the corresponding `wall_ns` contrast for those exact same calls separately. Keep `session_ns` as one measurement per eight-call worker. Report the whole-session contrast without assigning parts of startup or shutdown to a pass. Never add nested clocks. Keep APIs separate.

For positive times, let d be log(F total / O total) within a group for one clock and pass. Take the mean of d over the two blocks of each matched pair. The reversed arm order cancels a common linear position effect on log time. Report each of the three pair estimates and their equal-weight mean, with the raw ratio of sums alongside. Compare the clustered and partial d values within degree, mode and block before averaging over matched pairs. This compares two admitted treatments when both pass preflight. Report both signs of the order difference, the adjacent-only subset, the separated pair and leave-one-matched-pair-out sensitivity. Keep the stock comparisons separate. The 24 calls per cell, arm and pass share six processes.

## Ex ante budget

The 216 timed workers mean 108 per API and 1,728 responses. The previous panel's 54 whole-worker `session_ns` observations per API averaged 82.859 ms on IDs and 92.156 ms on HTTP. Applying those means to 108 workers each yields 8.949 and 9.953 seconds, or 18.902 seconds of aggregate worker-session time. Applying the respective prior nearest-rank p95 values of 106.339 and 98.332 ms to every worker yields 22.104 seconds. This second scenario is a sensitivity check. Neither figure predicts the full job duration.

The session clock already includes startup, both passes, body writes, hashing and shutdown. It excludes inter-worker work and independent grading. If the prior compact serialization is unchanged except for six added IRI bytes per row, the 1,728 timed bodies occupy about 6.26 GiB. Budget separate space and time for qualification, reference generation, data preparation, snapshots, answer checks and receipts. Mirroring the earlier protocol requires 36 untimed four-call workers, 72 separate EXPLAIN cases and 24 independent graph/query references. No performance observation comes from this design exercise.
