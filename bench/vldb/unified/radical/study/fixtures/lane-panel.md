# Structural transfer for shared slot intervals

Fix the [budgeted worker](lane-partitions.md) at
`222f8193428295209cbbd955f57912ca1b3ec538`. The local executable
compiled with the recorded flags has SHA-256
`596223543f2df29a621f2216d8dea585381c21a9e43af12205db5d161d24814f`.
This diagnostic uses generated permutations only. Each future
(slot, role) pair is absent from the profile. The graphs and
direction patterns are deliberately constructed examples. There
is no claim about real RDF speed or frequency.

```text
Before   exhaustive tiny intervals → optimum for a known profile

Now      profile → serialized and verified choice → new roles
                              ↓                         ↓
         independent frontier + frame reconstruction + service check
```

[The generator](lane_panel.py) fixes each input and cap before
launch. Run the four decoders Posting, Subject, Mixed and Dual in
each of the raw, arithmetic and variable modes plus the single
payload and unrestricted optimizers. Retain every refusal. The
worker sees the new requests only after printing ready. A separate
[Python calculation](lane_oracle.py) enumerates every attainable
size by combining absolute-difference segmentation prices on raw
cycles. It reconstructs the entire wire from the raw permutation
and selected boundary and direction masks, checks the digest and
verifies per-direction lookup bytes without reading the Rust code
during execution.

The 21 cap cases give 294 launches. Caps exclude the constant
32-byte frame and reported fixed state. The main service comparison
uses exact bytes read, including repeated requests. Also report the
best affordable uniform one-direction result on the *future*
traffic, granting that control free hindsight. Dual intentionally
spends a second payload and tests the scope of any gains.

* Empty and singleton expose no-op and exact cap edges.
* A 64-lane family of period 16 tests 63, 127, 128 and 136 bytes
  across the uniform, duplicate and arithmetic mixed thresholds.
  A separate 136-byte case exchanges the future roles.
* Families of widths 4, 7, 9 and 11 with period 33 force
  nonarithmetic sharing. Only the first family is requested
  initially. Test 1,355, 1,356, 1,631, 1,632 and 1,776 bytes
  around the first mixed, first splittable and duplicate thresholds.
  Exchange directions and shift to a formerly inactive family as
  separate cases at 1,632 bytes.
* A one-step cyclic shift, seeded random permutation and mixed
  periods with a short tail use 6N and 10N bytes. They split
  shuffled role pairs into equal training and transfer sets.

The unit fixtures with 3×16 and (3×17, 1×3) slots doubled as
runner checks beforehand. All 28 calibration launches passed
the independent profile, reconstruction and service checks.
The primary packet uses different permutations.

```sh
python3 -B study/fixtures/lane_panel.py "$OUT/lanes.jsonl" --worker "$OUT/lanes"
python3 -B study/fixtures/lane_panel.py "$OUT/lanes.jsonl"
```
