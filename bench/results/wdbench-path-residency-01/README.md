# Can a cheaper plan leave the next query colder?

An earlier diagnostic found a slower first path query after reducing work in a preceding query. Could the preceding work have accidentally warmed useful pages? We kept the cheaper plan in every test and changed which 180 KiB an external process brought into cache during a fixed pause.

During the path query, 45 fewer subject–predicate–object (SPO) pages became newly resident. Across all equivalent arms, the path's mean native timer fell by about **4.5 ms in embedded Rust** and **3.9 ms over HTTP**. This makes selective external warming a plausible explanation for part of that earlier loss. The helper was expensive, other queries sometimes regressed and the entire HTTP worker bracket was slower. Keep this as a mechanism test. [An alternative to predicting page addresses](QUERY.md) uses only work already required by the current query.

## Replay from this directory

Use Python 3.12 with its standard library.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror replay.py
python3.12 -IBS -Werror tests.py
python3.12 -IBS -Werror replay.py --emit
```

[RESULTS.md](RESULTS.md) is generated from [facts.json](facts.json). Replay checks the entire schema, denominator arithmetic, nesting, page balances and rounded threshold decisions. Tests include synthetic invalid inputs and an independent scheduling oracle. This public aggregate replay starts after private acquisition and verification. The underlying measurements, pair checks, historical thresholds and provenance require the holder's records. No raw answers or individual timings are distributed. Aggregation reduces disclosure risk without guaranteeing anonymity.

## Experiment and denominators

One Linux boot, one immutable graph of about 1.25 billion triples, four Rayon threads, a 12 GiB worker limit, a 1 GiB query budget and a 6 GiB cache budget. The helper had a separate 256 MiB limit. Query limits were 60 seconds, 100,000 rows and 32 MiB. Embedded Rust returns IDs. HTTP includes its own protocol boundary. Keep the two clocks separate.

* Every fresh worker served a primer, a path query, a graph pattern query, then the same path and pattern again. Two initial observations showed zero resident pages on the six tracked files. Startup and the primer intervene before the first path. Cold file observations do not establish cold device state.
* Each interface had three calibration workers with an unreduced expensive primer, a reduced expensive primer and a reduced alternative primer respectively. Timing played no part in page selection. Test workers all ran the same reduced expensive primer with reduction enabled throughout.
* Per interface, four test blocks contained four fresh workers each. No timing or answer selected the observations. The 30 calibration and 160 test calls all succeeded, with no timeout, memory-limit event, restart, interruption, missing call, answer mismatch or unverified call. Prior activation and historical diagnostics are separate. This narrow diagnostic covers repeated calls to a few queries.
* The holder matched stored typed commitments on every call. The path and pattern account for 152 Jena-tagged comparisons. Primer references account for 38 supplemental comparisons. There was no independent rerun of an external engine or reconstruction of answer bodies in this replay.

## Which pages changed?

For each interface, consider the pages newly resident between the snapshots on either side of the first path query. Take the intersection for the two reduced calibrations, restricted to pages resident **before** the path in the unreduced calibration. Both interfaces selected the same 45 full 4 KiB SPO pages in 17 single-page and 14 double-page runs. Fifteen other newly resident SPO pages and every dictionary page failed the intersection. Read-ahead can include pages a query never consumes.

For each selected run, the first eligible disjoint placebo run of equal length had 64 unused cold pages on each side on the same file. All these pages were absent across all nine calibration snapshots per interface. A helper used private descriptors with a random-access hint, issuing one positional read per page in both treatments. It could populate shared kernel caches while leaving the worker's decoded structures alone. Address placement and seek spacing were uncontrolled.

The holder checked both sets were initially absent, that only the requested pages changed on the tracked files during the intervention, and that their states persisted at release. The helper and checks finished by 1.5 seconds after primer validation with at least 0.5 seconds of quiescence before release in the 2.000–2.010 second interval. The full post-helper snapshot precedes the roster-only release check. All test workers had an identical pre-helper SPO set. After accounting for the helper, the first path consistently completed the same set of 60 SPO pages. No new placebo pages appeared at follow-up. Variable dictionary residency accounts for the difference between 45 and the change in observed worker reads.

## Design and arithmetic

N reads all placebos, B all selected pages, S selects only the SPO component and O only the remaining component. The latter was empty. Thus N and O physically coincide, as do B and S. The frozen primary contrast is N−B per block, averaged over four blocks. Each target is half of an earlier signed loss rounded up to a nanosecond. Both interfaces must reach their respective threshold and every one-block omission must stay positive. Geometric B/N is the fourth root of the product of four paired ratios. Both order strata were positive. The design was deterministic.

Use **D = (N + O − S − B)/2** per block for the physical intervention. Equal block weights yield eight observations per exposure with four blocks per interface. The ratio reported here divides the placebo mean by the active mean. The remaining contrast (N − O + S − B)/2 and interaction S + O − N − B quantify variation between equivalent labels. No separate effect for other files is identifiable.

### Which drift can mimic the pooled gain?

In session order within each block, the pooled weights are either (+1, −1, −1, +1)/2 or their negative, equally often. Let residual costs be w, x, y, z after subtracting an arbitrary shared position effect and any block-specific line in session position. The latter drops out within each block and the shared effect drops out on averaging. Each residual contribution is, up to sign,

    (w − x − y + z)/2 = [(w − 2x + y) + (x − 2y + z)]/2.

Under zero treatment effect, the mean across blocks of the larger absolute second difference in each block must therefore reach the absolute pooled mean. [RESULTS.md](RESULTS.md) subtracts 0.010 ms to allow for rounding. The bound is tight for the mean contrast alone. Residuals equal to the signed weight vector times the pooled mean attain equality. Session position is ordinal. Unequal elapsed intervals, workload-specific stalls and treatment-correlated placement can defeat this sensitivity argument. It gives no probability or causal identification.

## Negative controls and full costs

The pre-treatment primer had a positive N−B difference in every Rust block. Pooled primer differences of about +32 ms in Rust and −24 ms in HTTP exceed the path effect in magnitude. Within each interface, every active first path beat every placebo first path. Every block also favored active for the sum of the four probes, for the first path minus its repeat, and for the product of first-path/primer ratios compared across exposures. These post hoc checks depend on the holder's records. They cannot eliminate hidden confounding.

The first pattern worsened on average for both interfaces, as did the HTTP path repeat. The five native clocks combined, worker bracket and enclosing service interval all worsened on HTTP. Host I/O pressure was higher with active reads in both interfaces. It covers whole worker sessions and unrelated activity can contribute. Every measured arm paid for a helper and a delay. Charging even the active helper's inner read phase serially would exceed the path gain. Without an untreated baseline, this evidence supports neither a deployable optimization nor a causal fraction of the prior loss. It establishes no statistical significance or corpus estimate. Keep defaults unchanged.

## Units and boundaries

* Label means for path and primer use 10 microseconds. All other cohort means use the units in their field names. Durations are rounded once within groups of four or eight. A difference of 10-microsecond means can err by 0.010 ms. Sums of four or five such differences can err by 0.040 or 0.050 ms. Geometric B/N is rounded to thousandths.
* Native timers refer to each API's query boundary. Wall is the enclosing first-path exchange timer. The sum of native calls excludes the pause, startup and observer work. The worker bracket includes startup, calls, observer overhead, delay and shutdown. Service encloses the worker bracket. The cold-check envelope also includes the surrounding cold protocol.
* Worker CPU uses cumulative accounting through the last exchange and a first-path delta. Helper CPU covers its own group. Each memory value averages per-session peaks. Peaks include charged file pages and cannot be added as simultaneous maxima. Pressure is the host-wide change in the “some” stall counter during the worker session.
* Read pages are 4 KiB units from process read-byte deltas between exchanges. Worker totals cover readiness through the final exchange. The path delta spans the pause and agrees in every test with newly resident SPO and dictionary pages. Helper bytes cover its positional reads. These counts omit startup, auxiliary accounting and device-level attribution. Repeats added zero worker read bytes. The helper read phase includes descriptor work and accounting inside the child. The full helper includes creation and teardown.
