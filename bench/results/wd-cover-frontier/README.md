# Native capped call covers on WDBench

[Mathematical model, proof and architecture](../../../docs/pos-call-cover.md)
· [Physical baseline](../wd-native-routing/README.md)
· [Aggregate replay](deques.json)
· [Synthetic V5 and V6 controls](stress.md)

This is a read-cost study over the **same 723 distinct postings** as
the earlier two-order experiment on 1,253,567,798 triples. It asks if
the exact price can be computed and certified with fewer planner
records. Each mandatory, resolvable `?s P O` key contributes one
independent request. Coverage includes every subject consistent with
the two native directories. We keep their conservative boundaries
even for a posting that is actually empty. The budget per payload
read is 262,144 bytes. Each call costs its bytes plus the stated
integer price. The directories are resident.

The new method sweeps the overlaps in subject order. At each overlap
it compares the cheapest capped read ending in each file. Its score
requires one forward pass. Reconstructing a plan additionally uses
a short bit trace and a reverse sweep. An independent checker prices
every capped contiguous call using prefix weights, validates the
output cover and requires equality of primal and dual totals.

## Equal prices, smaller traces

Every one of 2,169 optimum prices agreed. The dual check covers
553,677,622 legal contiguous intervals per price using implicit
maxima. Each sweep saw 988,046 nonempty overlaps from 989,832
candidate frames, counting the same physical range again if used
by a different posting. The three prices are **alternative** costs
for the same workload.

| Price per call | Payload bytes | Calls | Optimum and dual | Saved vs cheaper whole role | Tied keys with changed mask |
|---:|---:|---:|---:|---:|---:|
| 0 | 145,227,013 | 1,321 | 145,227,013 | 18,242 | 72 |
| 64 | 145,228,648 | 1,269 | 145,309,864 | 11,359 | 9 |
| 256 | 145,236,710 | 1,203 | 145,544,678 | 4,449 | 9 |

Price ties matter. At zero the changed masks add one call and remove
145 calls across different postings. On the 272 decoded witnesses,
the new masks at zero read 833 subjects in both orders, up from 810.
At 64 and 256 all per-key call counts agree with the earlier method.
The shared reads among the small witnesses stay at 307 and zero
respectively. No extra subject reaches the output in any sample.

| Price | Old parent records | Old parent bytes | Packed trace bytes | Peak starts per role | Peak gap bytes used in one role | Max reserved across both |
|---:|---:|---:|---:|---:|---:|---:|
| 0 | 2,501,710 | 5,003,420 | 366,696 | 1 | 0 | 0 |
| 64 | 3,892,746 | 7,785,492 | 360,836 | 5 | 18 | 700 |
| 256 | 8,605,067 | 17,210,134 | 352,791 | 13 | 53 | 2,616 |

At 64 the packed traceback uses 4.63% of the bytes of
the previous two-byte predecessor records. The trace totals sum
across requests, rounding each request separately to whole bytes.
The largest single trace at 64 is 873,143 bits or 109,143 bytes.
The live score queues have a different bound, independent of the
length of a posting. The table excludes output masks, inputs,
audit vectors, interpreter objects and bookkeeping. No peak process
memory or latency benefit follows from this comparison.

The payload gain against a whole-role plan remains just **0.0078%**
at 64. The decision trace itself is far larger than the saved bytes.
There is no basis here for changing the native default.

## A preserved allocation failure

The first [receipt](rounding.json) passed every price, coverage and
dual check. The public size test then failed with
`984 not less than or equal to 896`. A continuous concavity bound
is valid at each queue length, but rounding up an average before
multiplying by the number of gaps can allocate **more** for a
shorter input. In particular, for 63 score gaps at price 64 the
rounded estimate assigned 126 bytes while the maximum-length
estimate assigned just 64. At price 256 the two queues reserved
up to 3,888 bytes against the initial 3,584-byte target.

[Section 4 of the proof](../../../docs/pos-call-cover.md#4-a-price-dependent-bound-on-the-live-starts)
now counts whole varint continuation thresholds directly. Public
tests enumerate threshold choices and check reservation monotonicity.
The corrected replay preserved every reported price, call count,
trace and mask comparison. The row digests change because they
include per-key reservation sizes.

To reproduce the failed version in a disposable checkout, apply
[the original rounding](first-rounding.patch) with
`patch -p1 < bench/results/wd-cover-frontier/first-rounding.patch`.
The old `paired_delta.py` SHA-256 was
`fb5fae90d97881bfe4995df35fe72165167ab47840fca32dfcf2c98d7492c5a3`.
Use the same input command below and compare against `rounding.json`.
The public size test checks the corrected results.

## Checks and reproduction

The published CLI reconstructs its inputs directly from the pinned
four-order V5 store and WDBench sources. This replay reused the
verified sparse capture from the [physical baseline](../wd-native-routing/README.md#3-verification-and-replay)
to avoid touching the 1.25B-triple store again. It checks the manifest,
the original geometry and boundary-read counters, the SHA-256 of the
published baseline and **all three** digests of its private price and
mask records. For each key and price it independently compares the
prior occupancy optimizer with both the packed and the plain deque.
The independent dual check uses a heap of prefix surpluses. Every
one of the 272 keys with at most eight candidate frames is checked
against both decoded subject lists and all masks, including all
41,033 matching subjects and 9,364 masks per price. Larger postings
have a structural coverage and price check without a new full
payload comparison. Only aggregate counts and digests are exported.

The public tests compare random tiny covers with exhaustive subsets,
compare all tiny composition signatures using common suffixes,
exercise a forward-only iterator, exercise both ends of the packed
ring, and reject invalid cover and dual witnesses. A separate 8,192
cases check the transient single-order bound with a secondary tie
break for fewer requests. The one-order rule differs from the scalar
rule used in this replay.

Run in the repository root with Python 3.14. The public tests and
checksums require neither private input. For full regeneration use
the same `WDBENCH` checkout and `WDSTORE` as in the physical baseline.

```sh
w=bench/vldb/wdbench
b=bench/results/wd-native-routing
e=bench/results/wd-cover-frontier
shasum -a 256 -c "$b/SHA256SUMS"
shasum -a 256 -c "$e/SHA256SUMS"
python3 -B -m unittest discover -s "$w" -p 'test_paired_interval.py'
python3 -B "$w/paired_interval_report.py" "$WDBENCH" "$WDSTORE" "$b/fences.json" | cmp - "$e/deques.json"
```

For sizing, the first replay took 63.52 seconds with a maximum
resident set of 287,670,272 bytes. The corrected replay took 73.50
seconds and 302,039,040 bytes. Both ran as single, lowered-priority
Python 3.14.5 processes on the same shared Darwin arm64 host measured
using `/usr/bin/time -l`. These runs include reading cached geometry,
recomputing the old solver, scoring twice, reconstructing each cover
and checking the certificates. They exclude the original sparse
extraction. They cannot isolate solver performance. The observed
higher time and memory are retained without attributing a cause.
