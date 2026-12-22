# Registered V5 owner-pressure matrix

The [static study](packed-budget-evaluation.md) predicted admission
under a family of fixed competing charges. This follow-up tests the
implementation on generated integer IDs with known physical spans,
a different input from the WDBench mapping. It freezes all settings
before running the native probe. No elapsed-time comparison is planned.

## Experiment

* One storage test executable built from `bb85d4647e59329ed529484df74e6d232eeb692a`
  plus a [test-only probe](../bench/vldb/packed_study/budget_probe.rs).
  The executable must be identical in all 14 fresh serial processes.
  Set a 180-second per-process timeout. Check at least 15 GiB free
  before each launch. Keep every refusal, timeout, error and mismatch.
* Generate separate immutable V5 files for each operand, one key per
  file with independent counter slots. The names POS, SPO and PSO
  separate counter slots. These synthetic physical inputs
  lack an RDF dictionary. Each file gets one
  seventh of the 64 MiB cache target. Keep a 589,048 B net packed
  pool per index. The extra full-funding control replaces only
  its owner's net credit by 1 MiB. Keep every decoded cache unchanged.
* Apply the [registered](packed-budget-protocol.md) debits of 0,
  32, 64, 128, 192 and 256 KiB to the actual owner. Use two calls
  per case and debit. Clear logical caches before the first and
  leave the second warm. The host page cache is uncontrolled.
  The separate anchor also receives two calls. Discovery, direct
  execution and scalar fallback have separate read counters.
* Use streaming fences or three-way windows, exact workspace sizing,
  span-aware targets and closed overlap clipping. Keep boundary
  replay and additional compressed retention disabled. Add a
  cursor-only control and two split controls with and without the
  one-frame floor to the original 11 local settings. A decline must
  precede all output. Execute native seek/count fallback and verify
  the final ordered digest for every call.
* Capture actual debits observed in checks and consumer callbacks,
  including peer credit. Require full terminal refunds. Forecast the
  physical frame lengths, admission and grouped source read count
  independently of the worker. Compare disabled to the 256 KiB floor,
  split to split with floor, and admitted sources to the full-credit
  anchor. Keep any scalar-versus-direct read regressions. Calls are
  storage operations. There are no HTTP or SPARQL claims.

## Inputs and commitment

For source cardinality `n` and stride `d` generate subject IDs
`1 + 16di` for `0 ≤ i < n`. The first target is `1 + dj` for
`0 ≤ j < 17n`. On empty add one to each target ID. A third operand
uses `18n` positions and shifts IDs at `j mod 48 = 16` up by one.
It excludes exactly source positions `i mod 3 = 1`.

| Case | n | d | Purpose |
|---|---:|---:|---|
| One | 1,024 | 524,288 | Single-batch exclusion |
| Short | 4,096 | 524,288 | Source and target under full cap |
| Thin | 16,640 | 1 | Source over 64 frames, small encoded length |
| Wide | 65,536 | 524,288 | Source payload 260,864 B |
| Three | 32,768 | 131,072 | Source-owned three-way reservations |
| Empty | 16,640 | 16 | Overlapping spans with no common IDs |

The expected 1,176 observations include 84 calls per setting.
The disabled and 256 KiB settings should each admit 34. Split
should admit all 84. The one-frame floor should admit 76 with
104 grouped source reads. All predictions, flags and independent
answer digests are sealed by the following commands.

```sh
p=bench/vldb/packed_study
python3 -B "$p/budget_plan.py" > budget-plan.json
shasum -a 256 budget-plan.json
python3 -B -m unittest discover -s "$p" -p test_budget_plan.py
```

SHA-256 `4771cdade622773bf2a2b2d3fbe84d14df383dc3865534b5321472e5a3342766`.
