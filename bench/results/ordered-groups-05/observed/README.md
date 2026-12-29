# When can a reachability join skip the final sort?

One side of a reachability join supplies `g, h` and the other supplies `a, b`. A query orders by
`g, a, h, b` but returns only `g, a, b`. Can the engine emit the right sequence directly from the two
sorted sides of the join? A test on the endpoint pairs actually reached can permit this even when the
existing guard refuses. Here **legal** means the engine can safely omit hidden `h` from the final
ordering. Each **late** case has a single crossing that would change the visible sequence. All
queries are valid SPARQL. See the [ordering argument](METHOD.md#scope-of-the-guard).

**The new check beat the existing guard in all 288 legal matched calls.** The comparison with direct
packed sorting was much closer. Across the legal trio, embedded Rust query time fell by 5.75% on the
first pass and 5.13% on repeat. HTTP query time rose by 2.77% and 11.06%. On the three crossing
cases, the new path lost to packed sorting in all 288 matched calls.

This study used a 25,047-triple synthetic graph, 36 correctness cases and six timed cases on one
macOS boot. All 576 diagnostic and 2,304 timed responses matched the assigned ordered answer
commitments. There were zero query failures, timeouts or omitted calls. The
[complete tables](TABLES.md) include all six contrasts, order splits, distributions, throughput and
process memory.

## What the comparisons mean

| Arm | Policy |
|---|---|
| F | Preserve the grouped join and use packed ordering on complete keys |
| V | Admit direct output when the existing visible-key guard permits it |
| X | Check for a strict crossing among actual hits before direct output |
| S | Run V again in a separate process with identical engine settings |

X/V is the registered primary comparison on the legal trio. X/F compares against the practical packed
alternative. X/S repeats the primary contrast with the second control process. S/V measures variation
between identical implementations. Ratios divide numerator time by denominator time. Lower values
favor the numerator. Each estimate is the geometric mean of 24 matched ratios of block totals. Both
passes share a process. The first pass can already have a warm OS cache.

| Set | API and pass | X/V | X/F | X/S | S/V sham |
|---|---|---:|---:|---:|---:|
| Legal | Rust first | 0.061921 | 0.942491 | 0.060878 | 1.017134 |
| Legal | Rust repeat | 0.053017 | 0.948745 | 0.052990 | 1.000506 |
| Legal | HTTP first | 0.220977 | 1.027740 | 0.216839 | 1.019085 |
| Legal | HTTP repeat | 0.208865 | 1.110606 | 0.207008 | 1.008970 |
| Late | Rust first | 1.068397 | 16.210349 | 1.069874 | 0.998619 |
| Late | Rust repeat | 1.027417 | 17.758704 | 1.030178 | 0.997320 |
| Late | HTTP first | 1.042064 | 4.966800 | 1.044597 | 0.997575 |
| Late | HTTP repeat | 0.989950 | 5.203175 | 0.982370 | 1.007716 |

**Every observed decline preserved the answer.** In the separate diagnostic processes V
and S declined all six cases, X admitted the three legal cases and declined their three crossing
partners, and F handled all six directly. A declined path discards the attempted grouped output and
re-evaluates the ordinary join. Avoiding that replay can explain much of the X/V difference. Timing
traces were disabled. Per-call route choices and cache hits during timing remain unknown.

## Where X lost

* **Even legal inputs vary.** X/F was above one on `foldok` in all four API and pass combinations.
  Packed sorting coalesced its 8,192 rows into just 512 runs in diagnostics. X had 1,024 emission
  positions. Over all three legal cases X lost 139 of 288 individual comparisons with F.
* **A late crossing can erase the savings.** On the six-case mix X/F was 8.593383 and 9.480135 in
  Rust, and 2.981552 and 3.173931 in HTTP. As a post hoc sensitivity check, reweighting the pooled
  Rust clocks would erase the legal savings at approximately 0.38% or 0.29% late requests,
  respectively. The panel provides no estimate of that frequency in production. See the
  [calculation and assumptions](TABLES.md#exploratory-cost-of-late-failures).
* **Memory follows the full session.** Each process handled all six cases twice. The X/F peak RSS
  ratio was 4.154590 in Rust and 4.521143 in HTTP. X used less peak memory than V. These process
  peaks cannot identify which case caused the allocation.
* **The paired inputs also change sorting work.** The F run counts stayed equal within each pair, but
  the measured distribution passes rose from 3 to 4 on ridge, 2 to 4 on fold and 3 to 4 on dense. The
  legal-to-late difference includes more than crossing detection.
* **Order and machine load matter.** Background processes had high CPU usage at both timing
  boundaries. On repeated legal HTTP, X/F was 1.192254 when Rust led and 1.034550 when HTTP led. On
  first-pass HTTP for `denseok`, launching X before F gave 1.023726 and the reverse order gave
  0.962982. Among 144 individual contrasts, 18 changed direction with launch order, including 12 S/V
  comparisons. No call was discarded for load or order.

A useful follow-up would keep the grouped producer alive on a failed crossing test and hand its hits
to packed ordering. This could remove the most expensive consequence of a refusal. That strategy was
not measured here. The data do not support enabling X by default.

## Reproduce offline

Run from this directory with Python 3.12 and the standard library. The
[source packet](source/README.md) verifies the graph and answer commitments. The timing replay checks
every assigned receipt and reproduces eleven archived analysis tables byte for byte. The
[measurement notes](METHOD.md) explain the clocks, assignment rules and limits of this evidence.

```sh
python3.12 -IBS -Werror source/verify.py
python3.12 -IBS -Werror replay.py
python3.12 -IBS -Werror tests.py
python3.12 -IBS -Werror tables.py --check
```

To inspect every loss, choose a fresh export directory.

```sh
RUN="$(mktemp -d)"
python3.12 -IBS -Werror replay.py --out "$RUN/results"
```

The export includes 2,253 slower single-case comparisons out of 3,456 and 1,093 slower block totals
out of 1,728. Neither comparison set contained ties. The same request participates in multiple
contrasts. These are time regressions among successful answers. Replaying these clocks requires no
running database or network access.
