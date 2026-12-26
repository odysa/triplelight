# Bounded reverse-list replay on 100M projected triples

## What was measured

The input is a [systematic 100M SPO
projection](../../vldb/unified/trial/scale.md) of the WDBench store on
common IDs. Timings cover the relation operations. They exclude parsing
RDF, dictionary construction, SPARQL evaluation, result serialization and
network transport. Index bytes exclude the dictionary and other store
components. The Mac host had an Apple M1 Max, ten CPU cores and 64 GiB of
RAM. Each measured worker used a single Rayon thread. This is a desktop
experiment with ordinary background activity. File-cache state was
uncontrolled. A checkout elsewhere on the host overlapped the first
D-lists-stride build. No other index builds or query campaigns shared the
measurement window.

## Initial registration

The [archive](initial.json.gz) and [outcomes](initial.json) retain every
planned slot. Both starts ran on one boot with the order of arms reversed.
The 697 targeted operations kept the original order. In a separate process
the 58 broader operations used forward then reversed order. A proof process
checked each packet first against the frozen ordered reference. Each
successful proof enabled a new timing process with a first and a repeated
pass. A timeout applies to the process, 600 s for targets and 180 s for
broad scans. The 180 s includes any earlier calls and open time. It is
incorrect to attribute this entire interval to one call.

The original build used reader sources from
`438f93984d37a559b563d824254f5ea0ebe75ef0`, also present in the
`41f7866e0` implementation commit in this review. The driver came from
`ed65efbe2e927fdbc3df8da717edab926eaebcad`. The archive pins the
executable, input, registration, image and boot identities. Subsequent
reader changes check untagged residual bounds on open. Replaying the
archive does not rebuild the image.

```sh
cd bench/vldb/unified/trial/reverse_study
python3 -B full_packet.py audit ../../../../results/unified-reverse-01/initial.json.gz \
  --sha256 fecbea92107150601dd906f606d3a6a5ab878e29fd93b78f48ef92ac6d9c1f41 \
  --tables NEW_DIRECTORY
```

See [admission and reproduction](../../vldb/unified/trial/reverse_study/tiered.md)
for the build and capture protocol. Keep each slash-separated pair below
in chronological start order. Build rates use 100M input rows divided
by process wall, including input, construction and persistence. RSS is
the process high-water mark. Sampled temporary disk covers named scratch
files only. Zero observed bytes cannot rule out shorter-lived or unlinked
files. GB and MB are decimal.

| Layout | Index B/triple | Build M rows/s | Build peak RSS GB | Sampled scratch GB |
|---|---:|---:|---:|---:|
| A | 20.759 | 1.934 / 1.851 | 2.564 / 2.562 | 6.206 / 6.230 |
| D-fixed | 5.918 | 1.897 / 1.880 | 7.151 / 6.725 | 0 / 0 |
| D-lists | 5.999 | 1.842 / 1.791 | 6.841 / 7.161 | 0 / 0 |
| D-lists-stride | 5.999 | 1.837 / 1.817 | 7.161 / 7.161 | 0 / 0 |

Each of 5,576 targeted proofs matched. Both timing passes also matched
all 5,576 row counts, folds and scalars. Quantiles use nearest ranks over
each repeated pass. The last column counts losses over 1.5× relative to
A on the same 697 slots, without a duration cutoff.

| Layout | First sum ms | Repeat sum ms | p50 µs | p95 µs | p99 ms | Repeat losses |
|---|---:|---:|---:|---:|---:|---:|
| A | 438.182 / 430.028 | 435.218 / 434.521 | 0.542 / 0.542 | 24.792 / 25.917 | 38.700 / 38.557 | — |
| D-fixed | 46,144.346 / 45,963.231 | 46,200.602 / 45,959.569 | 2.875 / 3.042 | 191.708 / 142.333 | 32.227 / 31.969 | 624 / 628 |
| D-lists | 350.712 / 361.608 | 349.928 / 358.384 | 2.500 / 2.583 | 47.083 / 49.500 | 17.452 / 17.932 | 604 / 605 |
| D-lists-stride | 356.513 / 363.682 | 353.088 / 359.516 | 2.500 / 2.583 | 50.500 / 49.042 | 17.615 / 17.956 | 603 / 605 |

Slots 430 and 478 are two copies of a predicate-object scan. Slots
540 and 612 request the same subjects by reverse traversal. All four
access one 2,975,397-row posting. The budget admitted two postings total,
adding 8,100,866 replica bytes and 48 bytes of framing to 591,775,560
base bytes. Each of the four accesses in D-lists performed two directory
key comparisons, read 11,623 blocks and charged 6,219,362 logical bytes.
D-fixed charged 19,293,959,304 logical bytes per access. A reported
5,049,336 / 5,049,336 / 5,048,093 / 4,281,458 requested cache bytes
in the proof. These cache counts and logical bytes are different metrics.
The receipt cannot recover physical disk traffic or a D-fixed decoder
breakdown that was never instrumented.

The four calls accounted for 45,896.55 and 45,659.19 ms of D-fixed
repeated time. D-lists cut them to 61.98 and 63.65 ms. Removing them
from the first repeated pass leaves 287.95 ms for D-lists versus 278.66
ms for A. Relative to D-fixed, D-lists had zero then four repeated
losses over 1.5×. Relative to A, 15 losses in each start also exceeded
100 µs in extra time. The stride encoding added another 14,925 bytes
and did not improve either repeated sum. These two measurements cannot
establish a significant difference at that scale.

## Broad failures

Of 464 planned proofs, 197 matched, six timed out, 261 were blocked, and
none were wrong, killed for memory or reported other errors. A completed
58/58 both times. All three D variants first completed 27, timed out
during the 20,134,879-row predicate scan at slot 27 and blocked 30.
In reverse order each timed out on the first 100M-row unrestricted scan
(original slot 57), leaving 57 blocked. In each timing window A completed
116/116 and the compact readers were blocked on all 348 remaining slots.
Neither operation supplies a fixed predicate-object pair to the new
directory. There is no measured compact broad-scan speedup.

The request-level regression criterion failed. The four extreme calls
drive the targeted sum, while the compact representations use more build
memory and deliver lower build rates. All readers remain opt-in experiments.

See the [separate tiered replay](tier.md) for the two mirrored five-reader runs, posting coverage and broad-scan failures.
